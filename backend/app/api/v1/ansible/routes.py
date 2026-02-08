from fastapi import APIRouter, Depends, HTTPException, status, WebSocket, WebSocketDisconnect, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional, Dict, Set
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin
from app.models.user import User
from app.services.ansible_service import AnsibleService
from app.services.vm_service import VMService
from app.core.audit import AuditService
from app.core.config import settings
from app.core.logging import get_logger
import json
import os
import asyncio
from collections import defaultdict

router = APIRouter()
logger = get_logger(__name__)

# WebSocket connection manager - her execution_id için aktif bağlantıları tutar
class WebSocketManager:
    def __init__(self):
        self.connections: Dict[int, List[WebSocket]] = defaultdict(list)
        self.lock = asyncio.Lock()
    
    async def connect(self, execution_id: int, websocket: WebSocket):
        """WebSocket bağlantısını ekle"""
        async with self.lock:
            if websocket not in self.connections[execution_id]:
                self.connections[execution_id].append(websocket)
            logger.info(f"WebSocket connected for execution {execution_id}. Total connections: {len(self.connections[execution_id])}")
    
    async def disconnect(self, execution_id: int, websocket: WebSocket):
        """WebSocket bağlantısını kaldır"""
        async with self.lock:
            if execution_id in self.connections:
                try:
                    self.connections[execution_id].remove(websocket)
                except ValueError:
                    pass  # Zaten kaldırılmış
                if not self.connections[execution_id]:
                    del self.connections[execution_id]
            logger.info(f"WebSocket disconnected for execution {execution_id}. Remaining connections: {len(self.connections.get(execution_id, []))}")
    
    async def broadcast(self, execution_id: int, message: dict):
        """Belirli bir execution_id için tüm aktif WebSocket'lere mesaj gönder"""
        async with self.lock:
            connections = self.connections.get(execution_id, []).copy()
        
        if not connections:
            return
        
        disconnected = []
        for websocket in connections:
            try:
                await websocket.send_json(message)
            except Exception as e:
                logger.warning(f"Failed to send message to WebSocket for execution {execution_id}: {e}")
                disconnected.append(websocket)
        
        # Bağlantısı kopan WebSocket'leri temizle
        if disconnected:
            async with self.lock:
                if execution_id in self.connections:
                    for ws in disconnected:
                        try:
                            self.connections[execution_id].remove(ws)
                        except ValueError:
                            pass
                    if not self.connections[execution_id]:
                        del self.connections[execution_id]

# Global WebSocket manager instance
ws_manager = WebSocketManager()


class ScriptCreate(BaseModel):
    name: str
    description: Optional[str] = None
    script_type: str = "playbook"  # playbook, python, bash
    playbook_content: str  # Script içeriği
    requires_root: bool = False


class ScriptResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    script_type: str
    file_name: Optional[str]
    requires_root: bool
    
    class Config:
        from_attributes = True


class ExecutionRequest(BaseModel):
    script_id: int
    target_vms: List[int]
    become_user: Optional[str] = None
    become_password: Optional[str] = None


class ExecutionResponse(BaseModel):
    id: int
    script_id: Optional[int]
    target_vms: List[int]
    status: str
    output: Optional[str]
    error: Optional[str]
    started_at: Optional[str]
    completed_at: Optional[str]
    created_at: str
    become_user: Optional[str] = None
    
    class Config:
        from_attributes = True


class ExecutionLogUpdate(BaseModel):
    log: str


@router.post("/scripts", response_model=ScriptResponse, status_code=status.HTTP_201_CREATED)
async def create_script(
    script_data: ScriptCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Yeni Ansible script oluştur (Admin only)"""
    ansible_service = AnsibleService(db)
    script = ansible_service.create_script(
        name=script_data.name,
        description=script_data.description,
        script_type=script_data.script_type,
        playbook_content=script_data.playbook_content,
        requires_root=script_data.requires_root,
        created_by=current_user.id,
    )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ansible_script_created",
        resource_type="ansible_script",
        resource_id=str(script.id),
        details={
            "script_name": script.name,
            "script_type": script.script_type,
            "description": script.description,
        },
    )
    
    return ScriptResponse(
        id=script.id,
        name=script.name,
        description=script.description,
        script_type=script.script_type,
        file_name=script.file_name,
        requires_root=script.requires_root,
    )


@router.get("/scripts", response_model=List[ScriptResponse])
async def list_scripts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Script listesi"""
    ansible_service = AnsibleService(db)
    scripts = ansible_service.get_all_scripts(user=current_user)
    
    return [
        ScriptResponse(
            id=s.id,
            name=s.name,
            description=s.description,
            script_type=s.script_type,
            file_name=s.file_name,
            requires_root=s.requires_root,
        )
        for s in scripts
    ]


@router.get("/scripts/{script_id}")
async def get_script(
    script_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Script detayı (YAML içeriği dahil)"""
    ansible_service = AnsibleService(db)
    script = ansible_service.get_script_by_id(script_id)
    
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Script bulunamadı",
        )
    
    # Customer root scriptleri göremez
    if current_user.role.value == "customer" and script.requires_root:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu script'e erişim yetkiniz yok",
        )
    
    return {
        "id": script.id,
        "name": script.name,
        "description": script.description,
        "playbook_content": script.playbook_content,
        "script_type": script.script_type,
        "file_name": script.file_name,
        "requires_root": script.requires_root,
    }


@router.put("/scripts/{script_id}")
async def update_script(
    script_id: int,
    script_data: ScriptCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Script güncelle (Admin only)"""
    ansible_service = AnsibleService(db)
    script = ansible_service.get_script_by_id(script_id)
    
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Script bulunamadı",
        )
    
    # Update script
    script.name = script_data.name
    script.description = script_data.description
    script.script_type = script_data.script_type
    script.playbook_content = script_data.playbook_content
    script.requires_root = script_data.requires_root
    
    script = ansible_service.refresh_script_file(script)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ansible_script_updated",
        resource_type="ansible_script",
        resource_id=str(script.id),
        details={
            "script_name": script.name,
            "script_type": script.script_type,
            "description": script.description,
        },
    )
    
    return ScriptResponse(
        id=script.id,
        name=script.name,
        description=script.description,
        script_type=script.script_type,
        file_name=script.file_name,
        requires_root=script.requires_root,
    )


