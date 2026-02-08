from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import tempfile
import os
import json
import traceback
import subprocess
import shutil
import threading

import httpx

app = FastAPI()

FASTAPI_BACKEND_URL = os.getenv("FASTAPI_BACKEND_URL", "http://fastapi-backend:8000")
INTERNAL_API_TOKEN = os.getenv("INTERNAL_API_TOKEN", "")


def send_log_chunk(execution_id: Optional[int], chunk: str):
    """Send log chunk to FastAPI backend for live streaming"""
    if not execution_id or not chunk:
        return
    try:
        headers = {}
        if INTERNAL_API_TOKEN:
            headers["X-Internal-Token"] = INTERNAL_API_TOKEN
        httpx.post(
            f"{FASTAPI_BACKEND_URL}/api/v1/ansible/executions/{execution_id}/logs",
            json={"log": chunk},
            headers=headers,
            timeout=5.0,
        )
    except Exception as exc:
        print(f"[LOG STREAM] Failed to send log chunk: {exc}")


def run_subprocess_with_logs(
    command: List[str],
    execution_id: Optional[int],
    cwd: Optional[str] = None,
    env: Optional[dict] = None,
    shell: bool = False,
    timeout: Optional[int] = None,
):
    """Run subprocess and stream stdout/stderr to backend"""
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        cwd=cwd,
        env=env,
        shell=shell,
    )
    
    stdout_lines: List[str] = []
    stderr_lines: List[str] = []
    
    def stream_pipe(pipe, collector: List[str], prefix: str = ""):
        try:
            for line in iter(pipe.readline, ''):
                collector.append(line)
                send_log_chunk(execution_id, f"{prefix}{line}")
        finally:
            pipe.close()
    
    stdout_thread = threading.Thread(target=stream_pipe, args=(process.stdout, stdout_lines, ""))
    stderr_thread = threading.Thread(target=stream_pipe, args=(process.stderr, stderr_lines, "[stderr] "))
    stdout_thread.start()
    stderr_thread.start()
    
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        raise
    finally:
        stdout_thread.join()
        stderr_thread.join()
    
    return process.returncode, ''.join(stdout_lines), ''.join(stderr_lines)


class ExecutionRequest(BaseModel):
    playbook: str  # Playbook veya script içeriği
    script_type: str = "playbook"  # playbook, python, bash
    hosts: List[str]
    become_user: Optional[str] = None
    become_password: Optional[str] = None
    execution_id: Optional[int] = None


