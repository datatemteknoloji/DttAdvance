import os
import re
from pathlib import Path
from sqlalchemy.orm import Session
from typing import List, Optional, Dict, Any
from datetime import datetime
from app.models.ansible import AnsibleScript, AnsibleExecution, ExecutionStatus
from app.models.user import User, UserRole
from app.repositories.ansible_repository import AnsibleScriptRepository, AnsibleExecutionRepository
from app.core.security import encrypt_secret
from app.core.logging import get_logger
import httpx

logger = get_logger(__name__)


class AnsibleService:
    SCRIPT_TYPE_TO_EXTENSION = {
        "playbook": ".yml",
        "python": ".py",
        "bash": ".sh",
    }
    
    EXTENSION_TO_SCRIPT_TYPE = {
        ".yml": "playbook",
        ".yaml": "playbook",
        ".py": "python",
        ".sh": "bash",
        ".bash": "bash",
    }
    
    def __init__(self, db: Session):
        self.db = db
        self.script_repo = AnsibleScriptRepository(db)
        self.execution_repo = AnsibleExecutionRepository(db)
        self.templates_dir = self._resolve_templates_dir()
    
    def _resolve_templates_dir(self) -> str:
        """templates/ dizininin mutlak yolunu döner"""
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        templates_dir = os.path.join(base_dir, "ansible_playbooks", "templates")
        os.makedirs(templates_dir, exist_ok=True)
        return templates_dir
    
    def _slugify(self, value: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
        return slug or "script"
    
    def _extension_for_type(self, script_type: str) -> str:
        return self.SCRIPT_TYPE_TO_EXTENSION.get(script_type, ".yml")
    
    def _generate_file_name(self, script: AnsibleScript) -> str:
        ext = self._extension_for_type(script.script_type)
        slug = self._slugify(script.name)
        return f"{slug}-{script.id}{ext}"
    
    def _write_script_file(self, file_name: str, content: str) -> None:
        if not file_name:
            return
        target_path = os.path.join(self.templates_dir, file_name)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(content or "")
    
    def _delete_script_file(self, file_name: Optional[str]) -> None:
        if not file_name:
            return
        target_path = os.path.join(self.templates_dir, file_name)
        if os.path.exists(target_path):
            os.remove(target_path)
    
    def _get_script_type_from_extension(self, extension: str) -> Optional[str]:
        return self.EXTENSION_TO_SCRIPT_TYPE.get(extension.lower())
    
    def _get_default_admin_user_id(self) -> Optional[int]:
        admin = self.db.query(User).filter(User.role == UserRole.ADMIN).first()
        return admin.id if admin else None
    
    def _ensure_script_file(self, script: AnsibleScript) -> AnsibleScript:
        """Script içeriğini templates/ dizinine yazar ve uzantısını senkronize eder"""
        current_ext = Path(script.file_name).suffix.lower() if script.file_name else None
        old_file_name = script.file_name
        
        if (
            not script.file_name
            or self._get_script_type_from_extension(current_ext or "") != script.script_type
        ):
            script.file_name = self._generate_file_name(script)
        
        if old_file_name and old_file_name != script.file_name:
            self._delete_script_file(old_file_name)
        
        self._write_script_file(script.file_name, script.playbook_content)
        script = self.script_repo.update(script)
        return script
    
    def refresh_script_file(self, script: AnsibleScript) -> AnsibleScript:
        """Script dosyasını günceller"""
        return self._ensure_script_file(script)
    
    def sync_scripts_from_templates(self, default_user_id: Optional[int] = None) -> None:
        """templates/ dizinindeki dosyaları veritabanıyla eşitler"""
        if not os.path.isdir(self.templates_dir):
            return
        
        all_scripts = self.script_repo.get_all()
        existing_scripts: Dict[str, AnsibleScript] = {}
        
        # Dosyası olmayan scriptleri templates altına yaz ve sözlüğü oluştur
        for script in all_scripts:
            if not script.file_name:
                script = self._ensure_script_file(script)
            if script.file_name:
                existing_scripts[script.file_name] = script
        
        for file_name in os.listdir(self.templates_dir):
            file_path = os.path.join(self.templates_dir, file_name)
            if not os.path.isfile(file_path):
                continue
            
            script_type = self._get_script_type_from_extension(Path(file_name).suffix)
            if not script_type:
                continue
            
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            
            if file_name in existing_scripts:
                script = existing_scripts[file_name]
                updated = False
                if script.playbook_content != content:
                    script.playbook_content = content
                    updated = True
                if script.script_type != script_type:
                    script.script_type = script_type
                    updated = True
                if updated:
                    self.script_repo.update(script)
            else:
                creator_id = default_user_id or self._get_default_admin_user_id() or 1
                script = AnsibleScript(
                    name=Path(file_name).stem,
                    description=f"templates/{file_name} kaynağından içe aktarıldı",
                    script_type=script_type,
                    playbook_content=content,
                    requires_root=False,
                    created_by=creator_id,
                    file_name=file_name,
                )
                self.script_repo.create(script)
    
    def create_script(
        self,
        name: str,
        description: str,
        script_type: str = "playbook",
        playbook_content: str = "",
        requires_root: bool = False,
        created_by: int = 0,
        file_name: Optional[str] = None,
    ) -> AnsibleScript:
        """Yeni Ansible script oluştur"""
        script = AnsibleScript(
            name=name,
            description=description,
            script_type=script_type,
            playbook_content=playbook_content,
            requires_root=requires_root,
            created_by=created_by,
            file_name=file_name,
        )
        script = self.script_repo.create(script)
        script = self._ensure_script_file(script)
        return script
    
    def get_all_scripts(self, user: Optional[User] = None) -> List[AnsibleScript]:
        """Script listesi (Customer root scriptleri göremez)"""
        default_owner = user.id if (user and user.role == UserRole.ADMIN) else None
        self.sync_scripts_from_templates(default_owner)
        scripts = self.script_repo.get_all()
        
        if user and user.role == UserRole.CUSTOMER:
            # Customer root scriptleri göremez
            scripts = [s for s in scripts if not s.requires_root]
        
        return scripts
    
    def get_script_by_id(self, script_id: int) -> Optional[AnsibleScript]:
        return self.script_repo.get_by_id(script_id)
    
    def delete_script(self, script_id: int) -> bool:
        script = self.script_repo.get_by_id(script_id)
        if not script:
            return False
        
        # Script'e ait execution'ların script_id'sini NULL yap (execution'lar silinmemeli)
        executions = self.db.query(AnsibleExecution).filter(
            AnsibleExecution.script_id == script_id
        ).all()
        for execution in executions:
            execution.script_id = None
            self.execution_repo.update(execution)
        
        if script.file_name:
            self._delete_script_file(script.file_name)
        return self.script_repo.delete(script_id)
    
    def create_execution(
        self,
        script_id: Optional[int],
        executed_by: int,
        target_vms: List[int],
        become_user: Optional[str] = None,
        become_password: Optional[str] = None,
    ) -> AnsibleExecution:
        """Ansible execution oluştur"""
        encrypted_password = None
        if become_password:
            encrypted_password = encrypt_secret(become_password)
        
        execution = AnsibleExecution(
            script_id=script_id,
            executed_by=executed_by,
            target_vms=target_vms,
            become_user=become_user,
            become_password=encrypted_password,
            status=ExecutionStatus.PENDING,
        )
        
        return self.execution_repo.create(execution)
    
    async def execute_ansible(
        self,
        execution_id: int,
        script_content: str,
        script_type: str = "playbook",
        target_hosts: List[str] = None,
        become_user: Optional[str] = None,
        become_password: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ansible job'u ansible-worker container'ında çalıştır"""
        from app.core.config import settings
        
        execution = self.execution_repo.get_by_id(execution_id)
        if not execution:
            return {"status": "error", "message": "Execution bulunamadı"}
        
        execution.status = ExecutionStatus.RUNNING
        execution.started_at = datetime.utcnow()
        execution.output = None  # Şifreleme repository'de yapılacak
        execution.error = None  # Şifreleme repository'de yapılacak
        execution.encrypted_output = None
        execution.encrypted_error = None
        self.execution_repo.update(execution)
        
        try:
            # Script type'ı al (execution'dan script'e eriş)
            script_obj = None
            if execution.script_id:
                script_obj = self.script_repo.get_by_id(execution.script_id)
                logger.info(f"[ANSIBLE_EXECUTE] Script obj found: id={script_obj.id if script_obj else None}, script_type={script_obj.script_type if script_obj else None}")
            script_type = script_obj.script_type if script_obj else script_type
            
            logger.info(f"[ANSIBLE_EXECUTE] Execution ID: {execution_id}, Script ID: {execution.script_id}, Script Type: {script_type}, Hosts: {target_hosts}, Become User: {become_user}")
            logger.info(f"[ANSIBLE_EXECUTE] Script content length: {len(script_content) if script_content else 0} chars")
            
            # Ansible worker'a HTTP request
            worker_url = f"http://{settings.ANSIBLE_WORKER_HOST}:{settings.ANSIBLE_WORKER_PORT}/execute"
            request_payload = {
                "playbook": script_content,
                "script_type": script_type,
                "hosts": target_hosts,
                "become_user": become_user,
                "become_password": become_password,
                "execution_id": execution_id,
            }
            logger.info(f"[ANSIBLE_EXECUTE] Sending request to worker: {worker_url}, script_type={script_type}, hosts_count={len(target_hosts)}, execution_id={execution_id}")
            
            async with httpx.AsyncClient() as client:
                try:
                    response = await client.post(
                        worker_url,
                        json=request_payload,
                        timeout=300.0,
                    )
                    logger.info(f"[ANSIBLE_EXECUTE] Worker response status: {response.status_code}")
                    
                    if response.status_code != 200:
                        logger.error(f"[ANSIBLE_EXECUTE] Worker returned non-200 status: {response.status_code}, body: {response.text[:500]}")
                    
                    result = response.json()
                    logger.info(f"[ANSIBLE_EXECUTE] Worker result: success={result.get('success')}, status={result.get('status')}")
                    logger.info(f"[ANSIBLE_EXECUTE] Worker result details: output_length={len(result.get('output', ''))}, error_length={len(result.get('error', ''))}")
                    if result.get('error'):
                        logger.error(f"[ANSIBLE_EXECUTE] Worker error: {result.get('error')[:500]}")
                    if not result.get('success'):
                        logger.error(f"[ANSIBLE_EXECUTE] Worker failed. Output preview: {result.get('output', '')[:500]}")
                except httpx.TimeoutException as e:
                    logger.error(f"[ANSIBLE_EXECUTE] Worker request timeout: {e}")
                    raise
                except httpx.RequestError as e:
                    logger.error(f"[ANSIBLE_EXECUTE] Worker request error: {e}")
                    raise
                except Exception as e:
                    logger.error(f"[ANSIBLE_EXECUTE] Unexpected error calling worker: {e}", exc_info=True)
                    raise
                
                execution.status = ExecutionStatus.SUCCESS if result.get("success") else ExecutionStatus.FAILED
                # Output ve error'u şifrele
                output_text = result.get("output", "")
                error_text = result.get("error", "")
                if output_text:
                    execution.encrypted_output = encrypt_secret(output_text)
                    execution.output = None
                if error_text:
                    execution.encrypted_error = encrypt_secret(error_text)
                    execution.error = None
                execution.completed_at = datetime.utcnow()
                self.execution_repo.update(execution)
                
                # NOTE: Node-exporter installation playbook now handles Prometheus target addition
                # via add-prometheus-target-internal endpoint, so we don't need to update targets here
                # This prevents overwriting the specific target added by the playbook
                
                return result
        except Exception as e:
            logger.error("ansible_execution_failed", execution_id=execution_id, error=str(e))
            execution.status = ExecutionStatus.FAILED
            # Error'u şifrele
            error_text = str(e)
            if error_text:
                execution.encrypted_error = encrypt_secret(error_text)
                execution.error = None
            execution.completed_at = datetime.utcnow()
            self.execution_repo.update(execution)
            return {"status": "error", "message": str(e)}