@router.delete("/scripts/{script_id}")
async def delete_script(
    script_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Script sil (Admin only)"""
    ansible_service = AnsibleService(db)
    script = ansible_service.get_script_by_id(script_id)
    
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Script bulunamadı",
        )
    
    # Script'i sil (execution'ları kontrol etmeden)
    ansible_service.delete_script(script_id)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ansible_script_deleted",
        resource_type="ansible_script",
        resource_id=str(script.id),
        details={
            "script_name": script.name,
            "script_type": script.script_type,
        },
    )
    
    return {"message": "Script silindi"}


@router.post("/execute")
async def execute_ansible(
    request: ExecutionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Ansible script çalıştır"""
    ansible_service = AnsibleService(db)
    vm_service = VMService(db)
    
    # Script kontrolü
    script = ansible_service.get_script_by_id(request.script_id)
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Script bulunamadı",
        )
    
    # Customer root script çalıştıramaz
    if current_user.role.value == "customer" and script.requires_root:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Root scriptleri çalıştırma yetkiniz yok",
        )
    
    # Customer için username/password zorunlu
    # Admin için passwordless SSH tercih edilir, ancak username/password da kullanılabilir
    if current_user.role.value == "customer":
        if not request.become_user or not request.become_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Customer için username ve password zorunludur",
            )
    
    # VM'leri kontrol et ve IP'lerini al
    target_hosts = []
    for vm_id in request.target_vms:
        vm = vm_service.get_vm_by_id(vm_id, user=current_user)
        if not vm or not vm.ip_address:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"VM {vm_id} bulunamadı veya IP adresi yok",
            )
        target_hosts.append(vm.ip_address)
    
    # Execution oluştur
    execution = ansible_service.create_execution(
        script_id=request.script_id,
        executed_by=current_user.id,
        target_vms=request.target_vms,
        become_user=request.become_user,
        become_password=request.become_password,
    )
    
    # Audit log
    audit_service = AuditService()
    script_type_label = {"playbook": "YAML", "python": "Python script", "bash": "Bash script"}.get(script.script_type, script.script_type)
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ansible_execution_started",
        resource_type="ansible_execution",
        resource_id=str(execution.id),
        details={
            "script_id": request.script_id,
            "script_name": script.name,
            "script_type": script.script_type,
            "script_type_label": script_type_label,
            "target_vms": request.target_vms,
            "target_vm_count": len(request.target_vms),
        },
    )
    
    # Async execution başlat
    # Log script details before execution
    logger.info(f"[ANSIBLE_EXECUTE_ROUTE] Script ID: {script.id}, Script Name: {script.name}, Script Type: {script.script_type}, Target VMs: {request.target_vms}")
    logger.info(f"[ANSIBLE_EXECUTE_ROUTE] Script content length: {len(script.playbook_content) if script.playbook_content else 0} chars")
    
    result = await ansible_service.execute_ansible(
        execution_id=execution.id,
        script_content=script.playbook_content,
        script_type=script.script_type,
        target_hosts=target_hosts,
        become_user=request.become_user,
        become_password=request.become_password,
    )
    
    logger.info(f"[ANSIBLE_EXECUTE_ROUTE] Execution completed for execution_id={execution.id}, result status={result.get('status')}")
    
    return {"execution_id": execution.id, "status": result.get("status")}