@app.post("/execute")
async def execute_ansible(request: ExecutionRequest):
    """Ansible playbook, Python veya Bash script çalıştır"""
    # Debug: Log request details
    print(f"DEBUG: Received request with script_type={request.script_type}, become_user={request.become_user}, become_password={'***' if request.become_password else 'None'}")
    print(f"DEBUG: Hosts: {request.hosts}")
    
    # Python veya Bash script ise farklı execution
    if request.script_type in ["python", "bash"]:
        return await execute_script(request)
    
    # Ansible playbook execution (mevcut kod)
    try:
        # Temporary directory for playbook
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create templates directory for Ansible template files
            templates_dir = os.path.join(tmpdir, "templates")
            os.makedirs(templates_dir, exist_ok=True)
            
            # Copy template files from mounted templates directory to temp templates dir
            # This allows Ansible to find template files referenced in playbooks
            backend_templates_dir = "/app/templates"
            if os.path.exists(backend_templates_dir):
                import shutil
                for item in os.listdir(backend_templates_dir):
                    src_path = os.path.join(backend_templates_dir, item)
                    if os.path.isfile(src_path):
                        # Copy .j2 template files to templates subdirectory
                        if item.endswith('.j2'):
                            dst_path = os.path.join(templates_dir, item)
                            shutil.copy2(src_path, dst_path)
                        # Copy .yml task files to playbook directory (for include_tasks)
                        elif item.endswith('.yml') and item != 'playbook.yml':
                            dst_path = os.path.join(tmpdir, item)
                            shutil.copy2(src_path, dst_path)
            
            # Write playbook
            playbook_path = os.path.join(tmpdir, "playbook.yml")
            with open(playbook_path, "w") as f:
                f.write(request.playbook)
            
            # Create inventory in proper format
            # Standard ansible inventory format
            # IMPORTANT: Use IP addresses directly (no DNS resolution needed)
            inventory_path = os.path.join(tmpdir, "inventory.ini")
            remote_user = request.become_user or "root"
            
            with open(inventory_path, "w") as f:
                f.write("[all]\n")
                for host in request.hosts:
                    # Format: IP_ADDRESS ansible_host=IP ansible_user=USER
                    # Use IP directly to avoid DNS resolution issues
                    # Password will be passed via -e "ansible_password=PASSWORD" in command
                    inventory_line = f"{host} ansible_host={host} ansible_user={remote_user}"
                    f.write(f"{inventory_line}\n")
            
            # Build ansible-playbook command
            # Standard format: ANSIBLE_HOST_KEY_CHECKING=False sshpass -p PASSWORD ansible-playbook -i inventory playbook.yml -u USER -e "ansible_password=PASSWORD"
            remote_user = request.become_user or "root"
            
            # Set environment variables
            env = os.environ.copy()
            
            # Disable host key checking
            env["ANSIBLE_HOST_KEY_CHECKING"] = "False"
            
            # If password is provided, use sshpass wrapper
            if request.become_password:
                # Set ANSIBLE_SSH_PASS for password authentication
                env["ANSIBLE_SSH_PASS"] = request.become_password
                # Disable SSH key authentication, force password
                env["ANSIBLE_SSH_COMMON_ARGS"] = "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o PreferredAuthentications=password -o PubkeyAuthentication=no"
                # Use sshpass wrapper for password authentication
                # Build extra vars for playbook (username and password)
                extra_vars = f"ansible_password={request.become_password}"
                # Add username and password for playbook variables if needed
                if request.become_user:
                    extra_vars += f" username={request.become_user}"
                    extra_vars += f" password={request.become_password}"
                
                ansible_playbook_cmd = [
                    "sshpass",
                    "-p", request.become_password,
                    "ansible-playbook",
                    "-i", inventory_path,
                    playbook_path,
                    "-u", remote_user,
                    "-e", extra_vars,
                ]
                # Add become for sudo
                ansible_playbook_cmd.append("--become")
                if request.become_user and request.become_user != "root":
                    ansible_playbook_cmd.extend(["--become-user", request.become_user])
            else:
                # Try passwordless SSH first (assumes SSH key is already set up)
                ansible_playbook_cmd = [
                    "ansible-playbook",
                    "-i", inventory_path,
                    playbook_path,
                    "-u", remote_user,
                ]
                ansible_playbook_cmd.append("--become")
                # Use SSH key from mounted directory
                # No password needed for passwordless SSH
            
            # Log the command for debugging
            print(f"Running ansible-playbook command: {' '.join(ansible_playbook_cmd)}")
            print(f"Inventory file contents:\n{open(inventory_path, 'r').read()}")
            if request.become_password:
                print(f"DEBUG: Using password authentication")
                print(f"DEBUG: Username: {remote_user}")
                print(f"DEBUG: Password provided: {'Yes' if request.become_password else 'No'}")
                print(f"DEBUG: ANSIBLE_HOST_KEY_CHECKING: {env.get('ANSIBLE_HOST_KEY_CHECKING', 'N/A')}")
            
            # Run ansible-playbook using subprocess (NOT ansible-runner)
            try:
                send_log_chunk(request.execution_id, "=== Ansible execution started ===\n")
                rc, stdout_output, stderr_output = run_subprocess_with_logs(
                    ansible_playbook_cmd,
                    execution_id=request.execution_id,
                    cwd=tmpdir,
                    env=env,
                    timeout=600,
                )
                
                output = stdout_output
                error = stderr_output
                
                if rc == 0:
                    success = True
                    status = "successful"
                else:
                    success = False
                    status = "failed"
                    if not error:
                        error = f"Ansible execution failed with return code: {rc}"
            except subprocess.TimeoutExpired:
                success = False
                status = "failed"
                output = ""
                error = "Ansible execution timed out after 10 minutes"
                rc = -1
            except Exception as e:
                success = False
                status = "failed"
                output = ""
                error = f"Failed to run ansible-playbook: {str(e)}"
                rc = -1
            finally:
                send_log_chunk(
                    request.execution_id,
                    f"=== Ansible execution { 'completed successfully' if rc == 0 else 'failed' } ===\n"
                )
            
            return {
                "success": success,
                "status": status,
                "output": output,
                "error": error,
            }
    except Exception as e:
        error_msg = str(e)
        error_traceback = traceback.format_exc()
        
        # Log full traceback for debugging
        print(f"Ansible execution error: {error_msg}")
        print(f"Traceback: {error_traceback}")
        
        return {
            "success": False,
            "status": "failed",
            "output": "",
            "error": f"{error_msg}\n\nTraceback:\n{error_traceback}",
        }


async def execute_script(request: ExecutionRequest):
    """Python veya Bash script çalıştır (hedef sunucularda Ansible script modülü ile)"""
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            remote_user = request.become_user or "root"
            script_type = request.script_type
            
            # Script dosyasını yaz
            if script_type == "python":
                script_path = os.path.join(tmpdir, "script.py")
                shebang = "#!/usr/bin/env python3\n"
            elif script_type == "bash":
                script_path = os.path.join(tmpdir, "script.sh")
                shebang = "#!/bin/bash\n"
            else:
                return {
                    "success": False,
                    "status": "failed",
                    "output": "",
                    "error": f"Unsupported script type: {script_type}",
                }
            
            with open(script_path, "w") as f:
                f.write(shebang)
                f.write(request.playbook)
            
            # Execute permission ver
            os.chmod(script_path, 0o755)
            
            # Ansible playbook oluştur - script'i her host'ta çalıştırmak için
            playbook_path = os.path.join(tmpdir, "playbook.yml")
            
            # Inventory oluştur
            inventory_path = os.path.join(tmpdir, "inventory.ini")
            with open(inventory_path, "w") as f:
                f.write("[all]\n")
                for host in request.hosts:
                    inventory_line = f"{host} ansible_host={host} ansible_user={remote_user}"
                    f.write(f"{inventory_line}\n")
            
            # Script path'i absolute yap (Ansible için gerekli)
            script_abs_path = os.path.abspath(script_path)
            
            # Script'e geçilecek argümanları hazırla
            # Hosts listesini comma-separated string olarak hazırla
            hosts_str = ",".join(request.hosts)
            
            # Script'e argüman geçmek için shell modülü kullan veya environment variables
            # Ansible'ın script modülü argüman geçişini desteklemez, bu yüzden shell/command kullanacağız
            # Önce script'i kopyala, sonra çalıştır
            
            # Script argümanlarını hazırla (sadece argümanlar, script path'i değil)
            script_args_list = []
            # Hosts her zaman gerekli
            script_args_list.append(f"--hosts {hosts_str}")
            # Password her zaman gerekli (script bu parametreyi bekliyor)
            if request.become_password:
                script_args_list.append(f"--password {request.become_password}")
            else:
                script_args_list.append("--password ''")
            # Username opsiyonel
            if request.become_user and request.become_user != "root":
                script_args_list.append(f"--username {request.become_user}")
            
            script_args = " ".join(script_args_list)
            print(f"DEBUG: Script arguments prepared: {script_args}")
            
            # Playbook içeriği - script'i önce kopyala, sonra argümanlarla çalıştır
            script_executor = "python3" if script_type == "python" else "bash"
            playbook_content = f"""---
- hosts: all
  gather_facts: no
  tasks:
    - name: Copy {script_type} script to remote host
      ansible.builtin.copy:
        src: {script_abs_path}
        dest: /tmp/remote_script.{script_type}
        mode: '0755'
    
    - name: Execute {script_type} script with arguments
      ansible.builtin.shell: |
        {script_executor} /tmp/remote_script.{script_type} {script_args}
      register: script_result
      become: yes
      become_user: root
      args:
        executable: /bin/bash
    
    - name: Display script output
      ansible.builtin.debug:
        msg: "{{ script_result.stdout_lines }}"
      when: script_result.stdout_lines is defined
    
    - name: Display script errors
      ansible.builtin.debug:
        msg: "{{ script_result.stderr_lines }}"
      when: script_result.stderr_lines is defined
"""
            
            with open(playbook_path, "w") as f:
                f.write(playbook_content)
            
            # Debug: Playbook içeriğini yazdır
            print(f"DEBUG: Generated playbook content:\n{playbook_content}")
            
            # Set environment variables
            env = os.environ.copy()
            env["ANSIBLE_HOST_KEY_CHECKING"] = "False"
            
            # Build ansible-playbook command
            if request.become_password:
                env["ANSIBLE_SSH_PASS"] = request.become_password
                env["ANSIBLE_SSH_COMMON_ARGS"] = "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o PreferredAuthentications=password -o PubkeyAuthentication=no"
                ansible_playbook_cmd = [
                    "sshpass",
                    "-p", request.become_password,
                    "ansible-playbook",
                    "-i", inventory_path,
                    playbook_path,
                    "-u", remote_user,
                    "-e", f"ansible_password={request.become_password}",
                    "--become",
                ]
            else:
                ansible_playbook_cmd = [
                    "ansible-playbook",
                    "-i", inventory_path,
                    playbook_path,
                    "-u", remote_user,
                    "--become",
                ]
            
            print(f"Running {script_type} script on target hosts using Ansible script module")
            print(f"Ansible command: {' '.join(ansible_playbook_cmd)}")
            
            try:
                send_log_chunk(request.execution_id, f"=== {script_type.title()} script execution started on target hosts ===\n")
                rc, stdout_output, stderr_output = run_subprocess_with_logs(
                    ansible_playbook_cmd,
                    execution_id=request.execution_id,
                    cwd=tmpdir,
                    env=env,
                    timeout=600,
                )
                success = rc == 0
                return {
                    "success": success,
                    "status": "successful" if success else "failed",
                    "output": stdout_output,
                    "error": stderr_output if not success else "",
                }
            except subprocess.TimeoutExpired:
                return {
                    "success": False,
                    "status": "failed",
                    "output": "",
                    "error": "Script execution timed out after 10 minutes",
                }
            except Exception as e:
                return {
                    "success": False,
                    "status": "failed",
                    "output": "",
                    "error": f"Failed to execute script: {str(e)}",
                }
            finally:
                send_log_chunk(
                    request.execution_id,
                    f"=== {script_type.title()} script execution tamamlandı ===\n"
                )
    except Exception as e:
        error_msg = str(e)
        error_traceback = traceback.format_exc()
        print(f"Script execution error: {error_msg}")
        print(f"Traceback: {error_traceback}")
        return {
            "success": False,
            "status": "failed",
            "output": "",
            "error": f"{error_msg}\n\nTraceback:\n{error_traceback}",
        }


@app.get("/health")
async def health():
    return {"status": "healthy"}