@router.get("/executions", response_model=List[ExecutionResponse])
async def list_executions(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Execution listesi"""
    ansible_service = AnsibleService(db)
    executions = ansible_service.execution_repo.get_all(skip=skip, limit=limit)
    
    # Filter by user if customer
    if current_user.role.value == "customer":
        executions = [e for e in executions if e.executed_by == current_user.id]
    
    return [
        ExecutionResponse(
            id=e.id,
            script_id=e.script_id,
            target_vms=e.target_vms,
            status=e.status.value,
            output=e.output,
            error=e.error,
            started_at=e.started_at.isoformat() if e.started_at else None,
            completed_at=e.completed_at.isoformat() if e.completed_at else None,
            created_at=e.created_at.isoformat(),
            become_user=e.become_user,
        )
        for e in executions
    ]


@router.get("/executions/{execution_id}", response_model=ExecutionResponse)
async def get_execution(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Execution detayı"""
    ansible_service = AnsibleService(db)
    execution = ansible_service.execution_repo.get_by_id(execution_id)
    
    if not execution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Execution bulunamadı",
        )
    
    # Customer sadece kendi execution'larını görebilir
    if current_user.role.value == "customer" and execution.executed_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu execution'a erişim yetkiniz yok",
        )
    
    return ExecutionResponse(
        id=execution.id,
        script_id=execution.script_id,
        target_vms=execution.target_vms,
        status=execution.status.value,
        output=execution.get_output,
        error=execution.get_error,
        started_at=execution.started_at.isoformat() if execution.started_at else None,
        completed_at=execution.completed_at.isoformat() if execution.completed_at else None,
        created_at=execution.created_at.isoformat(),
        become_user=execution.become_user,
    )


@router.post("/executions/{execution_id}/logs")
async def append_execution_log(
    execution_id: int,
    log_data: ExecutionLogUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Append log lines to execution output (internal use by ansible-worker)"""
    internal_token = request.headers.get("X-Internal-Token")
    if settings.INTERNAL_API_TOKEN and internal_token != settings.INTERNAL_API_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
        )
    
    ansible_service = AnsibleService(db)
    execution = ansible_service.execution_repo.get_by_id(execution_id)
    if not execution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Execution bulunamadı",
        )
    
    # DB'ye log ekle
    ansible_service.execution_repo.append_output(execution, log_data.log or "")
    
    # Aktif WebSocket bağlantılarına anında gönder
    if log_data.log:
        await ws_manager.broadcast(execution_id, {
            "output": log_data.log,
            "status": execution.status.value,
        })
    
    return {"status": "success"}


@router.post("/install-node-exporter")
async def install_node_exporter(
    request: ExecutionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Node-exporter yükle (özel endpoint) - REMOVED"""
    # Node-exporter feature removed
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Node Exporter özelliği kaldırıldı. Bu endpoint artık desteklenmiyor.",
    )
        become_password=request.become_password,
    )
    
    return {"execution_id": execution.id, "status": result.get("status")}


@router.websocket("/logs/{execution_id}")
async def websocket_logs(websocket: WebSocket, execution_id: int, db: Session = Depends(get_db)):
    """WebSocket ile canlı log stream"""
    await websocket.accept()
    
    try:
        ansible_service = AnsibleService(db)
        execution = ansible_service.execution_repo.get_by_id(execution_id)
        
        if not execution:
            await websocket.send_json({"error": "Execution bulunamadı"})
            await websocket.close()
            return
        
        # WebSocket manager'a kaydet
        await ws_manager.connect(execution_id, websocket)
        
        # Mevcut output'u gönder
        if execution.get_output:
            await websocket.send_json({
                "status": execution.status.value,
                "output": execution.get_output,
                "error": execution.get_error or "",
            })
        
        # Execution durumunu takip et (sadece status değişiklikleri için)
        last_output_length = len(execution.get_output or "")
        while execution.status.value in ["pending", "running"]:
            # DB'den güncel durumu al
            execution = ansible_service.execution_repo.get_by_id(execution_id)
            if not execution:
                break
            
            # Sadece yeni output varsa gönder (log chunk'lar WebSocket manager üzerinden geliyor)
            current_output = execution.get_output or ""
            if len(current_output) > last_output_length:
                # Yeni output varsa gönder (ama genelde WebSocket manager'dan gelir)
                new_output = current_output[last_output_length:]
                if new_output:
                    await websocket.send_json({
                        "status": execution.status.value,
                        "output": new_output,
                        "error": execution.get_error or "",
                    })
                last_output_length = len(current_output)
            
            await asyncio.sleep(0.5)  # Daha sık kontrol et
        
        # Final durum
        execution = ansible_service.execution_repo.get_by_id(execution_id)
        if execution:
            await websocket.send_json({
                "status": execution.status.value,
                "output": execution.get_output or "",
                "error": execution.error or "",
                "completed": True,
            })
        
    except WebSocketDisconnect:
        logger.info("websocket_disconnected", execution_id=execution_id)
    except Exception as e:
        logger.error("websocket_error", execution_id=execution_id, error=str(e))
    finally:
        # WebSocket manager'dan kaldır
        await ws_manager.disconnect(execution_id, websocket)
        try:
            await websocket.close()
        except:
            pass


