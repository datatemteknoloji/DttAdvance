from fastapi import APIRouter, Depends, HTTPException, status, WebSocket, UploadFile, File, Form, Query, Response, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin
from app.models.user import User
from app.models.iam_settings import IAMSettings
from app.services.vm_service import VMService
from app.services.vcenter_service import VCenterService
from app.repositories.vcenter_repository import VCenterRepository
from app.services.prometheus_service import PrometheusService
from app.services.iso_upload_service import ISOUploadService
from app.services.host_target_service import HostTargetService
from app.services.html5_console_ticket_service import (
    Html5ConsoleTicketError,
    consume_html5_console_ticket,
    create_html5_console_ticket,
)
from app.core.audit import AuditService
from app.core.logging import get_logger
import json
import html
import paramiko
import asyncio
import ssl
import threading
import queue
import time
import os
import tempfile
import shutil
import uuid
from datetime import datetime, timedelta
from typing import Dict, Any
import httpx
import redis
from app.core.config import settings
from app.services.cache_service import get_json_cache, set_json_cache
from app.repositories.vm_repository import VMRepository
from app.utils.vm_list_cursor import decode_vm_list_cursor, validate_cursor_matches_request
import websockets

router = APIRouter()
logger = get_logger(__name__)

# Sync status ve VM list cache namespace anahtarları
SYNC_STATUS_KEY_PREFIX = "vm_sync_status:"
# VM_LIST_CACHE_BUSTER_KEY artık cache_service modülünde tanımlı
# (IAM endpoint'lerinden de invalidate edilebilmesi için ortak yerde).
from app.services.cache_service import (
    VM_LIST_CACHE_BUSTER_KEY,
    invalidate_vm_list_cache,
    get_vm_list_cache_buster,
)

# Redis client for snapshot progress
_redis_client = None

def get_redis_client():
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            db=settings.REDIS_DB
        )
    return _redis_client


def _sync_status_key(job_id: str) -> str:
    return f"{SYNC_STATUS_KEY_PREFIX}{job_id}"


def _set_sync_status(job_id: str, data: Dict[str, Any], ttl_seconds: int = 7200) -> None:
    set_json_cache(_sync_status_key(job_id), data, ttl_seconds=ttl_seconds)


def _get_sync_status(job_id: str) -> Optional[Dict[str, Any]]:
    data = get_json_cache(_sync_status_key(job_id))
    return data if isinstance(data, dict) else None


def _invalidate_vm_list_cache_namespace() -> None:
    """Backwards-compatible wrapper around shared invalidate_vm_list_cache()."""
    invalidate_vm_list_cache()


def _get_vm_list_cache_buster() -> str:
    """Backwards-compatible wrapper around shared get_vm_list_cache_buster()."""
    return get_vm_list_cache_buster()


def _get_bearer_token_from_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:]
    return None


@router.websocket("/{vm_id}/html5-console-ws")
async def html5_console_ws_proxy(
    websocket: WebSocket,
    vm_id: int,
    ticket: str = Query(...),
):
    """
    WebMKS WebSocket proxy.

    Browser only connects to DataCop (this endpoint). Backend acquires WebMKS ticket from vCenter
    and opens the real WebMKS websocket (often ESXi) server-side, then pipes frames both ways.

    This prevents exposing ESXi host/IP to the client and avoids first-use ESXi SSL prompts.
    """
    origin = websocket.headers.get("origin") or websocket.headers.get("Origin")

    # Client requested subprotocols (WMKS commonly uses: binary, vmware-vvc)
    subprotocol_header = websocket.headers.get("sec-websocket-protocol")
    subprotocols = None
    if subprotocol_header:
        subprotocols = [p.strip() for p in subprotocol_header.split(",") if p.strip()]

    # Choose a subprotocol to satisfy the WMKS client handshake.
    # Prefer "binary" when offered (WMKS expects binary frames).
    chosen_subprotocol = None
    if subprotocols:
        if "binary" in subprotocols:
            chosen_subprotocol = "binary"
        else:
            chosen_subprotocol = subprotocols[0]

    # Accept with selected subprotocol (critical; otherwise WMKS may immediately close)
    if chosen_subprotocol:
        await websocket.accept(subprotocol=chosen_subprotocol)
    else:
        await websocket.accept()

    logger.info(
        f"[HTML5 WS PROXY] accepted: vm_id={vm_id}, origin={origin}, "
        f"requested_subprotocols={subprotocols}, chosen_subprotocol={chosen_subprotocol}"
    )

    # Authenticate with the short-lived, VM-bound ticket from the generated console page.
    try:
        console_ticket = consume_html5_console_ticket(ticket, vm_id=vm_id)
        if console_ticket is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid console ticket")
            return
        username = console_ticket.username
    except Html5ConsoleTicketError as e:
        logger.warning(f"[HTML5 WS PROXY] ticket validation failed: {e}")
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR, reason="Ticket validation failed")
        return
    except Exception as e:
        logger.warning(f"[HTML5 WS PROXY] ticket validation failed: {e}")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Auth failed")
        return

    # Create short-lived DB session (do NOT keep open during the whole websocket)
    db = None
    console_info = None
    try:
        db = next(get_db())

        # Validate user exists (normal user or AD user)
        from app.repositories.user_repository import UserRepository
        from app.repositories.ad_repository import ADUserRepository
        from app.models.user import UserRole
        user_repo = UserRepository(db)
        user = user_repo.get_by_username(username)
        if user is None:
            ad_user_repo = ADUserRepository(db)
            ad_user = ad_user_repo.get_by_username(username)
            if not ad_user or not ad_user.is_active:
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="User not found")
                return
            if ad_user.user_role.value == "none":
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="No permission")
                return
            # Create synthetic user (kept for future permission checks if needed)
            user = User(
                id=1000000 + ad_user.id,
                username=ad_user.username,
                email=ad_user.email,
                role=UserRole.ADMIN if ad_user.user_role.value == "admin" else UserRole.CUSTOMER,
                customer_id=None,
            )

        # Fetch console ticket (vCenter service account, no vCenter login needed)
        vm_service = VMService(db)
        console_info = vm_service.get_console_ticket(vm_id)
        if not console_info:
            await websocket.close(code=status.WS_1011_INTERNAL_ERROR, reason="Failed to acquire ticket")
            return

        # Get VM info for audit log
        vm = vm_service.vm_repo.get_by_id(vm_id)
        vm_name = vm.name if vm else 'Unknown VM'

        # Audit log - HTML5 console WebSocket proxy access
        try:
            user_id = user.id if user and user.id <= 1000000 else None
            audit_service = AuditService()
            audit_service.log_action(
                db=db,
                user_id=user_id,
                action="vm_console_accessed",
                resource_type="vm",
                resource_id=str(vm_id),
                details={
                    "username": username,
                    "console_type": "html5",
                    "vm_id": vm_id,
                    "vm_name": vm_name
                },
            )
            logger.info(f"Audit log created for HTML5 console WebSocket access: VM {vm_id} ({vm_name}), user {username}")
        except Exception as e:
            logger.error(f"Audit log failed for HTML5 console WebSocket access (VM {vm_id}): {e}", exc_info=True)
            # Devam et, WebSocket bağlantısı kur

    except Exception as e:
        logger.error(f"[HTML5 WS PROXY] failed preflight: {e}", exc_info=True)
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR, reason="Proxy init failed")
        return
    finally:
        try:
            if db is not None:
                db.close()
        except Exception:
            pass

    webmks_ticket = console_info.get("webmks_ticket")
    webmks_host = console_info.get("webmks_host")
    webmks_port = console_info.get("webmks_port") or "443"

    if not webmks_ticket or not webmks_host:
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR, reason="Missing WebMKS data")
        return

    remote_url = f"wss://{webmks_host}:{webmks_port}/ticket/{webmks_ticket}"

    # Offer subprotocols upstream too (keep chosen first to encourage same selection)
    if subprotocols and chosen_subprotocol:
        subprotocols = [chosen_subprotocol] + [p for p in subprotocols if p != chosen_subprotocol]

    ssl_ctx = ssl._create_unverified_context()

    logger.info(
        f"[HTML5 WS PROXY] connecting upstream: host(hidden) port={webmks_port} "
        f"subprotocols={subprotocols} vm_id={vm_id}"
    )

    try:
        async with websockets.connect(
            remote_url,
            ssl=ssl_ctx,
            subprotocols=subprotocols,
            ping_interval=None,
            max_size=None,
        ) as upstream:
            logger.info(
                f"[HTML5 WS PROXY] upstream connected: vm_id={vm_id}, upstream_subprotocol={upstream.subprotocol}"
            )

            async def client_to_upstream():
                try:
                    while True:
                        msg = await websocket.receive()
                        if msg.get("type") == "websocket.disconnect":
                            break
                        if "bytes" in msg and msg["bytes"] is not None:
                            await upstream.send(msg["bytes"])
                        elif "text" in msg and msg["text"] is not None:
                            await upstream.send(msg["text"])
                except Exception as e:
                    logger.debug(f"[HTML5 WS PROXY] client_to_upstream ended: {e}")
                finally:
                    try:
                        await upstream.close()
                    except Exception:
                        pass

            async def upstream_to_client():
                try:
                    while True:
                        data = await upstream.recv()
                        if isinstance(data, (bytes, bytearray)):
                            await websocket.send_bytes(bytes(data))
                        else:
                            await websocket.send_text(str(data))
                except Exception as e:
                    logger.debug(f"[HTML5 WS PROXY] upstream_to_client ended: {e}")
                finally:
                    try:
                        await websocket.close()
                    except Exception:
                        pass

            await asyncio.gather(client_to_upstream(), upstream_to_client())

    except Exception as e:
        logger.warning(f"[HTML5 WS PROXY] upstream websocket error: {e}")
        try:
            await websocket.close(code=status.WS_1011_INTERNAL_ERROR, reason="Upstream WS error")
        except Exception:
            pass



class VMResponse(BaseModel):
    id: int
    name: str
    vcenter_name: Optional[str] = None  # vCenter adı (VMware'den alınan gerçek ad)
    ip_address: Optional[str]
    power_state: str
    cpu_count: int
    memory_mb: int
    os_version: Optional[str]
    tags: List[dict]
    iso_mounted: Optional[bool] = False
    iso_mounted_path: Optional[str] = None
    disk_count: Optional[int] = None
    disk_total_gb: Optional[float] = None
    vm_tools_version: Optional[str] = None
    
    class Config:
        from_attributes = True


class VMPaginatedResponse(BaseModel):
    items: List[VMResponse]
    total: int
    page: int
    page_size: int
    powered_on: int = 0
    powered_off: int = 0
    suspended: int = 0
    unknown: int = 0
    next_cursor: Optional[str] = None
    has_more: bool = False


def _disk_total_gb_for_api(vm) -> Optional[float]:
    """Prefer denormalized column; fallback to vm_metadata during transition."""
    cached = getattr(vm, "disk_total_gb_cached", None)
    if cached is not None:
        return cached
    meta = (vm.vm_metadata or {}) if hasattr(vm, "vm_metadata") else {}
    return meta.get("disk_total_gb")


def _vm_tools_version_for_api(vm) -> Optional[str]:
    """Prefer denormalized column; fallback to vm_metadata during transition."""
    cached = getattr(vm, "vm_tools_version_cached", None)
    if cached is not None and str(cached).strip():
        return str(cached).strip()
    meta = (vm.vm_metadata or {}) if hasattr(vm, "vm_metadata") else {}
    tv = meta.get("vm_tools_version")
    if tv is None or (isinstance(tv, str) and not tv.strip()):
        return None
    return str(tv).strip()


class PowerOnRequest(BaseModel):
    vm_id: int


class PowerOffRequest(BaseModel):
    vm_id: int


class RebootRequest(BaseModel):
    vm_id: int


class PowerActionRequest(BaseModel):
    vm_id: int
    action: str  # "power_on", "power_off", "shutdown_guest", "hard_stop", "reset", "restart_guest"


class SnapshotRequest(BaseModel):
    vm_id: int
    snapshot_name: str
    description: str = ""
    include_memory: bool = False


class ISOMountRequest(BaseModel):
    vm_id: int
    datastore_path: str


class ISODisconnectRequest(BaseModel):
    vm_id: int


class ISODisconnectResponse(BaseModel):
    status: str
    message: str


class ISOFileResponse(BaseModel):
    name: str
    datastore_path: str
    size: Optional[int] = None
    modified: Optional[str] = None  # ISO 8601 from vCenter DatastoreBrowser
    file_type: Optional[str] = None  # e.g. ISO


class ISOMountedStatus(BaseModel):
    mounted: bool
    datastore_path: Optional[str] = None
    iso_name: Optional[str] = None


@router.get("", response_model=VMPaginatedResponse)
async def list_vms(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    pagination: str = Query(default="offset", description="offset (page) veya keyset (cursor)"),
    cursor: Optional[str] = Query(default=None, description="Keyset: önceki yanıtın next_cursor değeri"),
    sort_field: str = Query(default="name"),
    sort_order: str = Query(default="asc"),
    search_term: Optional[str] = Query(default=None),
    search_type: Optional[str] = Query(default="name_or_ip"),
    show_all: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get list of VMs with RBAC filtering.
    
    Returns all VMs that the current user has access to based on IAM permissions.
    Admin users see all VMs, customer users see only VMs assigned to their host targets.
    
    **Authentication:** Required (JWT token)
    
    **Authorization:**
    - Admin users: See all VMs
    - Customer users: See only VMs with matching host targets
    
    **Response (200 OK):**
    ```json
    [
      {
        "id": 1,
        "name": "VM-001",
        "vcenter_name": "VCENTER01",
        "ip_address": "192.168.1.100",
        "power_state": "POWERED_ON",
        "cpu_count": 4,
        "memory_mb": 8192,
        "os_version": "Ubuntu 22.04",
        "tags": [{"name": "environment", "value": "production"}],
        "iso_mounted": false,
        "iso_mounted_path": null,
        "disk_count": 2,
        "disk_total_gb": 100.5,
        "vm_tools_version": "12.0.0"
      }
    ]
    ```
    
    **Error Responses:**
    - `401 Unauthorized`: Missing or invalid authentication token
    - `403 Forbidden`: User does not have permission to view VMs
    
    **Example:**
    ```bash
    curl -X GET "http://localhost:8000/api/v1/vms" \
      -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
    ```
    """
    vm_service = VMService(db)

    if pagination not in ("offset", "keyset"):
        raise HTTPException(status_code=400, detail="Invalid pagination mode")

    use_keyset = pagination == "keyset" and VMRepository.supports_keyset_pagination(sort_field)

    cache_key = (
        f"vms:list:{current_user.id}:{pagination}:{cursor or ''}:{page}:{page_size}:{sort_field}:{sort_order}:"
        f"{search_type}:{search_term or ''}:{show_all}:{_get_vm_list_cache_buster()}"
    )
    cached = get_json_cache(cache_key)
    if cached and isinstance(cached, dict) and isinstance(cached.get("items"), list):
        return cached

    next_cursor_val: Optional[str] = None
    has_more_val = False

    if use_keyset:
        cursor_payload = None
        if cursor:
            try:
                raw = decode_vm_list_cursor(cursor)
                validate_cursor_matches_request(
                    raw,
                    sort_field,
                    sort_order,
                    search_term,
                    search_type,
                    show_all,
                )
                cursor_payload = raw
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc) or "Invalid cursor") from exc
        vms, total, power_counts, next_cursor_val, has_more_val = vm_service.get_vms_paginated_keyset(
            user=current_user,
            page_size=page_size,
            sort_field=sort_field,
            sort_order=sort_order,
            search_term=search_term,
            search_type=search_type,
            show_all=show_all,
            cursor_payload=cursor_payload,
        )
    else:
        vms, total, power_counts = vm_service.get_vms_paginated(
            user=current_user,
            page=page,
            page_size=page_size,
            sort_field=sort_field,
            sort_order=sort_order,
            search_term=search_term,
            search_type=search_type,
            show_all=show_all,
        )
        has_more_val = page * page_size < total

    items: List[VMResponse] = []
    for v in vms:
        vm_metadata = (v.vm_metadata or {}) if hasattr(v, "vm_metadata") else {}
        items.append(VMResponse(
            id=v.id,
            name=v.name,
            vcenter_name=v.vcenter.environment_name if v.vcenter else None,  # vCenter environment name (örn: VCENTER01)
            ip_address=v.get_ip_address,
            power_state=v.power_state.value,
            cpu_count=v.cpu_count,
            memory_mb=v.memory_mb,
            os_version=v.os_version,
            tags=v.tags or [],
            iso_mounted=v.iso_mounted if hasattr(v, 'iso_mounted') else False,
            iso_mounted_path=v.iso_mounted_path if hasattr(v, 'iso_mounted_path') else None,
            disk_count=vm_metadata.get("disk_count"),
            disk_total_gb=_disk_total_gb_for_api(v),
            vm_tools_version=_vm_tools_version_for_api(v),
        ))

    response = VMPaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        powered_on=power_counts.get("powered_on", 0),
        powered_off=power_counts.get("powered_off", 0),
        suspended=power_counts.get("suspended", 0),
        unknown=power_counts.get("unknown", 0),
        next_cursor=next_cursor_val,
        has_more=has_more_val,
    )
    set_json_cache(cache_key, response.model_dump(), ttl_seconds=30)
    return response


@router.get("/{vm_id}/snapshots")
async def list_vm_snapshots(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tekil VM snapshot listesi"""
    vm_service = VMService(db)
    snaps = vm_service.get_vm_snapshots(vm_id, user=current_user)
    return snaps


@router.delete("/{vm_id}/snapshots/{snapshot_id}")
async def delete_vm_snapshot(
    vm_id: int,
    snapshot_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tekil VM snapshot sil"""
    vm_service = VMService(db)
    ok = vm_service.delete_vm_snapshot(vm_id, snapshot_id, user=current_user)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Snapshot silinemedi",
        )
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id if current_user.id <= 1000000 else None,
        action="vm_snapshot_deleted",
        resource_type="vm",
        resource_id=str(vm_id),
        details={
            "snapshot_id": snapshot_id,
            "username": current_user.username,
        },
    )
    return {"status": "success"}


@router.delete("/{vm_id}/snapshots")
async def delete_all_vm_snapshots(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """VM'in tüm snapshot'larını sil"""
    vm_service = VMService(db)
    snaps = vm_service.get_vm_snapshots(vm_id, user=current_user)
    if not snaps:
        return {"status": "success", "deleted": 0}

    deleted = 0
    for snap in snaps:
        snap_id = snap.get("id")
        if not snap_id:
            continue
        ok = vm_service.delete_vm_snapshot(vm_id, snap_id, user=current_user)
        if ok:
            deleted += 1

    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id if current_user.id <= 1000000 else None,
        action="vm_snapshots_deleted_all",
        resource_type="vm",
        resource_id=str(vm_id),
        details={
            "deleted_count": deleted,
            "username": current_user.username,
        },
    )
    return {"status": "success", "deleted": deleted}

@router.get("/{vm_id}", response_model=VMResponse)
async def get_vm(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get detailed information about a specific VM.
    
    Returns detailed VM information including power state, hardware configuration,
    and metadata. Access is controlled by IAM permissions (host targets).
    
    **Authentication:** Required (JWT token)
    
    **Authorization:**
    - Admin users: Can access any VM
    - Customer users: Can only access VMs with matching host targets
    
    **Path Parameters:**
    - `vm_id` (integer, required): VM ID
    
    **Response (200 OK):**
    ```json
    {
      "id": 1,
      "name": "VM-001",
      "vcenter_name": "VCENTER01",
      "ip_address": "192.168.1.100",
      "power_state": "POWERED_ON",
      "cpu_count": 4,
      "memory_mb": 8192,
      "os_version": "Ubuntu 22.04",
      "tags": [{"name": "environment", "value": "production"}],
      "iso_mounted": false,
      "iso_mounted_path": null,
      "disk_count": 2,
      "disk_total_gb": 100.5,
      "vm_tools_version": "12.0.0"
    }
    ```
    
    **Error Responses:**
    - `401 Unauthorized`: Missing or invalid authentication token
    - `403 Forbidden`: User does not have permission to access this VM
    - `404 Not Found`: VM not found or user does not have access
    
    **Example:**
    ```bash
    curl -X GET "http://localhost:8000/api/v1/vms/1" \
      -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
    ```
    """
    vm_service = VMService(db)
    vm = vm_service.get_vm_by_id(vm_id, user=current_user)
    
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
    )
    
    vm_metadata = (vm.vm_metadata or {}) if hasattr(vm, "vm_metadata") else {}
    return VMResponse(
        id=vm.id,
        name=vm.name,
        vcenter_name=vm.vcenter.environment_name if vm.vcenter else None,
        ip_address=vm.get_ip_address,
        power_state=vm.power_state.value,
        cpu_count=vm.cpu_count,
        memory_mb=vm.memory_mb,
        os_version=vm.os_version,
        tags=vm.tags or [],
        iso_mounted=vm.iso_mounted if hasattr(vm, "iso_mounted") else False,
        iso_mounted_path=vm.iso_mounted_path if hasattr(vm, "iso_mounted_path") else None,
        disk_count=vm_metadata.get("disk_count"),
        disk_total_gb=_disk_total_gb_for_api(vm),
        vm_tools_version=_vm_tools_version_for_api(vm),
    )


@router.get("/{vm_id}/summary")
async def get_vm_summary(
    vm_id: int,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tekil VM özet bilgisi (cache destekli)"""
    vm_service = VMService(db)
    result = vm_service.get_vm_summary_cached(vm_id, user=current_user)

    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM summary bulunamadı",
        )

    if isinstance(result, dict) and result.get("generated_at"):
        response.headers["X-Generated-At"] = result["generated_at"]
        return result.get("data", result)

    return result

@router.post("/{vm_id}/refresh")
async def refresh_vm(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tek bir VM'yi vCenter'dan güncelle (hızlı refresh)"""
    vm_service = VMService(db)
    
    # Önce RBAC kontrolü yap
    vm = vm_service.get_vm_by_id(vm_id, user=current_user)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı veya erişim izniniz yok",
        )
    
    # VM'yi vCenter'dan güncelle
    success = vm_service.refresh_single_vm_from_vcenter(vm_id)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="VM güncellenemedi",
        )
    
    # Güncellenmiş VM bilgilerini getir
    updated_vm = vm_service.get_vm_by_id(vm_id, user=current_user)
    if not updated_vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Güncellenmiş VM bulunamadı",
        )
    
    vm_metadata = (updated_vm.vm_metadata or {}) if hasattr(updated_vm, "vm_metadata") else {}
    _invalidate_vm_list_cache_namespace()

    return VMResponse(
        id=updated_vm.id,
        name=updated_vm.name,
        vcenter_name=updated_vm.vcenter.environment_name if updated_vm.vcenter else None,  # vCenter environment name
        ip_address=updated_vm.get_ip_address,
        power_state=updated_vm.power_state.value,
        cpu_count=updated_vm.cpu_count,
        memory_mb=updated_vm.memory_mb,
        os_version=updated_vm.os_version,
        tags=updated_vm.tags or [],
        iso_mounted=updated_vm.iso_mounted or False,
        iso_mounted_path=updated_vm.iso_mounted_path,
        disk_count=vm_metadata.get("disk_count"),
        disk_total_gb=_disk_total_gb_for_api(updated_vm),
        vm_tools_version=_vm_tools_version_for_api(updated_vm),
    )


@router.post("/power")
async def power_action(
    request: PowerActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Perform power operations on a VM (power on, off, restart, suspend).
    
    This endpoint supports all power operations: power on, power off, restart, and suspend.
    Access and permissions are controlled by IAM (host targets and host permissions).
    
    **Authentication:** Required (JWT token)
    
    **Authorization:**
    - Admin users: Can perform power operations on any VM
    - Customer users: Must have power permission and matching host targets
    
    **Request Body:**
    ```json
    {
      "vm_id": 1,
      "action": "power_on"  // Options: "power_on", "power_off", "restart", "suspend"
    }
    ```
    
    **Response (200 OK):**
    ```json
    {
      "success": true,
      "message": "VM power operation completed successfully",
      "vm_id": 1,
      "action": "power_on",
      "power_state": "POWERED_ON"
    }
    ```
    
    **Error Responses:**
    - `400 Bad Request`: Invalid action or VM ID
    - `401 Unauthorized`: Missing or invalid authentication token
    - `403 Forbidden`: User does not have power permission for this VM
    - `404 Not Found`: VM not found or user does not have access
    - `500 Internal Server Error`: vCenter connection error or operation failed
    
    **Power Actions:**
    - `power_on`: Start the VM
    - `power_off`: Shut down the VM (hard shutdown)
    - `restart`: Restart the VM
    - `suspend`: Suspend the VM
    
    **Example:**
    ```bash
    curl -X POST "http://localhost:8000/api/v1/vms/power" \
      -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"vm_id": 1, "action": "power_on"}'
    ```
    """
    vm_service = VMService(db)
    
    # Önce VM'yi al (audit log için VM adını kullanacağız)
    vm = vm_service.get_vm_by_id(request.vm_id, user=current_user)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı veya erişim izniniz yok",
        )
    
    # Power permission kontrolü (admin değilse)
    if current_user.role.value == "customer":
        from app.repositories.ad_repository import ADUserRepository
        from app.repositories.user_repository import UserRepository
        from app.services.user_service import UserService
        from app.models.ad_user import ADUser
        from app.models.host_permissions import ADUserHostPermissions, ADGroupHostPermissions
        from sqlalchemy.orm import joinedload
        from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
        
        # Kullanıcının power permission'ı olup olmadığını kontrol et
        host_target_service = HostTargetService(db)
        
        # VM'nin host target'larını çıkar
        vm_targets = host_target_service._extract_target_names_from_tags(vm.tags or [])
        
        # Local user mı AD user mı kontrol et
        if current_user.user_type.value == "local":
            user_service = UserService(db)
            user_permissions = user_service.get_user_host_permissions(current_user.id)
            
            # VM'nin host target'larından en az biri kullanıcının target'larında olmalı
            user_targets = user_service.get_user_host_targets(current_user.id)
            if not vm_targets or not any(target in user_targets for target in vm_targets):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # Power permission kontrolü
            if not user_permissions.get("power_permission", False):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için power işlemi yapma yetkiniz yok",
                )
        else:
            # AD user için permission kontrolü
            ad_user_repo = ADUserRepository(db)
            # Eager load relationships
            ad_user = db.query(ADUser).options(
                joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
                joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
                joinedload(ADUser.host_permissions)
            ).filter(ADUser.username == current_user.username).first()
            
            if not ad_user:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Kullanıcı bulunamadı",
                )
            
            # Effective host targets kontrolü
            effective_targets = host_target_service.get_effective_host_targets_for_ad_user(ad_user)
            if not effective_targets:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # VM'nin host target'larını kontrol et
            effective_target_names = [t.name if hasattr(t, 'name') else str(t) for t in effective_targets]
            if not vm_targets or not any(target in effective_target_names for target in vm_targets):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # Power permission kontrolü
            user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
            
            if user_has_direct_targets:
                # User has direct targets, use only user permissions
                user_permissions = ad_user.host_permissions
                if not user_permissions:
                    # Default permissions: console=True, power=False, iso=False
                    power_permission = False
                else:
                    power_permission = user_permissions.power_permission
            else:
                # User has no direct targets, use group permissions
                power_permission = False
                if ad_user.groups:
                    for group in ad_user.groups:
                        group_permissions = db.query(ADGroupHostPermissions).filter(
                            ADGroupHostPermissions.ad_group_id == group.id
                        ).first()
                        if group_permissions:
                            power_permission = power_permission or group_permissions.power_permission
            
            if not power_permission:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için power işlemi yapma yetkiniz yok",
                )
    
    # Action mapping
    action_map = {
        "power_on": {
            "method": vm_service.power_on_vm,
            "action_name": "vm_power_on",
            "action_display": "Power On",
            "success_message": "VM açıldı",
            "error_message": "VM açılamadı"
        },
        "power_off": {
            "method": vm_service.power_off_vm,
            "action_name": "vm_power_off",
            "action_display": "Power Off",
            "success_message": "VM kapatıldı",
            "error_message": "VM kapatılamadı"
        },
        "shutdown_guest": {
            "method": vm_service.shutdown_guest_vm,
            "action_name": "vm_shutdown_guest",
            "action_display": "Shut Down Guest OS",
            "success_message": "Guest OS kapatıldı",
            "error_message": "Guest OS kapatılamadı"
        },
        "hard_stop": {
            "method": vm_service.power_off_vm,
            "action_name": "vm_hard_stop",
            "action_display": "Hard Stop",
            "success_message": "VM hard stop edildi",
            "error_message": "VM hard stop edilemedi"
        },
        "reset": {
            "method": vm_service.reset_vm,
            "action_name": "vm_reset",
            "action_display": "Reset",
            "success_message": "VM reset edildi",
            "error_message": "VM reset edilemedi"
        },
        "restart_guest": {
            "method": vm_service.restart_guest_vm,
            "action_name": "vm_restart_guest",
            "action_display": "Restart Guest OS",
            "success_message": "Guest OS yeniden başlatıldı",
            "error_message": "Guest OS yeniden başlatılamadı"
        }
    }
    
    if request.action not in action_map:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Geçersiz action: {request.action}",
        )
    
    action_config = action_map[request.action]
    
    # Power işlemini gerçekleştir
    try:
        # User bilgisini metodlara geçir (power_on_vm, power_off_vm için)
        # power_on_vm, power_off_vm metodları user parametresi alıyor
        # hard_stop da power_off_vm kullanıyor, user geçirmeli
        if request.action in ["power_on", "power_off", "hard_stop"]:
            result = action_config["method"](request.vm_id, user=current_user)
        else:
            # Diğer metodlar (reset, shutdown_guest, restart_guest) şu an user parametresi almıyor
            result = action_config["method"](request.vm_id)
    except Exception as e:
        logger.error(f"Power action failed: {action_config['action_display']} for VM {request.vm_id}", exc_info=True)
        # Özel hata mesajları
        if request.action == "restart_guest":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Restart Guest OS başarısız: Guest tools çalışmıyor olabilir veya VM hazır değil",
            )
        elif request.action == "reset":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Reset başarısız: VM kapalı durumda olabilir",
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=action_config["error_message"],
            )
    
    if not result:
        # Özel hata mesajları
        if request.action == "restart_guest":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Restart Guest OS başarısız: Guest tools çalışmıyor olabilir veya VM hazır değil",
            )
        elif request.action == "reset":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Reset başarısız: VM kapalı durumda olabilir",
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=action_config["error_message"],
            )
    
    # Güncellenmiş VM bilgilerini al
    updated_vm = vm_service.get_vm_by_id(request.vm_id, user=current_user)
    
    # Detaylı audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id if current_user.id <= 1000000 else None,
        action=action_config["action_name"],
        resource_type="vm",
        resource_id=str(request.vm_id),
        details={
            "username": current_user.username,
            "vm_name": vm.name,
            "vm_id": vm.vm_id,
            "vcenter_id": vm.vcenter_id,
            "vcenter_name": vm.vcenter.environment_name if vm.vcenter else None,
            "action": action_config["action_display"],
            "previous_power_state": vm.power_state.value if vm.power_state else None,
            "new_power_state": updated_vm.power_state.value if updated_vm and updated_vm.power_state else None,
            "previous_ip": vm.get_ip_address,
            "new_ip": updated_vm.get_ip_address if updated_vm else None,
            "timestamp": datetime.utcnow().isoformat(),
        },
    )

    _invalidate_vm_list_cache_namespace()
    return {
        "status": "success",
        "message": action_config["success_message"],
        "vm": {
            "id": updated_vm.id if updated_vm else vm.id,
            "name": updated_vm.name if updated_vm else vm.name,
            "power_state": updated_vm.power_state.value if updated_vm and updated_vm.power_state else vm.power_state.value,
            "ip_address": updated_vm.get_ip_address if updated_vm else vm.get_ip_address,
        }
    }


@router.post("/power-on")
async def power_on_vm(
    request: PowerOnRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """VM aç (eski endpoint - uyumluluk için)"""
    return await power_action(
        PowerActionRequest(vm_id=request.vm_id, action="power_on"),
        db=db,
        current_user=current_user
    )


@router.post("/power-off")
async def power_off_vm(
    request: PowerOffRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """VM kapat"""
    vm_service = VMService(db)
    
    # Önce VM'yi al (audit log için VM adını kullanacağız)
    vm = vm_service.get_vm_by_id(request.vm_id, user=current_user)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı veya erişim izniniz yok",
        )
    
    result = vm_service.power_off_vm(request.vm_id, user=current_user)
    
    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM kapatılamadı",
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id if current_user.id <= 1000000 else None,
        action="vm_power_off",
        resource_type="vm",
        resource_id=str(request.vm_id),
        details={
            "username": current_user.username,
            "vm_name": vm.name,  # VM adını ekle
        },
    )

    _invalidate_vm_list_cache_namespace()
    return {"status": "success", "message": "VM kapatıldı"}


@router.post("/reboot")
async def reboot_vm(
    request: RebootRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """VM yeniden başlat"""
    vm_service = VMService(db)
    
    # Önce RBAC kontrolü yap
    vm = vm_service.get_vm_by_id(request.vm_id, user=current_user)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı veya erişim izniniz yok",
        )
    
    result = vm_service.reboot_vm(request.vm_id, user=current_user)
    
    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM yeniden başlatılamadı",
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id if current_user.id <= 1000000 else None,
        action="vm_reboot",
        resource_type="vm",
        resource_id=str(request.vm_id),
        details={
            "username": current_user.username,
            "vm_name": vm.name,  # VM adını ekle
        },
    )

    _invalidate_vm_list_cache_namespace()
    return {"status": "success", "message": "VM yeniden başlatılıyor"}


@router.post("/snapshot")
async def create_snapshot(
    request: SnapshotRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    language: str = Query("tr", description="Kullanıcı dili (tr/en)"),
):
    """
    Create a VM snapshot (asynchronous operation).
    
    Creates a snapshot of a VM. This is an asynchronous operation that runs in the background.
    The operation returns a task ID that can be used to track progress.
    
    **Authentication:** Required (JWT token)
    
    **Authorization:**
    - Admin users: Can create snapshots for any VM
    - Customer users: Must have snapshot permission and matching host targets
    
    **Request Body:**
    ```json
    {
      "vm_id": 1,
      "snapshot_name": "Pre-update snapshot",
      "description": "Snapshot before system update",
      "include_memory": false
    }
    ```
    
    **Query Parameters:**
    - `language` (string, optional): User language for messages ("tr" or "en", default: "tr")
    
    **Response (200 OK):**
    ```json
    {
      "task_id": "snapshot-task-12345",
      "status": "started",
      "message": "Snapshot creation started",
      "vm_id": 1
    }
    ```
    
    **Error Responses:**
    - `400 Bad Request`: Invalid request parameters
    - `401 Unauthorized`: Missing or invalid authentication token
    - `403 Forbidden`: User does not have snapshot permission for this VM
    - `404 Not Found`: VM not found or user does not have access
    - `500 Internal Server Error`: vCenter connection error or operation failed
    
    **Note:**
    - Snapshot creation is asynchronous. Use the returned `task_id` to check progress.
    - `include_memory` option creates a memory snapshot (larger, but preserves VM state)
    - Without `include_memory`, only disk state is saved
    
    **Example:**
    ```bash
    curl -X POST "http://localhost:8000/api/v1/vms/snapshot?language=en" \
      -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
      -H "Content-Type: application/json" \
      -d '{
        "vm_id": 1,
        "snapshot_name": "Pre-update snapshot",
        "description": "Snapshot before system update",
        "include_memory": false
      }'
    ```
    """
    vm_service = VMService(db)
    
    # Önce VM'yi al (permission kontrolü için)
    vm = vm_service.get_vm_by_id(request.vm_id, user=current_user)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı veya erişim izniniz yok",
        )
    
    # Snapshot permission kontrolü (admin değilse)
    if current_user.role.value == "customer":
        from app.repositories.ad_repository import ADUserRepository
        from app.services.user_service import UserService
        from app.models.ad_user import ADUser
        from app.models.host_permissions import ADUserHostPermissions, ADGroupHostPermissions
        from sqlalchemy.orm import joinedload
        from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
        from app.services.host_target_service import HostTargetService
        
        # Kullanıcının snapshot permission'ı olup olmadığını kontrol et
        host_target_service = HostTargetService(db)
        
        # VM'nin host target'larını çıkar
        vm_targets = host_target_service._extract_target_names_from_tags(vm.tags or [])
        
        # Local user mı AD user mı kontrol et
        if current_user.user_type.value == "local":
            user_service = UserService(db)
            user_permissions = user_service.get_user_host_permissions(current_user.id)
            
            # VM'nin host target'larından en az biri kullanıcının target'larında olmalı
            user_targets = user_service.get_user_host_targets(current_user.id)
            if not vm_targets or not any(target in user_targets for target in vm_targets):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # Snapshot permission kontrolü
            if not user_permissions.get("snapshot_permission", False):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için snapshot oluşturma yetkiniz yok",
                )
        else:
            # AD user için permission kontrolü
            ad_user_repo = ADUserRepository(db)
            # Eager load relationships
            ad_user = db.query(ADUser).options(
                joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
                joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
                joinedload(ADUser.host_permissions)
            ).filter(ADUser.username == current_user.username).first()
            
            if not ad_user:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Kullanıcı bulunamadı",
                )
            
            # Effective host targets kontrolü
            effective_targets = host_target_service.get_effective_host_targets_for_ad_user(ad_user)
            if not effective_targets:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # VM'nin host target'larını kontrol et
            effective_target_names = [t.name if hasattr(t, 'name') else str(t) for t in effective_targets]
            if not vm_targets or not any(target in effective_target_names for target in vm_targets):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # Snapshot permission kontrolü
            user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
            
            if user_has_direct_targets:
                # User has direct targets, use only user permissions
                user_permissions = ad_user.host_permissions
                if not user_permissions:
                    snapshot_permission = False
                else:
                    snapshot_permission = user_permissions.snapshot_permission
            else:
                # User has no direct targets, use group permissions
                snapshot_permission = False
                if ad_user.groups:
                    for group in ad_user.groups:
                        group_permissions = db.query(ADGroupHostPermissions).filter(
                            ADGroupHostPermissions.ad_group_id == group.id
                        ).first()
                        if group_permissions:
                            snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
            
            if not snapshot_permission:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için snapshot oluşturma yetkiniz yok",
                )
    
    # Memory dahil snapshot'lar çok uzun sürebilir, async task olarak çalıştır
    if request.include_memory:
        from celery_app import create_snapshot_async_task
        
        # Celery task'ı başlat
        task = create_snapshot_async_task.delay(
            vm_id=request.vm_id,
            snapshot_name=request.snapshot_name,
            description=request.description or "",
            include_memory=request.include_memory,
            user_id=current_user.id if current_user.id <= 1000000 else None,
            username=current_user.username,
            language=language
        )
        
        logger.info(f"Snapshot task queued: {task.id} for VM: {request.vm_id}, snapshot: {request.snapshot_name} by user: {current_user.username}")
        
        # Initial progress'i Redis'e yaz
        redis_client = get_redis_client()
        progress_data = {
            "task_id": task.id,
            "vm_id": request.vm_id,
            "snapshot_name": request.snapshot_name,
            "status": "queued",
            "progress": 5,
            "message": f"Snapshot kuyruğa alındı: {request.snapshot_name}",
            "updated_at": datetime.utcnow().isoformat(),
        }
        redis_client.setex(f"snapshot_task:{task.id}", 7200, json.dumps(progress_data))
        
        return {
            "status": "async",
            "async": True,
            "task_id": task.id,
            "message": f"Snapshot işlemi başlatıldı: {request.snapshot_name}",
            "status_url": f"/api/v1/vms/snapshot/status/{task.id}"
        }
    
    # Memory olmadan snapshot hızlı, sync olarak çalıştır
    vm_service = VMService(db)
    
    # Önce VM'yi al (audit log için VM adını kullanacağız)
    vm = vm_service.get_vm_by_id(request.vm_id, user=current_user)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı veya erişim izniniz yok",
        )
    
    # Snapshot permission kontrolü (admin değilse)
    if current_user.role.value == "customer":
        from app.repositories.ad_repository import ADUserRepository
        from app.services.user_service import UserService
        from app.models.ad_user import ADUser
        from app.models.host_permissions import ADUserHostPermissions, ADGroupHostPermissions
        from sqlalchemy.orm import joinedload
        from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
        from app.services.host_target_service import HostTargetService
        
        # Kullanıcının snapshot permission'ı olup olmadığını kontrol et
        host_target_service = HostTargetService(db)
        
        # VM'nin host target'larını çıkar
        vm_targets = host_target_service._extract_target_names_from_tags(vm.tags or [])
        
        # Local user mı AD user mı kontrol et
        if current_user.user_type.value == "local":
            user_service = UserService(db)
            user_permissions = user_service.get_user_host_permissions(current_user.id)
            
            # VM'nin host target'larından en az biri kullanıcının target'larında olmalı
            user_targets = user_service.get_user_host_targets(current_user.id)
            if not vm_targets or not any(target in user_targets for target in vm_targets):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # Snapshot permission kontrolü
            if not user_permissions.get("snapshot_permission", False):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için snapshot oluşturma yetkiniz yok",
                )
        else:
            # AD user için permission kontrolü
            ad_user_repo = ADUserRepository(db)
            # Eager load relationships
            ad_user = db.query(ADUser).options(
                joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
                joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
                joinedload(ADUser.host_permissions)
            ).filter(ADUser.username == current_user.username).first()
            
            if not ad_user:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Kullanıcı bulunamadı",
                )
            
            # Effective host targets kontrolü
            effective_targets = host_target_service.get_effective_host_targets_for_ad_user(ad_user)
            if not effective_targets:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # VM'nin host target'larını kontrol et
            effective_target_names = [t.name if hasattr(t, 'name') else str(t) for t in effective_targets]
            if not vm_targets or not any(target in effective_target_names for target in vm_targets):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için erişim izniniz yok",
                )
            
            # Snapshot permission kontrolü
            user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
            
            if user_has_direct_targets:
                # User has direct targets, use only user permissions
                user_permissions = ad_user.host_permissions
                if not user_permissions:
                    snapshot_permission = False
                else:
                    snapshot_permission = user_permissions.snapshot_permission
            else:
                # User has no direct targets, use group permissions
                snapshot_permission = False
                if ad_user.groups:
                    for group in ad_user.groups:
                        group_permissions = db.query(ADGroupHostPermissions).filter(
                            ADGroupHostPermissions.ad_group_id == group.id
                        ).first()
                        if group_permissions:
                            snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
            
            if not snapshot_permission:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Bu VM için snapshot oluşturma yetkiniz yok",
                )
    
    snapshot_id = vm_service.create_snapshot(
        request.vm_id,
        request.snapshot_name,
        request.description,
        request.include_memory,
    )
    
    if not snapshot_id:
        # Audit log (hata durumu)
        audit_service = AuditService()
        audit_service.log_action(
            db=db,
            user_id=current_user.id if current_user.id <= 1000000 else None,
            action="vm_snapshot_failed",
            resource_type="vm",
            resource_id=str(request.vm_id),
            details={
                "snapshot_name": request.snapshot_name,
                "username": current_user.username,
                "vm_name": vm.name,
                "error": "Snapshot oluşturulamadı",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Snapshot oluşturulamadı",
        )
    
    # Audit log (başarı durumu)
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id if current_user.id <= 1000000 else None,
        action="vm_snapshot_created",
        resource_type="vm",
        resource_id=str(request.vm_id),
        details={
            "snapshot_name": request.snapshot_name,
            "snapshot_id": snapshot_id,
            "username": current_user.username,
            "vm_name": vm.name,
            "include_memory": request.include_memory,
        },
    )
    
    return {
        "status": "success",
        "message": "Snapshot oluşturuldu",
        "snapshot_id": snapshot_id,
        "vm_name": vm.name,  # Frontend için VM adını da döndür
    }


@router.post("/snapshot/{task_id}/cancel")
async def cancel_snapshot(
    task_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Snapshot task'ını iptal et - VMware Task'ını doğrudan cancel eder"""
    from celery_app import celery_app
    from app.services.vm_service import VMService
    from app.core.security import decrypt_secret
    
    try:
        # Redis'ten task bilgilerini al
        redis_client = get_redis_client()
        task_info = None
        vmware_task_moid = None
        vm_id = None
        
        # Cancel flag'ini önce Redis'e yaz (defensive, _wait_for_task da kontrol ediyor)
        if redis_client:
            cancel_flag_key = f"snapshot_task_cancel:{task_id}"
            redis_client.setex(cancel_flag_key, 3600, "1")  # 1 saat TTL
            logger.info(f"Cancel flag set in Redis for task: {task_id}, key: {cancel_flag_key}")
        
        # VMware task Moid'i almak için polling (task henüz başlamamış olabilir)
        max_polling_attempts = 10  # 10 deneme
        polling_interval = 0.5  # 0.5 saniye
        vmware_task_moid = None
        vm_id = None
        
        if redis_client:
            progress_key = f"snapshot_task:{task_id}"
            for attempt in range(max_polling_attempts):
                progress_data = redis_client.get(progress_key)
                if progress_data:
                    try:
                        task_info = json.loads(progress_data)
                        vmware_task_moid = task_info.get('vmware_task_moid')
                        vm_id = task_info.get('vm_id')
                        
                        if vmware_task_moid and vm_id:
                            logger.info(f"VMware task Moid bulundu (attempt {attempt + 1}/{max_polling_attempts}): {vmware_task_moid} for task: {task_id}")
                            break
                    except json.JSONDecodeError:
                        pass
                
                if attempt < max_polling_attempts - 1:
                    time.sleep(polling_interval)
        
        # VMware Task'ını doğrudan cancel et (eğer Moid varsa)
        if vmware_task_moid and vm_id:
            try:
                # VM bilgisini al
                vm_service = VMService(db)
                vm = vm_service.vm_repo.get_by_id(vm_id)
                if not vm or not vm.vcenter:
                    logger.warning(f"VM or vCenter not found for task: {task_id}")
                else:
                    # vCenter adapter ile bağlan
                    from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
                    
                    vcenter = vm.vcenter
                    vcenter_password = decrypt_secret(vcenter.encrypted_password)
                    
                    adapter = PyVmomiAdapter(
                        hostname=vcenter.hostname,
                        port=vcenter.port,
                        username=vcenter.username,
                        password=vcenter_password,
                    )
                    
                    if adapter.connect():
                        try:
                            # VMware Task'ı bul
                            content = adapter.service_instance.RetrieveContent()
                            
                            # SearchIndex ile Moid'den task bul
                            # Not: FindByMoid task için kullanılabilir ama daha güvenilir yöntem taskManager
                            # Önce recentTask'larda ara
                            task = None
                            try:
                                # taskManager.recentTask ile ara
                                task_manager = content.taskManager
                                if hasattr(task_manager, 'recentTask'):
                                    for recent_task in task_manager.recentTask:
                                        if hasattr(recent_task, '_moId') and str(recent_task._moId) == str(vmware_task_moid):
                                            task = recent_task
                                            logger.info(f"VMware task bulundu (recentTask): {vmware_task_moid}")
                                            break
                                
                                # RecentTask'ta bulunamazsa SearchIndex ile dene
                                if not task:
                                    try:
                                        task = content.searchIndex.FindByMoid(vmware_task_moid)
                                        if task:
                                            logger.info(f"VMware task bulundu (FindByMoid): {vmware_task_moid}")
                                    except Exception as find_error:
                                        logger.warning(f"FindByMoid failed: {find_error}")
                                
                                if task:
                                    # Task state'ini kontrol et
                                    task_state = task.info.state if hasattr(task, 'info') and hasattr(task.info, 'state') else None
                                    logger.info(f"VMware task state before cancel: {task_state}")
                                    
                                    # CancelTask() çağır
                                    task.CancelTask()
                                    logger.info(f"VMware task CancelTask() called successfully: {vmware_task_moid}")
                                    
                                    # VMware question'ı otomatik yanıtla (eğer varsa)
                                    # Cancel işlemi sonrası question çıkabilir
                                    time.sleep(0.5)  # Question'ın oluşması için bekle
                                    
                                    # VM objesini al (question için)
                                    vm_obj = adapter._get_vm_by_id(str(vm.vm_id))
                                    if vm_obj:
                                        max_question_retries = 5
                                        for question_retry in range(max_question_retries):
                                            try:
                                                if hasattr(vm_obj, 'runtime') and hasattr(vm_obj.runtime, 'question'):
                                                    question = vm_obj.runtime.question
                                                    if question:
                                                        logger.info(f"VMware question detected after cancel, answering automatically: {question.text if hasattr(question, 'text') else 'Cancel Task?'}")
                                                        question_id = question.id
                                                        choices = question.choice.choiceInfo if hasattr(question.choice, 'choiceInfo') else []
                                                        if choices:
                                                            # "OK", "Yes", "Cancel" içeren seçeneği bul
                                                            answer_choice = None
                                                            for choice in choices:
                                                                choice_label = choice.label.lower() if hasattr(choice, 'label') else ""
                                                                choice_key = choice.key.lower() if hasattr(choice, 'key') else ""
                                                                if any(keyword in choice_label or keyword in choice_key for keyword in ['ok', 'yes', 'cancel']):
                                                                    answer_choice = choice.key
                                                                    logger.info(f"Answering cancel question with choice: {choice_label or choice_key} (key: {choice.key})")
                                                                    break
                                                            if answer_choice is None and choices:
                                                                answer_choice = choices[0].key
                                                                logger.info(f"Using first choice as answer: {choices[0].label if hasattr(choices[0], 'label') else choices[0].key}")
                                                            if answer_choice:
                                                                vm_obj.AnswerVM(question_id, answer_choice)
                                                                logger.info(f"Successfully answered cancel question: question_id={question_id}, answer={answer_choice}")
                                                                time.sleep(1)
                                                                break
                                            except Exception as question_error:
                                                logger.debug(f"Question check error (retry {question_retry + 1}): {question_error}")
                                            time.sleep(0.5)
                                else:
                                    logger.warning(f"VMware task bulunamadı: {vmware_task_moid} (task zaten tamamlanmış olabilir)")
                            except Exception as task_error:
                                logger.error(f"VMware task cancel hatası: {task_error}", exc_info=True)
                        finally:
                            adapter.disconnect()
                    else:
                        logger.warning(f"vCenter'a bağlanılamadı for task: {task_id}")
            except Exception as vmware_cancel_error:
                logger.error(f"VMware task cancel işlemi başarısız: {vmware_cancel_error}", exc_info=True)
                # Hata olsa bile devam et (fallback olarak _wait_for_task cancel edecek)
        else:
            if not vmware_task_moid:
                logger.warning(f"VMware task Moid bulunamadı for task: {task_id} (task henüz başlamamış olabilir)")
            if not vm_id:
                logger.warning(f"VM ID bulunamadı for task: {task_id}")
        
        # Celery task'ını iptal et (defensive)
        try:
            celery_app.control.revoke(task_id, terminate=True)
        except Exception as celery_error:
            logger.warning(f"Failed to revoke Celery task: {celery_error}")
        
        # Redis'te progress'i güncelle
        snapshot_name = None
        if redis_client:
            progress_data = {
                "task_id": task_id,
                "status": "cancelled",
                "progress": 0,
                "message": "Snapshot iptal edildi",
                "updated_at": datetime.utcnow().isoformat(),
            }
            if task_info:
                progress_data.update(task_info)  # Mevcut bilgileri koru
                snapshot_name = task_info.get('snapshot_name')
            redis_client.setex(f"snapshot_task:{task_id}", 3600, json.dumps(progress_data))
        
        # Audit log (cancel endpoint'inden çağrıldı)
        if vm_id:
            try:
                vm_service = VMService(db)
                vm = vm_service.vm_repo.get_by_id(vm_id)
                vm_name = vm.name if vm else f"VM-{vm_id}"
                
                if not snapshot_name:
                    snapshot_name = "Unknown"
                
                from app.core.audit import AuditService
                audit_service = AuditService()
                audit_service.log_action(
                    db=db,
                    user_id=current_user.id if current_user.id <= 1000000 else None,
                    action="vm_snapshot_cancelled",
                    resource_type="vm",
                    resource_id=vm_id,
                    details={
                        "vm_id": vm_id,
                        "vm_name": vm_name,
                        "snapshot_name": snapshot_name,
                        "task_id": task_id,
                        "cancelled": True,
                        "cancelled_from_endpoint": True,
                    }
                )
            except Exception as audit_error:
                logger.warning(f"Audit log failed for cancelled snapshot (from endpoint): {audit_error}")
        
        logger.info(f"Snapshot task cancelled: {task_id} by user: {current_user.username} (VMware task Moid: {vmware_task_moid or 'N/A'})")
        
        return {
            "status": "success",
            "message": "Snapshot iptal edildi",
        }
    except Exception as e:
        logger.error(f"Failed to cancel snapshot task {task_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Snapshot iptal edilemedi: {str(e)}",
        )


@router.get("/{vm_id}/console-ticket")
async def get_console_ticket(
    vm_id: int,
    console_type: Optional[str] = Query("vmrc", description="Console type: 'vmrc' or 'html5'"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Console ticket bilgileri - VMRC ve WebMKS desteği (Persistent connection kullanır)"""
    if vm_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçersiz VM ID",
        )
    
    vm_service = VMService(db)
    
    # HTML5 console için vCenter'a bağlan (ISO upload'taki gibi)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    if vm and vm.vcenter:
        try:
            from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
            from app.core.security import decrypt_secret
            
            vcenter = vm.vcenter
            vcenter_password = decrypt_secret(vcenter.encrypted_password)
            
            # ISO upload'taki gibi PyVmomiAdapter ile bağlantıyı garantile
            adapter = PyVmomiAdapter(
                hostname=vcenter.hostname,
                port=vcenter.port,
                username=vcenter.username,
                password=vcenter_password,
            )
            
            if not adapter.connect():
                logger.warning(f"vCenter'a bağlanılamadı (console ticket için): {vcenter.hostname}")
            else:
                logger.info(f"vCenter'a bağlanıldı (console ticket için): {vcenter.hostname}")
                # Bağlantı başarılı, console ticket alınabilir
                adapter.disconnect()
        except Exception as e:
            logger.warning(f"vCenter bağlantı hatası (console ticket için): {e}")
            # Bağlantı hatası kritik değil, devam et (console ticket almayı dene)
    
    console_info = vm_service.get_console_ticket(vm_id)
    
    if not console_info:
        # Daha detaylı hata mesajı
        vm = vm_service.vm_repo.get_by_id(vm_id)
        if not vm:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="VM bulunamadı",
            )
        if vm.power_state.value != 'poweredOn':
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="VM powered on durumda değil. Console için VM'nin açık olması gerekir.",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Console ticket alınamadı. vCenter bağlantısını kontrol edin.",
        )
    
    # HTML5 console için vCenter REST API session oluştur
    if console_type == "html5" and console_info.get('webmks_url'):
        vm = vm_service.vm_repo.get_by_id(vm_id)
        if vm and vm.vcenter:
            try:
                from app.services.vcenter_session_manager import session_manager
                from app.core.security import decrypt_secret
                
                vcenter = vm.vcenter
                vcenter_password = decrypt_secret(vcenter.encrypted_password)
                
                # vCenter REST API ile session oluştur
                vcenter_session = await session_manager.get_session(
                    vcenter_id=vcenter.id,
                    vcenter_hostname=vcenter.hostname,
                    vcenter_username=vcenter.username,
                    vcenter_password=vcenter_password,
                    vcenter_port=vcenter.port
                )
                
                if vcenter_session and (vcenter_session.session_token or vcenter_session.cookies):
                    # Session başarılı, HTML5 console URL'i zaten oluşturuldu
                    # vCenter REST API session cookie'si ile HTML5 console URL'i çalışabilir
                    logger.info(f"vCenter REST API session oluşturuldu (HTML5 console için): vCenter ID {vcenter.id}")
                    # Cookie'ler yeni sekmede set edilemez, bu yüzden vCenter SSO login ekranı çıkabilir
                    # Ancak vCenter REST API session cookie'si ile HTML5 console URL'i çalışabilir
                else:
                    logger.warning(f"vCenter REST API session oluşturulamadı (HTML5 console için): vCenter ID {vcenter.id}")
            except Exception as e:
                logger.warning(f"vCenter REST API session oluşturma hatası (HTML5 console için): {e}")
                # Session oluşturma hatası kritik değil, devam et (HTML5 console URL'i zaten oluşturuldu)
    
    # Console erişimini kaydet (VMRC console için)
    from datetime import datetime, timezone
    try:
        vm = vm_service.vm_repo.get_by_id(vm_id)
        if vm:
            vm.last_console_user_id = current_user.id if current_user.id <= 1000000 else None
            vm.last_console_access_time = datetime.now(timezone.utc)
            db.commit()
            logger.info(f"Console access recorded for VM {vm_id}, user_id={current_user.id}, username={current_user.username}")
    except Exception as e:
        logger.warning(f"Failed to record console access for VM {vm_id}: {e}", exc_info=True)
        # Devam et, console ticket döndür
    
    # Audit log - console type'ı query parametresinden al (default: vmrc)
    # Geçerli console type'ları: vmrc, html5
    if console_type not in ["vmrc", "html5"]:
        console_type = "vmrc"  # Default to vmrc if invalid
    
    try:
        audit_service = AuditService()
        audit_result = audit_service.log_action(
            db=db,
            user_id=current_user.id if current_user.id <= 1000000 else None,
            action="vm_console_accessed",
            resource_type="vm",
            resource_id=str(vm_id),
            details={"username": current_user.username, "console_type": console_type},
        )
        if audit_result:
            logger.info(f"Audit log created for console access: VM {vm_id}, user {current_user.username}")
        else:
            logger.warning(f"Audit log returned None for VM {vm_id}, user {current_user.username}")
    except Exception as e:
        logger.error(f"Audit log failed for console access (VM {vm_id}): {e}", exc_info=True)
        # Devam et, console ticket döndür
    
    return console_info


@router.get("/{vm_id}/html5-console-page")
async def get_html5_console_page(
    request: Request,
    vm_id: int,
    db: Session = Depends(get_db),
):
    """
    HTML5 Console sayfasını WMKS client ile yeni sekmede açmak için HTML sayfası oluştur
    WMKS client doğrudan WebSocket bağlantısı kurar (vCenter üzerinden)
    """
    # Token kontrolü: access token URL'den değil, Authorization header'dan alınır.
    token = _get_bearer_token_from_request(request)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token gereklidir",
        )

    # JWT token olarak decode et
    try:
        from app.core.security import decode_access_token
        if token.startswith("Bearer "):
            token = token[7:]
        payload = decode_access_token(token)
        if payload is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Geçersiz token",
            )
        username = payload.get("sub")
        logger.info(f"Token verified successfully for HTML5 console page - VM ID: {vm_id}, user: {username}")
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Token decode failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Geçersiz token",
        )
    
    vm_service = VMService(db)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
        )
    
    vm_name = vm.name or 'Unknown VM'

    # Audit log - HTML5 console page access
    try:
        # Get user ID from token payload (already decoded above)
        from app.repositories.user_repository import UserRepository
        from app.repositories.ad_repository import ADUserRepository
        user_repo = UserRepository(db)
        user = user_repo.get_by_username(username)
        user_id = None
        if user:
            user_id = user.id if user.id <= 1000000 else None
        else:
            ad_user_repo = ADUserRepository(db)
            ad_user = ad_user_repo.get_by_username(username)
            if ad_user and ad_user.is_active:
                user_id = None  # AD users don't have user_id in audit log
        
        audit_service = AuditService()
        audit_service.log_action(
            db=db,
            user_id=user_id,
            action="vm_console_accessed",
            resource_type="vm",
            resource_id=str(vm_id),
            details={
                "username": username,
                "console_type": "html5",
                "vm_id": vm_id,
                "vm_name": vm_name
            },
        )
        logger.info(f"Audit log created for HTML5 console page access: VM {vm_id} ({vm_name}), user {username}")
    except Exception as e:
        logger.error(f"Audit log failed for HTML5 console page access (VM {vm_id}): {e}", exc_info=True)
        # Devam et, HTML sayfası döndür

    try:
        ws_ticket = create_html5_console_ticket(username=username, vm_id=vm_id)
    except Html5ConsoleTicketError as e:
        logger.warning(f"HTML5 console ticket creation failed for VM {vm_id}, user {username}: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="HTML5 console ticket oluşturulamadı",
        ) from e

    # Browser asla ESXi host'a bağlanmasın: WMKS bağlantısını backend WebSocket proxy üzerinden yapacağız
    # Proxy endpoint: /api/v1/vms/{vm_id}/html5-console-ws?ticket=...
    public_scheme = (request.headers.get("x-forwarded-proto") or request.headers.get("X-Forwarded-Proto") or request.url.scheme)
    public_host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("X-Forwarded-Host")
        or request.headers.get("host")
        or request.url.hostname
    )
    # Bazı proxy'ler virgülle birden fazla host gönderebilir
    if public_host and "," in public_host:
        public_host = public_host.split(",")[0].strip()

    ws_scheme = "wss" if public_scheme == "https" else "ws"
    proxy_ws_url = f"{ws_scheme}://{public_host}/api/v1/vms/{vm_id}/html5-console-ws?ticket={ws_ticket}"
    
    # Frontend base URL'ini al (request'ten veya config'ten)
    # WMKS SDK absolute URL için gerekli (blob URL'den açılan sayfada relative path çalışmaz)
    frontend_base_url = None
    if request:
        # Public hostname + scheme al (Nginx arkasında internal http görünebilir)
        if public_host:
            frontend_base_url = f"{public_scheme}://{public_host}"
    
    # Fallback: config'ten veya environment variable'dan al
    if not frontend_base_url:
        from app.core.config import settings
        import os
        frontend_base_url = os.getenv('FRONTEND_BASE_URL') or getattr(settings, 'FRONTEND_BASE_URL', None)
        if not frontend_base_url:
            # Last resort: hardcoded fallback (should be set via config in production)
            logger.warning("FRONTEND_BASE_URL not set in config or environment, using hardcoded fallback. Set FRONTEND_BASE_URL in config for production.")
            frontend_base_url = "https://datacop.datatem.local"
    
    # WMKS SDK absolute URL
    wmks_sdk_url = f"{frontend_base_url}/wmks/wmks.min.js"
    vm_name_html = html.escape(vm_name)
    proxy_ws_url_js = json.dumps(proxy_ws_url)
    vm_name_js = json.dumps(vm_name)
    
    # HTML sayfası oluştur (WMKS client ile)
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>HTML5 Console - {vm_name_html}</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        body {{
            font-family: Arial, sans-serif;
            background: #1a1a1a;
            color: #fff;
            overflow: hidden;
            height: 100vh;
            display: flex;
            flex-direction: column;
        }}
        #header {{
            background: #2d2d2d;
            padding: 10px 20px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid #444;
            flex-shrink: 0;
            gap: 12px;
        }}
        #header h1 {{
            font-size: 18px;
            font-weight: 500;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        #header-left {{
            min-width: 0;
            display: flex;
            align-items: center;
            gap: 12px;
        }}
        #toolbar {{
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
            justify-content: flex-end;
        }}
        .toolbar-btn {{
            background: #3b3b3b;
            border: 1px solid #555;
            color: #fff;
            border-radius: 4px;
            padding: 6px 10px;
            cursor: pointer;
            font-size: 12px;
            line-height: 1.2;
            transition: background 0.15s ease-in-out, border-color 0.15s ease-in-out;
        }}
        .toolbar-btn:hover {{
            background: #4b4b4b;
            border-color: #6a6a6a;
        }}
        .toolbar-btn.active {{
            background: #1565c0;
            border-color: #1976d2;
        }}
        #status {{
            display: flex;
            align-items: center;
            gap: 10px;
        }}
        #status-indicator {{
            width: 10px;
            height: 10px;
            border-radius: 50%;
            background: #f44336;
            animation: pulse 2s infinite;
        }}
        #status-indicator.connected {{
            background: #4caf50;
            animation: none;
        }}
        @keyframes pulse {{
            0%, 100% {{ opacity: 1; }}
            50% {{ opacity: 0.5; }}
        }}
        #container {{
            flex: 1;
            position: relative;
            overflow: hidden;
            background: #000;
        }}
        #wmksContainer {{
            width: 100%;
            height: 100%;
            position: absolute;
            top: 0;
            left: 0;
        }}
        #loading {{
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            text-align: center;
            z-index: 1000;
        }}
        .spinner {{
            border: 3px solid #333;
            border-top: 3px solid #4caf50;
            border-radius: 50%;
            width: 40px;
            height: 40px;
            animation: spin 1s linear infinite;
            margin: 0 auto 10px;
        }}
        @keyframes spin {{
            0% {{ transform: rotate(0deg); }}
            100% {{ transform: rotate(360deg); }}
        }}
        #error {{
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: #f44336;
            color: white;
            padding: 20px;
            border-radius: 4px;
            max-width: 500px;
            text-align: center;
            z-index: 1000;
            display: none;
        }}
    </style>
    <!-- jQuery ve jQuery UI (WMKS SDK bağımlılıkları) -->
    <script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
    <script src="https://code.jquery.com/ui/1.13.2/jquery-ui.min.js"></script>
    <!-- WMKS SDK (absolute URL - blob URL'den açılan sayfada relative path çalışmaz) -->
    <script src="{wmks_sdk_url}"></script>
</head>
<body>
    <div id="header">
        <div id="header-left">
            <h1>HTML5 Console - {vm_name_html}</h1>
            <div id="status">
                <div id="status-indicator"></div>
                <span id="status-text">Bağlanıyor...</span>
            </div>
        </div>
        <div id="toolbar">
            <button id="keyboardLayoutBtn" class="toolbar-btn" type="button">Enforce US Keyboard Layout</button>
            <button id="fullscreenBtn" class="toolbar-btn" type="button">View FullScreen</button>
            <button id="sendCadBtn" class="toolbar-btn" type="button">Send Ctrl+Alt+Delete</button>
        </div>
    </div>
    <div id="container">
        <div id="loading">
            <div class="spinner"></div>
            <p>Console'a bağlanılıyor...</p>
        </div>
        <div id="error"></div>
        <div id="wmksContainer"></div>
    </div>
    <script>
        (function() {{
            const wsUrl = {proxy_ws_url_js};
            const vmName = {vm_name_js};
            let wmksInstance = null;
            let enforceUsKeyboard = false;
            
            console.log('HTML5 Console Page Initialized');
            console.log('WebSocket proxy ticket created');
            bindToolbarHandlers();
            
            // WMKS client başlat
            function initializeWMKS() {{
                // Dependencies kontrolü
                if (typeof window.$ === 'undefined' || typeof window.jQuery === 'undefined') {{
                    showError('jQuery yüklenemedi. Lütfen sayfayı yenileyin.');
                    return;
                }}
                
                if (typeof window.$.widget === 'undefined') {{
                    showError('jQuery UI yüklenemedi. Lütfen sayfayı yenileyin.');
                    return;
                }}
                
                if (!window.WMKS || !window.WMKS.createWMKS) {{
                    showError('WMKS SDK yüklenemedi. Lütfen sayfayı yenileyin.');
                    return;
                }}
                
                try {{
                    const container = document.getElementById('wmksContainer');
                    if (!container) {{
                        showError('Container element bulunamadı.');
                        return;
                    }}
                    
                    // WMKS instance oluştur
                    wmksInstance = window.WMKS.createWMKS('wmksContainer', {{}});
                    
                    // Event handlers
                    const connectionStateChangeEvent = window.WMKS?.CONST?.Events?.CONNECTION_STATE_CHANGE || 'connectionStateChange';
                    const errorEvent = window.WMKS?.CONST?.Events?.ERROR || 'error';
                    const connectedState = window.WMKS?.CONST?.ConnectionState?.CONNECTED || 'connected';
                    
                    wmksInstance.register(connectionStateChangeEvent, (event, data) => {{
                        const state = data?.state || data;
                        console.log('[WMKS] Connection state:', state);
                        
                        if (state === connectedState || state === 'connected') {{
                            console.log('[WMKS] Connected successfully!');
                            updateStatus(true, 'Bağlandı');
                            document.getElementById('loading').style.display = 'none';
                        }} else if (state === 'disconnected') {{
                            updateStatus(false, 'Bağlantı kesildi');
                        }}
                    }});
                    
                    wmksInstance.register(errorEvent, (event, data) => {{
                        console.error('[WMKS] Error:', data);
                        const errorMsg = data?.message || data?.error || JSON.stringify(data);
                        showError('WMKS Hatası: ' + errorMsg);
                    }});
                    
                    // WebSocket bağlantısı kur (backend proxy)
                    console.log('[WMKS] Connecting through backend proxy');
                    wmksInstance.connect(wsUrl);
                    
                    // Timeout (15 saniye)
                    setTimeout(() => {{
                        const loading = document.getElementById('loading');
                        if (loading && loading.style.display !== 'none') {{
                            showError('WebSocket bağlantısı zaman aşımına uğradı. Lütfen tekrar deneyin.');
                        }}
                    }}, 15000);
                    
                }} catch (err) {{
                    console.error('[WMKS] Initialization error:', err);
                    showError('WMKS başlatma hatası: ' + err.message);
                }}
            }}
            
            function updateStatus(connected, text) {{
                const indicator = document.getElementById('status-indicator');
                const statusText = document.getElementById('status-text');
                if (indicator) {{
                    indicator.className = connected ? 'connected' : '';
                }}
                if (statusText) {{
                    statusText.textContent = text;
                }}
            }}
            
            function showError(message) {{
                const errorDiv = document.getElementById('error');
                const loading = document.getElementById('loading');
                if (errorDiv) {{
                    errorDiv.textContent = message;
                    errorDiv.style.display = 'block';
                }}
                if (loading) {{
                    loading.style.display = 'none';
                }}
                updateStatus(false, 'Hata');
            }}

            function bindToolbarHandlers() {{
                const keyboardLayoutBtn = document.getElementById('keyboardLayoutBtn');
                const fullscreenBtn = document.getElementById('fullscreenBtn');
                const sendCadBtn = document.getElementById('sendCadBtn');

                keyboardLayoutBtn?.addEventListener('click', toggleUsKeyboardLayout);
                fullscreenBtn?.addEventListener('click', toggleFullscreen);
                sendCadBtn?.addEventListener('click', sendCtrlAltDelete);
            }}

            function ensureConnectedWMKS() {{
                if (!wmksInstance) {{
                    showError('WMKS henüz hazır değil. Lütfen bağlantının tamamlanmasını bekleyin.');
                    return false;
                }}
                return true;
            }}

            function toggleUsKeyboardLayout() {{
                if (!ensureConnectedWMKS()) return;

                enforceUsKeyboard = !enforceUsKeyboard;
                const keyboardLayoutBtn = document.getElementById('keyboardLayoutBtn');
                keyboardLayoutBtn?.classList.toggle('active', enforceUsKeyboard);

                let applied = false;
                try {{
                    if (typeof wmksInstance.setOption === 'function') {{
                        wmksInstance.setOption('keyboardLayout', enforceUsKeyboard ? 'en-US' : 'default');
                        applied = true;
                    }} else if (typeof wmksInstance.setKeyboardLayout === 'function') {{
                        wmksInstance.setKeyboardLayout(enforceUsKeyboard ? 'en-US' : 'default');
                        applied = true;
                    }}
                }} catch (err) {{
                    console.warn('[WMKS] Keyboard layout change failed:', err);
                }}

                if (applied) {{
                    updateStatus(true, enforceUsKeyboard ? 'US keyboard aktif' : 'US keyboard pasif');
                }} else {{
                    updateStatus(true, enforceUsKeyboard ? 'US keyboard (best effort)' : 'Keyboard varsayılan');
                }}
            }}

            async function toggleFullscreen() {{
                const fullscreenBtn = document.getElementById('fullscreenBtn');
                try {{
                    if (!document.fullscreenElement) {{
                        await document.documentElement.requestFullscreen();
                        fullscreenBtn.textContent = 'Exit FullScreen';
                        fullscreenBtn.classList.add('active');
                    }} else {{
                        await document.exitFullscreen();
                        fullscreenBtn.textContent = 'View FullScreen';
                        fullscreenBtn.classList.remove('active');
                    }}
                }} catch (err) {{
                    console.warn('[WMKS] Fullscreen failed:', err);
                    showError('Fullscreen açılamadı. Tarayıcı izinlerini kontrol edin.');
                }}
            }}

            function sendCtrlAltDelete() {{
                if (!ensureConnectedWMKS()) return;
                let sent = false;
                try {{
                    if (typeof wmksInstance.sendCAD === 'function') {{
                        wmksInstance.sendCAD();
                        sent = true;
                    }} else if (typeof wmksInstance.sendCtrlAltDelete === 'function') {{
                        wmksInstance.sendCtrlAltDelete();
                        sent = true;
                    }} else if (typeof wmksInstance.sendKeyCodes === 'function') {{
                        wmksInstance.sendKeyCodes([17, 18, 46]);
                        sent = true;
                    }}
                }} catch (err) {{
                    console.error('[WMKS] Send CAD failed:', err);
                }}

                if (!sent) {{
                    showError('Ctrl+Alt+Delete gönderimi bu WMKS sürümünde desteklenmiyor.');
                    return;
                }}
                updateStatus(true, 'Ctrl+Alt+Delete gönderildi');
            }}
            
            // Sayfa yüklendiğinde WMKS'i başlat
            if (document.readyState === 'loading') {{
                document.addEventListener('DOMContentLoaded', initializeWMKS);
            }} else {{
                initializeWMKS();
            }}
        }})();
    </script>
</body>
</html>"""
    
    return Response(
        content=html_content,
        media_type="text/html",
        headers={
            "X-Frame-Options": "SAMEORIGIN",
        }
    )


@router.get("/{vm_id}/html5-console")
async def get_html5_console(
    request: Request,
    vm_id: int,
    db: Session = Depends(get_db),
):
    """
    HTML5 Console için authenticated HTML sayfası döndür
    Authorization header ile authentication yapılır, session cookie'leri gerekmez
    """
    token = _get_bearer_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token gereklidir",
        )
    
    # Token'dan "Bearer " prefix'ini temizle (eğer varsa)
    if token.startswith("Bearer "):
        token = token[7:]
    
    try:
        from app.core.security import decode_access_token
        payload = decode_access_token(token)
        if payload is None:
            logger.warning(f"Token decode failed - invalid token for VM ID: {vm_id}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Geçersiz token",
            )
        logger.info(f"Token verified successfully for VM ID: {vm_id}, user: {payload.get('sub', 'unknown')}")
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token doğrulanamadı",
        )
    
    vm_service = VMService(db)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
        )
    
    console_info = vm_service.get_console_ticket(vm_id)
    if not console_info or not console_info.get('webmks_url'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="HTML5 Console URL bulunamadı",
        )
    
    webmks_url = console_info['webmks_url']
    
    # vCenter bilgilerini al
    vcenter = vm.vcenter
    if not vcenter:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM'nin vCenter bilgisi bulunamadı",
        )
    
    # vCenter credentials'larını al
    from app.core.security import decrypt_secret
    vcenter_password = decrypt_secret(vcenter.encrypted_password)
    
    # ISO upload'taki gibi PyVmomiAdapter ile vCenter'a bağlan
    try:
        from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
        
        adapter = PyVmomiAdapter(
            hostname=vcenter.hostname,
            port=vcenter.port,
            username=vcenter.username,
            password=vcenter_password,
        )
        
        # Önce bağlantıyı garantile (ISO upload'taki gibi)
        if not adapter.connect():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="vCenter'a bağlanılamadı. vCenter hostname, port, kullanıcı adı ve şifrenin doğru olduğundan emin olun.",
            )
        
        logger.info(f"vCenter'a bağlanıldı (HTML5 console için): {vcenter.hostname}")
        
        # Bağlantı başarılı, console ticket alınabilir
        # Bağlantıyı kapat (HTML sayfası için pyVmomi bağlantısı yeterli)
        adapter.disconnect()
        
        # vCenter URL'ini parse et
        from urllib.parse import urlparse
        parsed_url = urlparse(webmks_url)
        vcenter_hostname = parsed_url.netloc.split(':')[0]
        
        # HTML5 Console için kullanıcıya bilgi ver
        # Not: HTML5 console WebSocket gerektirir ve proxy ile çalışmayabilir
        # Backend container'ından vCenter'a network erişimi olmayabilir
        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>HTML5 Console - {vm.name}</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            padding: 40px;
            background: #f5f5f5;
            margin: 0;
        }}
        .info-box {{
            max-width: 700px;
            margin: 0 auto;
            background: white;
            padding: 30px;
            border-radius: 8px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        h2 {{ color: #1976d2; margin-top: 0; }}
        p {{ line-height: 1.6; color: #333; }}
        .warning {{
            background: #fff3cd;
            border-left: 4px solid #ffc107;
            padding: 15px;
            border-radius: 4px;
            margin: 20px 0;
        }}
        .success {{
            background: #d4edda;
            border-left: 4px solid #28a745;
            padding: 15px;
            border-radius: 4px;
            margin: 20px 0;
        }}
        code {{
            background: #f5f5f5;
            padding: 2px 6px;
            border-radius: 3px;
            font-family: monospace;
        }}
        .alternative {{
            background: #e3f2fd;
            padding: 20px;
            border-radius: 4px;
            margin: 20px 0;
        }}
        .alternative h3 {{
            margin-top: 0;
            color: #1976d2;
        }}
        ul {{
            margin: 10px 0;
            padding-left: 20px;
        }}
        li {{
            margin: 8px 0;
        }}
    </style>
</head>
<body>
    <div class="info-box">
        <h2>HTML5 Console Erişimi</h2>
        
        <div class="warning">
            <p><strong>Not:</strong> HTML5 console WebSocket bağlantıları gerektirir ve backend proxy ile çalışmayabilir. Ayrıca backend container'ından vCenter'a network erişimi gerekir.</p>
        </div>
        
        <div class="alternative">
            <h3>Önerilen Alternatifler:</h3>
            <ul>
                <li><strong>VMRC Console:</strong> VM listesinden VMRC console seçeneğini kullanın. VMRC client kuruluysa doğrudan VM'ye bağlanır.</li>
                <li><strong>Text Console:</strong> VM'de SSH erişimi varsa text console kullanabilirsiniz. Uygulama içinde terminal olarak açılır.</li>
            </ul>
        </div>
        
        <div class="success">
            <p><strong>VMRC Console Nasıl Kullanılır:</strong></p>
            <ol>
                <li>VM listesinde ilgili VM'yi seçin</li>
                <li>"Console" butonuna tıklayın</li>
                <li>"VMRC" seçeneğini seçin</li>
                <li>VMRC client otomatik olarak açılır ve VM'ye bağlanır</li>
            </ol>
        </div>
        
        <p><small>VM: <code>{vm.name}</code> | vCenter: <code>{vcenter.environment_name}</code></small></p>
    </div>
</body>
</html>"""
        
        from fastapi.responses import HTMLResponse
        logger.info(f"HTML5 Console info page generated for VM ID: {vm_id} (WebSocket/proxy limitations)")
        return HTMLResponse(content=html_content)
        
    except httpx.ConnectError:
        logger.warning(f"Backend'den vCenter'a bağlanılamıyor - vCenter ID: {vcenter.id}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Backend'den vCenter'a erişim yok.",
        )
    except Exception as e:
        logger.error(f"HTML5 Console session hatası: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"HTML5 Console session oluşturulamadı: {str(e)}",
        )


@router.get("/{vm_id}/html5-console-auth")
async def get_html5_console_auth(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    HTML5 Console URL'ini authenticated session ile döndür
    Frontend'den çağrılır, session cookie'leri otomatik gönderilir
    """
    vm_service = VMService(db)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
        )
    
    console_info = vm_service.get_console_ticket(vm_id)
    if not console_info or not console_info.get('webmks_url'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="HTML5 Console URL bulunamadı",
        )
    
    webmks_url = console_info['webmks_url']
    
    # vCenter bilgilerini al
    vcenter = vm.vcenter
    if not vcenter:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM'nin vCenter bilgisi bulunamadı",
        )
    
    # vCenter credentials'larını al
    from app.core.security import decrypt_secret
    vcenter_password = decrypt_secret(vcenter.encrypted_password)
    
    # ISO upload'taki gibi PyVmomiAdapter ile vCenter'a bağlan
    try:
        from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
        
        adapter = PyVmomiAdapter(
            hostname=vcenter.hostname,
            port=vcenter.port,
            username=vcenter.username,
            password=vcenter_password,
        )
        
        # Önce bağlantıyı garantile (ISO upload'taki gibi)
        if not adapter.connect():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="vCenter'a bağlanılamadı. vCenter hostname, port, kullanıcı adı ve şifrenin doğru olduğundan emin olun.",
            )
        
        logger.info(f"vCenter'a bağlanıldı (HTML5 console için): {vcenter.hostname}")
        
        # Bağlantı başarılı, console ticket alınabilir
        # Bağlantıyı kapat (console ticket almak için pyVmomi bağlantısı yeterli)
        adapter.disconnect()
        
        # Console erişimini kaydet (HTML5 console için)
        from datetime import datetime, timezone
        try:
            if vm:
                vm.last_console_user_id = current_user.id if current_user.id <= 1000000 else None
                vm.last_console_access_time = datetime.now(timezone.utc)
                db.commit()
                logger.info(f"Console access recorded for VM {vm_id}, user_id={current_user.id}, username={current_user.username}")
        except Exception as e:
            logger.warning(f"Failed to record console access for VM {vm_id}: {e}", exc_info=True)
            # Devam et, console URL döndür
        
        # Audit log
        try:
            audit_service = AuditService()
            audit_result = audit_service.log_action(
                db=db,
                user_id=current_user.id if current_user.id <= 1000000 else None,
                action="vm_console_accessed",
                resource_type="vm",
                resource_id=str(vm_id),
                details={"username": current_user.username, "console_type": "html5"},
            )
            if audit_result:
                logger.info(f"Audit log created for console access: VM {vm_id}, user {current_user.username}")
            else:
                logger.warning(f"Audit log returned None for VM {vm_id}, user {current_user.username}")
        except Exception as e:
            logger.error(f"Audit log failed for console access (VM {vm_id}): {e}", exc_info=True)
            # Devam et, console URL döndür
        
        logger.info(f"HTML5 Console URL döndürüldü for VM ID: {vm_id}")
        return {"url": webmks_url}
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"HTML5 Console vCenter bağlantı hatası: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"vCenter'a bağlanılamadı: {str(e)}",
        )


@router.get("/{vm_id}/html5-console-proxy")
async def proxy_html5_console(
    request: Request,
    vm_id: int,
    db: Session = Depends(get_db),
):
    """
    HTML5 Console proxy endpoint - X-Frame-Options header'ını kaldırarak iframe içinde göstermek için
    Session Manager kullanarak cached vCenter session ile HTML5 Console'u proxy eder
    """
    # Token kontrolü: access token URL'den değil, Authorization header'dan alınır.
    token = _get_bearer_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token gereklidir",
        )
    
    # Token'dan "Bearer " prefix'ini temizle (eğer varsa)
    if token.startswith("Bearer "):
        token = token[7:]
    
    try:
        from app.core.security import decode_access_token
        payload = decode_access_token(token)
        if payload is None:
            logger.warning(f"Invalid token for HTML5 console proxy - VM ID: {vm_id}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Geçersiz token",
            )
        username = payload.get('sub')
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Token verification failed for HTML5 console proxy: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token doğrulanamadı",
        )
    
    # Token'dan user bilgisini al
    user_id = None
    if username:
        from app.repositories.user_repository import UserRepository
        user_repo = UserRepository(db)
        user = user_repo.get_by_username(username)
        if user:
            user_id = user.id if user.id <= 1000000 else None
    
    vm_service = VMService(db)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
        )
    
    console_info = vm_service.get_console_ticket(vm_id)
    if not console_info or not console_info.get('webmks_url'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="HTML5 Console URL bulunamadı",
        )
    
    webmks_url = console_info['webmks_url']
    
    # vCenter bilgilerini al
    vcenter = vm.vcenter
    if not vcenter:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM'nin vCenter bilgisi bulunamadı",
        )
    
    # vCenter credentials'larını al
    from app.core.security import decrypt_secret
    vcenter_password = decrypt_secret(vcenter.encrypted_password)
    
    # vCenter URL'ini parse et
    from urllib.parse import urlparse
    parsed_url = urlparse(webmks_url)
    vcenter_base_url = f"{parsed_url.scheme}://{parsed_url.netloc}"
    
    # WebMKS bilgilerini al (console_info'dan)
    webmks_host = console_info.get('webmks_host') or vcenter.hostname
    webmks_port = console_info.get('webmks_port') or 443
    
    # ISO upload'taki gibi PyVmomiAdapter ile vCenter'a bağlan
    cookies = {}
    try:
        from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
        
        adapter = PyVmomiAdapter(
            hostname=vcenter.hostname,
            port=vcenter.port,
            username=vcenter.username,
            password=vcenter_password,
        )
        
        # Önce bağlantıyı garantile (ISO upload'taki gibi)
        if not adapter.connect():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="vCenter'a bağlanılamadı. vCenter hostname, port, kullanıcı adı ve şifrenin doğru olduğundan emin olun.",
            )
        
        logger.info(f"vCenter'a bağlanıldı (HTML5 console proxy için): {vcenter.hostname}")
        
        # Bağlantı başarılı, HTTP session için Basic Auth kullan
        # (ISO upload'taki gibi)
        # Bağlantıyı kapat (proxy için HTTP session yeterli)
        adapter.disconnect()
        
        # Console erişimini kaydet (HTML5 console proxy için)
        from datetime import datetime, timezone
        try:
            if vm and user_id is not None:
                vm.last_console_user_id = user_id
                vm.last_console_access_time = datetime.now(timezone.utc)
                db.commit()
                logger.info(f"Console access recorded for VM {vm_id}, user_id={user_id}, username={username}")
        except Exception as e:
            logger.warning(f"Failed to record console access for VM {vm_id}: {e}", exc_info=True)
            # Devam et, console proxy döndür
        
        # Audit log (HTML5 console proxy için)
        if user_id is not None:
            try:
                audit_service = AuditService()
                audit_result = audit_service.log_action(
                    db=db,
                    user_id=user_id,
                    action="vm_console_accessed",
                    resource_type="vm",
                    resource_id=str(vm_id),
                    details={"username": username, "console_type": "html5_proxy"},
                )
                if audit_result:
                    logger.info(f"Audit log created for console access: VM {vm_id}, user {username}")
                else:
                    logger.warning(f"Audit log returned None for VM {vm_id}, user {username}")
            except Exception as e:
                logger.error(f"Audit log failed for HTML5 console proxy (VM {vm_id}): {e}", exc_info=True)
                # Devam et, console proxy döndür
        
        # Basic Auth kullan (ISO upload'taki gibi)
        # Cookie'ler gerekli değil, Basic Auth yeterli
        cookies = {}
        
    except HTTPException:
        raise
    except requests.exceptions.RequestException as e:
        logger.warning(f"Backend'den vCenter'a bağlanılamıyor - vCenter ID: {vcenter.id}, error: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Backend'den vCenter'a erişim yok: {str(e)}",
        )
    except Exception as e:
        logger.error(f"vCenter bağlantı hatası (HTML5 console proxy için): {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"vCenter'a bağlanılamadı: {str(e)}",
        )
    
    # HTML5 Console URL'ine proxy request (Basic Auth ile, ISO upload'taki gibi)
    # httpx yerine requests kullan (daha stabil, ISO upload'taki gibi)
    import requests
    import urllib3
    from urllib.parse import urlparse, urlunparse
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    
    try:
        # Basic Auth kullan (ISO upload'taki gibi)
        auth = (vcenter.username, vcenter_password)
        
        # Redirect'leri manuel takip et (hostname'i IP'ye çevirmek için)
        session = requests.Session()
        session.verify = False
        session.auth = auth
        session.headers.update({
            "User-Agent": "Mozilla/5.0",
            "Referer": f"{vcenter_base_url}/ui/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        
        current_url = webmks_url
        max_redirects = 10
        redirect_count = 0
        
        while redirect_count < max_redirects:
            try:
                response = session.get(current_url, timeout=30.0, allow_redirects=False)
                
                # Redirect yoksa, response'u döndür
                if response.status_code not in [301, 302, 303, 307, 308]:
                    break
                
                # Redirect varsa, Location header'ını al
                location = response.headers.get('Location')
                if not location:
                    break
                
                # Absolute URL değilse, base URL ile birleştir
                if not location.startswith('http'):
                    from urllib.parse import urljoin
                    location = urljoin(current_url, location)
                
                # Redirect URL'indeki hostname'i vCenter IP'sine çevir
                parsed_location = urlparse(location)
                if parsed_location.hostname and parsed_location.hostname != vcenter.hostname:
                    # Hostname'i vCenter IP'sine çevir (vCenter hostname'i zaten IP olabilir)
                    # Eğer hostname IP değilse, vCenter'ın hostname'ini kullan
                    new_netloc = f"{vcenter.hostname}:{parsed_location.port}" if parsed_location.port else vcenter.hostname
                    location = urlunparse((
                        parsed_location.scheme,
                        new_netloc,
                        parsed_location.path,
                        parsed_location.params,
                        parsed_location.query,
                        parsed_location.fragment
                    ))
                    logger.info(f"Redirect URL hostname'i değiştirildi: {parsed_location.hostname} -> {vcenter.hostname}")
                
                current_url = location
                redirect_count += 1
                
            except requests.exceptions.RequestException as e:
                logger.error(f"Redirect takip edilirken hata: {e}")
                raise
        
        # Final response
        response = session.get(current_url, timeout=30.0, allow_redirects=False)
        
        # Response status code kontrolü
        if response.status_code >= 400:
            logger.error(f"vCenter'dan hata response alındı: HTTP {response.status_code}, URL: {current_url}")
            logger.error(f"Response headers: {dict(response.headers)}")
            logger.error(f"Response text (ilk 500 karakter): {response.text[:500]}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"vCenter'dan hata response alındı: HTTP {response.status_code}",
            )
        
        # Response headers - X-Frame-Options'ı kaldır
        response_headers = dict(response.headers)
        response_headers.pop('X-Frame-Options', None)
        response_headers.pop('Content-Security-Policy', None)
        
        # Content-Type'ı koru
        content_type = response_headers.get('Content-Type', 'text/html')
        
        # HTML içeriğini rewrite et
        content = response.content
        if "text/html" in content_type and content:
                try:
                    import re
                    html_content = content.decode('utf-8')
                    
                    # Base href'i proxy URL'ine ayarla
                    html_content = re.sub(
                        r'<base\s+href="[^"]*"',
                        f'<base href="/api/v1/vms/{vm_id}/html5-console-proxy/">',
                        html_content,
                        flags=re.IGNORECASE
                    )
                    if '<base' not in html_content.lower():
                        html_content = re.sub(
                            r'(<head[^>]*>)',
                            f'\\1<base href="/api/v1/vms/{vm_id}/html5-console-proxy/">',
                            html_content,
                            flags=re.IGNORECASE,
                            count=1
                        )
                    
                    # WebSocket URL'lerini WebMKS host ve port'a rewrite et
                    # wss://vmware-plugin:8094/ -> wss://{webmks_host}:{webmks_port}/
                    html_content = re.sub(
                        r'wss://vmware-plugin:(\d+)',
                        f'wss://{webmks_host}:{webmks_port}',
                        html_content,
                        flags=re.IGNORECASE
                    )
                    # ws://vmware-plugin:8094/ -> ws://{webmks_host}:{webmks_port}/
                    html_content = re.sub(
                        r'ws://vmware-plugin:(\d+)',
                        f'ws://{webmks_host}:{webmks_port}',
                        html_content,
                        flags=re.IGNORECASE
                    )
                    # https://vmware-plugin:8094/ -> https://{webmks_host}:{webmks_port}/
                    html_content = re.sub(
                        r'https://vmware-plugin:(\d+)',
                        f'https://{webmks_host}:{webmks_port}',
                        html_content,
                        flags=re.IGNORECASE
                    )
                    # http://vmware-plugin:8094/ -> http://{webmks_host}:{webmks_port}/
                    html_content = re.sub(
                        r'http://vmware-plugin:(\d+)',
                        f'http://{webmks_host}:{webmks_port}',
                        html_content,
                        flags=re.IGNORECASE
                    )
                    # vmware-plugin:8094 (protocol olmadan) -> {webmks_host}:{webmks_port}
                    html_content = re.sub(
                        r'vmware-plugin:(\d+)',
                        f'{webmks_host}:{webmks_port}',
                        html_content,
                        flags=re.IGNORECASE
                    )
                    # 'vmware-plugin' (tek başına) -> {webmks_host}
                    html_content = re.sub(
                        r'\bvmware-plugin\b',
                        webmks_host,
                        html_content,
                        flags=re.IGNORECASE
                    )
                    
                    # WebSocket URL override script'i ekle (JavaScript tarafında dinamik oluşturulan URL'ler için)
                    # Script'i <head> tag'inin hemen başına ekle (diğer script'lerden önce çalışsın)
                    # JavaScript regex'inde \d yerine [0-9] kullan (escape sorununu önlemek için)
                    websocket_override_script = f"""
<script>
// WebSocket URL override - en erken çalışmalı
(function() {{
    console.log('WebSocket override script yüklendi, WebMKS Host: {webmks_host}, Port: {webmks_port}');
    
    // WebSocket constructor'ını override et
    const OriginalWebSocket = window.WebSocket;
    window.WebSocket = function(url, protocols) {{
        const originalUrl = url;
        // vmware-plugin:8094 URL'lerini WebMKS host ve port'a çevir
        if (url && typeof url === 'string') {{
            url = url.replace(/wss?:\\/\\/vmware-plugin:[0-9]+/gi, 'wss://{webmks_host}:{webmks_port}');
            url = url.replace(/ws:\\/\\/vmware-plugin:[0-9]+/gi, 'ws://{webmks_host}:{webmks_port}');
            url = url.replace(/vmware-plugin:[0-9]+/gi, '{webmks_host}:{webmks_port}');
            url = url.replace(/vmware-plugin/gi, '{webmks_host}');
            
            if (originalUrl !== url) {{
                console.log('WebSocket URL override:', originalUrl, '->', url);
            }}
        }}
        return new OriginalWebSocket(url, protocols);
    }};
    // WebSocket prototype'ını koru
    window.WebSocket.prototype = OriginalWebSocket.prototype;
    window.WebSocket.CONNECTING = OriginalWebSocket.CONNECTING;
    window.WebSocket.OPEN = OriginalWebSocket.OPEN;
    window.WebSocket.CLOSING = OriginalWebSocket.CLOSING;
    window.WebSocket.CLOSED = OriginalWebSocket.CLOSED;
    
    // EventTarget prototype'ını da koru
    if (OriginalWebSocket.prototype.addEventListener) {{
        window.WebSocket.prototype.addEventListener = OriginalWebSocket.prototype.addEventListener;
    }}
    if (OriginalWebSocket.prototype.removeEventListener) {{
        window.WebSocket.prototype.removeEventListener = OriginalWebSocket.prototype.removeEventListener;
    }}
    if (OriginalWebSocket.prototype.dispatchEvent) {{
        window.WebSocket.prototype.dispatchEvent = OriginalWebSocket.prototype.dispatchEvent;
    }}
}})();
</script>
"""
                    
                    # Script'i mümkün olan en erken yere ekle
                    # Önce <head> tag'ini dene
                    if re.search(r'<head[^>]*>', html_content, re.IGNORECASE):
                        html_content = re.sub(
                            r'(<head[^>]*>)',
                            f'\\1{websocket_override_script}',
                            html_content,
                            flags=re.IGNORECASE,
                            count=1
                        )
                        logger.info(f"WebSocket override script <head> tag'ine eklendi")
                    elif re.search(r'<html[^>]*>', html_content, re.IGNORECASE):
                        # <head> yoksa <html> tag'inden sonra ekle
                        html_content = re.sub(
                            r'(<html[^>]*>)',
                            f'\\1{websocket_override_script}',
                            html_content,
                            flags=re.IGNORECASE,
                            count=1
                        )
                        logger.info(f"WebSocket override script <html> tag'inden sonra eklendi")
                    else:
                        # Hiçbiri yoksa, içeriğin başına ekle
                        html_content = websocket_override_script + html_content
                        logger.info(f"WebSocket override script içeriğin başına eklendi")
                    
                    # Script'in eklenip eklenmediğini kontrol et
                    script_added = websocket_override_script in html_content
                    logger.info(f"HTML5 Console HTML content rewritten for proxy (WebSocket URLs updated + JavaScript override added, script_added={script_added})")
                    if not script_added:
                        logger.warning(f"WebSocket override script HTML içeriğine eklenemedi! HTML içeriği uzunluğu: {len(html_content)}")
                        # Script'i zorla ekle (içeriğin başına)
                        html_content = websocket_override_script + html_content
                        logger.info(f"WebSocket override script zorla içeriğin başına eklendi")
                    
                    content = html_content.encode('utf-8')
                except Exception as e:
                    logger.warning(f"Failed to rewrite HTML5 Console HTML: {e}")
        
        # Response döndür
        from fastapi.responses import Response
        return Response(
            content=content,
            status_code=response.status_code,
            headers=response_headers,
            media_type=content_type,
        )
    except Exception as e:
        logger.error(f"HTML5 Console proxy hatası: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"HTML5 Console proxy hatası: {str(e)}",
        )


@router.websocket("/{vm_id}/ssh-console")
async def ssh_console_websocket(
    websocket: WebSocket,
    vm_id: int,
    db: Session = Depends(get_db),
):
    """SSH console WebSocket endpoint - Text tabanlı console için"""
    # Değişkenleri dışarıda tanımla
    username = None
    is_customer = False
    
    try:
        # Token'ı query parameter'dan al
        token = websocket.query_params.get('token')
        if not token:
            # accept() çağrılmadan önce return (close() çağrılmasına gerek yok)
            return
        
        # Token'ı doğrula
        from app.core.security import decode_access_token
        try:
            payload = decode_access_token(token)
        except Exception as e:
            logger.error(f"Token decode error: {e}", exc_info=True)
            return
        
        if not payload:
            # accept() çağrılmadan önce return
            return
        
        username = payload.get("sub")
        if not username:
            # accept() çağrılmadan önce return
            return
        
        # Kullanıcıyı bul ve role'ünü belirle
        from app.repositories.user_repository import UserRepository
        from app.repositories.ad_repository import ADUserRepository
        from app.models.user import UserRole
        try:
            user_repo = UserRepository(db)
            user = user_repo.get_by_username(username)
        except Exception as e:
            logger.error(f"Error getting user: {e}", exc_info=True)
            return
        
        is_customer = False
        
        if not user:
            try:
                ad_user_repo = ADUserRepository(db)
                ad_user = ad_user_repo.get_by_username(username)
            except Exception as e:
                logger.error(f"Error getting AD user: {e}", exc_info=True)
                return
            
            if not ad_user or not ad_user.is_active:
                # accept() çağrılmadan önce return
                return
            # AD kullanıcısı için role kontrolü
            if ad_user.user_role.value == "customer":
                is_customer = True
        else:
            # Normal kullanıcı için role kontrolü
            if user.role == UserRole.CUSTOMER:
                is_customer = True
        
        # Tüm kontroller tamamlandı, WebSocket'i kabul et
        await websocket.accept()
    except Exception as e:
        logger.error(f"Error in WebSocket initialization: {e}", exc_info=True)
        # accept() çağrılmadan önce exception oluşursa, return ile çık
        return
    
    # Username kontrolü (eğer hala None ise, return)
    if not username:
        logger.warning("Username is None after initialization, closing WebSocket")
        try:
            await websocket.close(code=1008, reason="Kullanıcı bilgisi alınamadı")
        except:
            pass
        return
    
    vm_service = VMService(db)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    
    if not vm:
        await websocket.close(code=1008, reason="VM bulunamadı")
        return
    
    ip_addr = vm.get_ip_address
    if not ip_addr:
        await websocket.close(code=1008, reason="VM IP adresi bulunamadı")
        return
    
    # SSH bağlantısı kur
    ssh_client = None
    ssh_channel = None
    input_queue = queue.Queue()
    output_queue = queue.Queue()
    password_event = None  # Password için event (customer için)
    
    try:
        # SSH client oluştur
        ssh_client = paramiko.SSHClient()
        ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        
        # SSH bağlantısı (async olmayan, thread'de çalışacak)
        def connect_ssh(password_for_auth=None, skip_key_auth=False):
            nonlocal ssh_client  # Dış scope'taki ssh_client'ı kullan
            channel = None  # Channel değişkenini başta None olarak tanımla
            try:
                # Customer için password authentication, admin için key-based authentication
                if is_customer:
                    # Customer için: Username ile bağlan (password interactive prompt ile alınacak)
                    logger.info(f"SSH bağlantısı deneniyor (customer): {ip_addr} (username: {username}) - Password authentication")
                    
                    # Customer için interactive password authentication
                    # Paramiko'da invoke_shell() authentication tamamlanmadan çalışmaz
                    # Bu yüzden önce authentication yapmalıyız
                    # Password'ü terminal üzerinden alacağız
                    # Çözüm: Transport kullan, auth_none() ile username gönder,
                    # eğer password gerekirse, output'a password prompt ekle,
                    # kullanıcı password girer, input queue'dan al, auth_password() ile authentication yap,
                    # sonra invoke_shell() çağır
                    try:
                        # Transport oluştur ve aç
                        transport = paramiko.Transport((ip_addr, 22))
                        transport.start_client()
                        
                        # Username ile authentication dene (password olmadan)
                        try:
                            transport.auth_none(username)
                            # Eğer auth_none başarılı olursa, password gerekmez
                            logger.info(f"SSH authentication başarılı (no password required): {ip_addr}")
                            # Transport'ı SSH client'a ata
                            ssh_client._transport = transport
                            # Shell aç
                            channel = ssh_client.invoke_shell(term='vt100')
                            channel.settimeout(0.1)
                        except paramiko.ssh_exception.AuthenticationException:
                            # Password authentication gerekli
                            # Password parametresi verilmişse kullan
                            if password_for_auth:
                                try:
                                    logger.debug(f"SSH authentication deneniyor: username='{username}', password_len={len(password_for_auth) if password_for_auth else 0}, password_repr={repr(password_for_auth[:3])}...")
                                    transport.auth_password(username, password_for_auth)
                                    logger.info(f"SSH authentication başarılı (password ile): {ip_addr}")
                                    # Transport'ı SSH client'a ata
                                    ssh_client._transport = transport
                                    # Shell aç
                                    channel = ssh_client.invoke_shell(term='vt100')
                                    channel.settimeout(0.1)
                                except paramiko.ssh_exception.AuthenticationException as e:
                                    # Password yanlış, exception'ı yeniden fırlat (output_queue'ya mesaj ekleme)
                                    # Password prompt'u receive_messages() içinde gösterilecek
                                    logger.warning(f"SSH authentication başarısız (yanlış password): {e}")
                                    # Transport'ı kapat
                                    try:
                                        transport.close()
                                    except:
                                        pass
                                    raise
                            else:
                                # Password verilmemiş, exception fırlat ve password iste
                                # Transport'ı SSH client'a ata (açık kalacak, password geldiğinde kullanılacak)
                                ssh_client._transport = transport
                                logger.info(f"SSH authentication password gerektiriyor (interactive prompt bekleniyor): {ip_addr}")
                                # Exception fırlat, password WebSocket üzerinden alınacak
                                raise paramiko.ssh_exception.AuthenticationException("Password required")
                            
                    except paramiko.ssh_exception.AuthenticationException:
                        # AuthenticationException'ı yeniden fırlat (yukarıda yakalanacak veya receive_messages() içinde yakalanacak)
                        raise
                    except Exception as e:
                        # Eğer transport ile bağlantı başarısız olursa (örneğin port 22'ye erişilemiyorsa)
                        error_detail = str(e)
                        logger.error(f"Customer SSH connection error: {error_detail}")
                        # Hata detayını output queue'ya ekle
                        output_queue.put(f"\r\n[ERROR] SSH bağlantı hatası: {error_detail}\r\n")
                        # Transport hatası olabilir, tekrar dene
                        raise
                    
                else:
                    # Admin için: Önce key-based authentication dene, başarısız olursa password authentication'a geç
                    import os
                    
                    # Password geldiğinde key-based authentication'ı atla
                    if skip_key_auth:
                        logger.info(f"SSH bağlantısı deneniyor (admin): {ip_addr} (username: root) - Password authentication (key-based atlandı)")
                        key_auth_success = False
                        key_file = None  # Key arama yapılmayacak
                    else:
                        # Önce key-based authentication dene
                        logger.info(f"SSH bağlantısı deneniyor (admin): {ip_addr} (username: root) - Key-based authentication")
                        key_paths = [
                            '/root/.ssh/id_rsa',
                            '/root/.ssh/id_ed25519',
                            '/root/.ssh/id_ecdsa',
                            '/root/.ssh/id_dsa',
                            os.path.expanduser('~/.ssh/id_rsa'),
                            os.path.expanduser('~/.ssh/id_ed25519'),
                            os.path.expanduser('~/.ssh/id_ecdsa'),
                            os.path.expanduser('~/.ssh/id_dsa'),
                        ]
                        
                        # SSH key'lerin varlığını logla
                        logger.info(f"SSH key dosyaları kontrol ediliyor: {key_paths}")
                        
                        # SSH dizinini ve içeriğini logla
                        ssh_dir = '/root/.ssh'
                        if os.path.exists(ssh_dir):
                            logger.info(f"SSH dizini mevcut: {ssh_dir}")
                            try:
                                files = os.listdir(ssh_dir)
                                logger.info(f"SSH dizinindeki dosyalar: {files}")
                            except Exception as e:
                                logger.warning(f"SSH dizini listelenemedi: {e}")
                        else:
                            logger.warning(f"SSH dizini bulunamadı: {ssh_dir}")
                            # SSH dizini yoksa oluşturmayı dene (mount edilmemiş olabilir)
                            try:
                                os.makedirs(ssh_dir, mode=0o700, exist_ok=True)
                                logger.info(f"SSH dizini oluşturuldu: {ssh_dir}")
                            except Exception as e:
                                logger.warning(f"SSH dizini oluşturulamadı: {e}")
                        
                        # İlk bulunan key'i kullan
                        key_file = None
                        for key_path in key_paths:
                            if os.path.exists(key_path):
                                # Key dosyasının okunabilir olduğunu kontrol et
                                if os.access(key_path, os.R_OK):
                                    key_file = key_path
                                    logger.info(f"SSH key bulundu ve kullanılacak: {key_file}")
                                    break
                                else:
                                    logger.warning(f"SSH key bulundu ama okunamıyor (izin hatası): {key_path}")
                        
                        # Eğer key bulunamadıysa, backend container'ındaki SSH key'leri kontrol et
                        if not key_file:
                            logger.warning("SSH key file bulunamadı, backend container'ındaki key'ler kontrol ediliyor...")
                            # Backend container'ındaki SSH key'leri kontrol et
                            backend_ssh_paths = [
                                '/root/.ssh/id_rsa',
                                '/root/.ssh/id_ed25519',
                            ]
                            for ssh_path in backend_ssh_paths:
                                if os.path.exists(ssh_path):
                                    if os.access(ssh_path, os.R_OK):
                                        key_file = ssh_path
                                        logger.info(f"Backend container'dan SSH key bulundu: {key_file}")
                                        break
                        
                        key_auth_success = False
                        if key_file:
                            # Key file ile bağlan
                            try:
                                ssh_client.connect(
                                    hostname=ip_addr,
                                    username='root',
                                    timeout=10,
                                    key_filename=key_file,
                                    look_for_keys=False,
                                    allow_agent=False,
                                    disabled_algorithms={'pubkeys': []},  # Tüm public key algoritmalarını dene
                                )
                                logger.info(f"SSH bağlantısı başarılı (key file ile): {ip_addr}")
                                key_auth_success = True
                                # Key-based authentication başarılı, channel'ı oluştur
                                channel = ssh_client.invoke_shell(term='vt100')
                                channel.settimeout(0.1)
                            except paramiko.ssh_exception.AuthenticationException:
                                # Key file ile authentication başarısız, password authentication'a geç
                                logger.info("SSH key file ile authentication başarısız, password authentication'a geçiliyor...")
                                key_auth_success = False
                            except (ValueError, paramiko.ssh_exception.SSHException) as e:
                                # Key format hatası veya SSH exception (örn: geçersiz key format), password authentication'a geç
                                logger.warning(f"SSH key file ile bağlantı hatası (key format hatası olabilir): {e}, password authentication'a geçiliyor...")
                                key_auth_success = False
                            except (ConnectionError, TimeoutError, OSError) as e:
                                # Bağlantı hatası (port 22 erişilemiyor, timeout vb.), exception fırlat
                                logger.error(f"SSH bağlantı hatası: {e}")
                                raise
                            except Exception as e:
                                # Diğer beklenmeyen hatalar için password authentication'a geç (key format hatası vb.)
                                logger.warning(f"SSH key file ile beklenmeyen hata: {e}, password authentication'a geçiliyor...")
                                key_auth_success = False
                        elif not skip_key_auth:
                            # Key file yoksa, look_for_keys ile dene (allow_agent=False çünkü container'da SSH agent yok)
                            logger.warning("SSH key file bulunamadı, look_for_keys kullanılıyor (allow_agent=False)")
                            # Önce tüm olası key path'lerini manuel olarak dene
                            found_key = False
                            for key_path in key_paths:
                                if os.path.exists(key_path) and os.access(key_path, os.R_OK):
                                    try:
                                        # Key file'i manuel olarak yükle (farklı key tiplerini destekle)
                                        # Önce RSA key'i dene
                                        try:
                                            key = paramiko.RSAKey.from_private_key_file(key_path)
                                        except Exception:
                                            # RSA değilse ED25519 dene
                                            try:
                                                key = paramiko.Ed25519Key.from_private_key_file(key_path)
                                            except Exception:
                                                # ED25519 değilse ECDSA dene
                                                try:
                                                    key = paramiko.ECDSAKey.from_private_key_file(key_path)
                                                except Exception:
                                                    # ECDSA değilse DSA dene
                                                    key = paramiko.DSSKey.from_private_key_file(key_path)
                                        
                                        ssh_client.connect(
                                            hostname=ip_addr,
                                            username='root',
                                            timeout=10,
                                            pkey=key,
                                            look_for_keys=False,
                                            allow_agent=False,
                                            disabled_algorithms={'pubkeys': []},
                                        )
                                        logger.info(f"SSH bağlantısı başarılı (manuel key load ile): {ip_addr} (key: {key_path})")
                                        found_key = True
                                        key_auth_success = True
                                        # Key-based authentication başarılı, channel'ı oluştur
                                        channel = ssh_client.invoke_shell(term='vt100')
                                        channel.settimeout(0.1)
                                        break
                                    except paramiko.ssh_exception.AuthenticationException:
                                        # Key ile authentication başarısız, sonraki key'i dene
                                        logger.debug(f"Key file {key_path} ile authentication başarısız, sonraki key deneniyor...")
                                        continue
                                    except (ValueError, paramiko.ssh_exception.SSHException) as e:
                                        # Key format hatası (örn: DSA key q uzunluğu hatası), sonraki key'i dene
                                        logger.debug(f"Key file {key_path} format hatası: {e}, sonraki key deneniyor...")
                                        continue
                                    except Exception as e:
                                        # Diğer hatalar için sonraki key'i dene
                                        logger.debug(f"Key file {key_path} ile hata: {e}, sonraki key deneniyor...")
                                        continue
                            
                            if not found_key:
                                # Manuel key load hiç başarılı olmadı
                                key_auth_success = False
                                # Son çare: look_for_keys ile dene (ama allow_agent=False)
                                logger.warning("Manuel key load başarısız, look_for_keys ile deneniyor (allow_agent=False)")
                                try:
                                    ssh_client.connect(
                                        hostname=ip_addr,
                                        username='root',
                                        timeout=10,
                                        look_for_keys=True,
                                        allow_agent=False,  # Container'da SSH agent yok
                                        disabled_algorithms={'pubkeys': []},
                                    )
                                    logger.info(f"SSH bağlantısı başarılı (look_for_keys ile): {ip_addr}")
                                    key_auth_success = True
                                    # Key-based authentication başarılı, channel'ı oluştur
                                    channel = ssh_client.invoke_shell(term='vt100')
                                    channel.settimeout(0.1)
                                except paramiko.ssh_exception.AuthenticationException:
                                    # Key-based authentication başarısız, password authentication'a geç
                                    logger.info("Admin SSH key-based authentication tamamen başarısız, password authentication'a geçiliyor...")
                                    key_auth_success = False
                                except (ValueError, paramiko.ssh_exception.SSHException) as e:
                                    # Key format hatası veya SSH exception, password authentication'a geç
                                    logger.warning(f"Admin SSH key-based authentication hatası (key format hatası olabilir): {e}, password authentication'a geçiliyor...")
                                    key_auth_success = False
                                except (ConnectionError, TimeoutError, OSError) as e:
                                    # Bağlantı hatası, exception fırlat
                                    logger.error(f"SSH bağlantı hatası: {e}")
                                    raise
                                except Exception as e:
                                    # Diğer beklenmeyen hatalar için password authentication'a geç
                                    logger.warning(f"Admin SSH key-based authentication beklenmeyen hata: {e}, password authentication'a geçiliyor...")
                                    key_auth_success = False
                    
                    # Eğer key-based authentication başarısız olduysa, password authentication'a geç
                    if not key_auth_success:
                        # Key-based authentication başarısız oldu, eski ssh_client'ı kapat ve yeni bir tane oluştur
                        try:
                            ssh_client.close()
                        except:
                            pass
                        
                        # Yeni bir ssh_client oluştur (eski client'ın state'i bozulmuş olabilir)
                        ssh_client = paramiko.SSHClient()
                        ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                        
                        # Yeni transport oluştur (customer ile aynı mantık)
                        logger.info("Admin için password authentication deneniyor...")
                        transport = paramiko.Transport((ip_addr, 22))
                        transport.start_client()
                        
                        # Username ile authentication dene (password olmadan)
                        try:
                            transport.auth_none('root')
                            # Eğer auth_none başarılı olursa, password gerekmez
                            logger.info(f"SSH authentication başarılı (no password required): {ip_addr}")
                            # Transport'ı SSH client'a ata
                            ssh_client._transport = transport
                            # Shell aç
                            channel = ssh_client.invoke_shell(term='vt100')
                            channel.settimeout(0.1)
                        except paramiko.ssh_exception.AuthenticationException:
                            # Password authentication gerekli
                            # Password parametresi verilmişse kullan
                            if password_for_auth:
                                try:
                                    logger.debug(f"SSH authentication deneniyor: username='root', password_len={len(password_for_auth) if password_for_auth else 0}")
                                    transport.auth_password('root', password_for_auth)
                                    logger.info(f"SSH authentication başarılı (password ile): {ip_addr}")
                                    # Transport'ı SSH client'a ata
                                    ssh_client._transport = transport
                                    # Shell aç
                                    channel = ssh_client.invoke_shell(term='vt100')
                                    channel.settimeout(0.1)
                                except paramiko.ssh_exception.AuthenticationException as e:
                                    # Password yanlış, exception'ı yeniden fırlat
                                    logger.warning(f"SSH authentication başarısız (yanlış password): {e}")
                                    # Transport'ı kapat
                                    try:
                                        transport.close()
                                    except:
                                        pass
                                    raise
                            else:
                                # Password verilmemiş, return None yap ve password iste
                                # Transport'ı SSH client'a ata (açık kalacak, password geldiğinde kullanılacak)
                                ssh_client._transport = transport
                                logger.info(f"SSH authentication password gerektiriyor (interactive prompt bekleniyor): {ip_addr}")
                                # channel=None olarak dön, password authentication denemesi yapılacak
                                return None
                        except Exception as e:
                            # Eğer transport ile bağlantı başarısız olursa
                            error_detail = str(e)
                            logger.error(f"Admin SSH connection error: {error_detail}")
                            # Hata detayını output queue'ya ekle
                            output_queue.put(f"\r\n[ERROR] SSH bağlantı hatası: {error_detail}\r\n")
                            # Transport hatası olabilir, tekrar dene
                            raise
                    else:
                        # Key-based authentication başarılı, channel'ı oluştur
                        # VT100 terminal type kullan - daha basit, daha az escape sequence
                        channel = ssh_client.invoke_shell(term='vt100')
                        channel.settimeout(0.1)
                
                # Channel tanımlı değilse, hata (ama password gerektiğinde bu beklenen bir durum)
                if channel is None:
                    # Password gerektiğinde channel=None dön (bu beklenen bir durum)
                    # Hata mesajı gösterme, sadece None dön
                    return None
                
                # İlk prompt'u almak için kısa bir bekleme ve bir karakter gönder
                time.sleep(0.3)
                # Shell'in prompt'unu tetiklemek için boş bir karakter gönder
                channel.send('\n')
                time.sleep(0.2)
                
                # Output okuma thread'i
                def read_output():
                    try:
                        while True:
                            if channel.recv_ready():
                                data = channel.recv(4096)
                                if data:
                                    output_queue.put(data.decode('utf-8', errors='ignore'))
                            elif channel.exit_status_ready():
                                break
                            time.sleep(0.1)
                    except Exception as e:
                        logger.error(f"SSH output read error: {e}")
                        output_queue.put(f"\r\n[ERROR] SSH output okuma hatası: {str(e)}\r\n")
                
                # Input gönderme thread'i
                def send_input():
                    try:
                        while True:
                            try:
                                data = input_queue.get(timeout=0.1)
                                if data:
                                    logger.debug(f"SSH channel'a input gönderiliyor: {repr(data)}")
                                    channel.send(data.encode('utf-8'))
                                    logger.debug(f"SSH channel'a input gönderildi: {len(data)} byte")
                            except queue.Empty:
                                continue
                            except Exception as e:
                                logger.error(f"SSH input send error: {e}")
                                break
                    except Exception as e:
                        logger.error(f"SSH input send thread error: {e}")
                
                read_thread = threading.Thread(target=read_output, daemon=True)
                send_thread = threading.Thread(target=send_input, daemon=True)
                read_thread.start()
                send_thread.start()
                
                return channel
            except paramiko.ssh_exception.AuthenticationException as e:
                # Password gerektiğinde veya password yanlış olduğunda, exception'ı yeniden fırlat
                # Customer için password authentication yapılacak veya receive_messages() içinde yakalanacak
                error_detail = str(e)
                if "Password required" in error_detail:
                    # Password gerektiğinde, sadece exception'ı fırlat (output_queue'ya mesaj ekleme)
                    # Password prompt'u WebSocket task'leri başladıktan sonra gösterilecek
                    raise
                elif is_customer:
                    # Customer için password authentication denemesi yapıldı, exception'ı yeniden fırlat
                    # Password yanlış olabilir veya başka bir authentication hatası olabilir
                    # receive_messages() içinde yakalanacak
                    logger.warning(f"SSH authentication error (customer, will retry with password): {error_detail}")
                    raise
                else:
                    # Admin için authentication hataları için hata mesajı göster
                    logger.error(f"SSH authentication error: {error_detail}")
                    error_msg = f"SSH kimlik doğrulama hatası: {error_detail}."
                    output_queue.put(f"\r\n[ERROR] {error_msg}\r\n")
                    return None
            except Exception as e:
                error_detail = str(e)
                logger.error(f"SSH connection error: {error_detail}")
                logger.error(f"SSH connection error type: {type(e).__name__}")
                import traceback
                logger.error(f"SSH connection traceback: {traceback.format_exc()}")
                # Daha detaylı hata mesajı
                if "Authentication failed" in error_detail or "Permission denied" in error_detail:
                    error_msg = f"SSH kimlik doğrulama hatası: {error_detail}. SSH key'lerin backend container'ında (/root/.ssh/) mevcut olduğundan emin olun."
                elif "No route to host" in error_detail or "Connection refused" in error_detail:
                    error_msg = f"SSH bağlantı hatası: {error_detail}. VM IP adresinin erişilebilir olduğundan ve SSH servisinin çalıştığından emin olun."
                elif "timed out" in error_detail.lower():
                    error_msg = f"SSH bağlantı zaman aşımı: {error_detail}. VM IP adresinin doğru olduğundan ve erişilebilir olduğundan emin olun."
                else:
                    error_msg = f"SSH bağlantı hatası: {error_detail}"
                output_queue.put(f"\r\n[ERROR] {error_msg}\r\n")
                return None
        
        # Customer için password authentication: Önce password olmadan deneme yap
        ssh_channel = None
        password_needed = False
        
        # Önce normal bağlantıyı dene (admin için veya password gerektirmeyen customer için)
        if not is_customer:
            # Admin için: Önce key-based authentication dene, başarısız olursa password authentication'a geç
            try:
                ssh_channel = await asyncio.to_thread(connect_ssh, None)
                
                if not ssh_channel:
                    # Key-based authentication başarısız, password authentication'a geç
                    logger.info("Admin SSH key-based authentication başarısız, password authentication'a geçiliyor...")
                    password_needed = True
                else:
                    # Key-based authentication başarılı
                    logger.info("Admin SSH key-based authentication başarılı")
            except paramiko.ssh_exception.AuthenticationException:
                # Key-based authentication başarısız veya password gerekli, password authentication'a geç
                logger.info("Admin SSH key-based authentication başarısız veya password gerekli, password authentication'a geçiliyor...")
                password_needed = True
            except Exception as e:
                # Diğer exception'lar (bağlantı hatası vb.) için hata mesajı göster
                error_detail = str(e)
                logger.error(f"Admin SSH connection error: {error_detail}")
                error_msg = f"SSH bağlantı hatası: {error_detail}. VM IP adresinin doğru olduğundan ve SSH servisinin çalıştığından emin olun."
                await websocket.send_text(json.dumps({"type": "error", "error": error_msg}))
                await asyncio.sleep(0.5)
                await websocket.close(code=1008, reason=error_msg)
                return
        else:
            # Customer için password authentication denemesi
            try:
                ssh_channel = await asyncio.to_thread(connect_ssh, None)
                # Password gerekmediyse, ssh_channel başarıyla oluşturuldu
                logger.info("Customer SSH connection successful without password")
            except paramiko.ssh_exception.AuthenticationException:
                # Password gerekiyor, WebSocket task'lerini başlat ve password'ü bekle
                password_needed = True
                logger.info("Password gerekiyor, WebSocket task'leri başlatılıyor...")
                # ssh_channel None kalacak, password geldiğinde oluşturulacak
                # Password prompt'u WebSocket task'leri başladıktan sonra gösterilecek
                # WebSocket'i kapatma, password bekliyoruz
            except Exception as e:
                # Diğer exception'lar için hata mesajı göster
                error_detail = str(e)
                logger.error(f"Customer SSH connection error: {error_detail}")
                error_msg = f"SSH bağlantı hatası: {error_detail}. VM IP adresinin doğru olduğundan ve SSH servisinin çalıştığından emin olun."
                await websocket.send_text(json.dumps({"type": "error", "error": error_msg}))
                await asyncio.sleep(0.5)
                await websocket.close(code=1008, reason=error_msg)
                return
        
        # WebSocket mesajlarını dinle ve SSH'a gönder
        # Password gerekiyorsa, password'ü WebSocket'ten al ve connect_ssh()'ı tekrar çağır
        password_received = False
        password_value = None
        password_buffer = []  # Password için buffer (karakter karakter alınabilir)
        
        # Password gerekiyorsa, password prompt'unu göster
        if password_needed:
            # Admin için root, customer için username kullan
            prompt_username = 'root' if not is_customer else username
            output_queue.put(f"{prompt_username}@{ip_addr}'s password: ")
        
        async def receive_messages():
            nonlocal ssh_channel, password_received, password_value, password_needed, password_buffer
            
            try:
                while True:
                    # WebSocket bağlantısı kapalı mı kontrol et
                    if websocket.client_state.name in ["DISCONNECTED", "CLOSED"]:
                        logger.debug("WebSocket disconnected, exiting receive_messages")
                        break
                    
                    try:
                        # WebSocket bağlantısı kapalı mı kontrol et
                        if websocket.client_state.name in ["DISCONNECTED", "CLOSED"]:
                            logger.debug("WebSocket disconnected, exiting receive_messages")
                            break
                        
                        data = await websocket.receive_text()
                        logger.debug(f"WebSocket'ten mesaj alındı: {data}")
                        try:
                            message = json.loads(data)
                            if message.get('type') == 'input':
                                input_data = message.get('data', '')
                                logger.debug(f"Input mesajı alındı: {repr(input_data)}")
                                
                                # Password gerekiyorsa ve henüz alınmadıysa, password'ü al
                                # Password input'u karakter karakter gelir, Enter tuşu ile bitirilir
                                if password_needed and not password_received:
                                    # Enter tuşu (newline veya carriage return) kontrolü
                                    if '\n' in input_data or '\r' in input_data or input_data.endswith('\n') or input_data.endswith('\r'):
                                        # Enter tuşu ile password gönderildi, buffer'daki password'ü al
                                        # Enter tuşunu input_data'dan temizle ve son karakteri ekle
                                        input_data_clean = input_data.replace('\n', '').replace('\r', '').strip()
                                        if input_data_clean:
                                            password_buffer.extend(input_data_clean)
                                        password_value = ''.join(password_buffer)
                                        # strip() kullanmayalım, çünkü password'de boşluk olabilir
                                        # Ama başındaki/sonundaki whitespace'i temizle
                                        password_value = password_value.strip() if password_value else password_value
                                        password_buffer = []  # Buffer'ı temizle
                                        if password_value:  # Boş password gönderilmediyse
                                            password_received = True
                                            logger.info(f"Password WebSocket'ten alındı (Enter ile): len={len(password_value)}, repr={repr(password_value)}, first3='{password_value[:3] if len(password_value) >= 3 else password_value}'")
                                        else:
                                            # Boş password, tekrar iste
                                            logger.warning("Password boş, tekrar isteniyor")
                                            # Admin için root, customer için username kullan
                                            prompt_username = 'root' if not is_customer else username
                                            output_queue.put(f"\r\nPassword cannot be empty.\r\n{prompt_username}@{ip_addr}'s password: ")
                                    else:
                                        # Karakter karakter password alınıyor, buffer'a ekle
                                        # Terminal üzerinden password genelde karakter karakter gelir
                                        # Backspace karakteri (\x7f veya \b) kontrolü
                                        if '\x7f' in input_data or '\b' in input_data:
                                            # Backspace tuşu, buffer'dan son karakteri sil
                                            if password_buffer:
                                                password_buffer.pop()
                                        else:
                                            # Normal karakter, buffer'a ekle (sadece karakter karakter)
                                            # input_data bir string olabilir, karakter karakter eklemek için list'e çevir
                                            password_buffer.extend(list(input_data))
                                            logger.debug(f"Password buffer'a eklendi: char='{input_data}', buffer_len={len(password_buffer)}, buffer_repr={repr(''.join(password_buffer))}")
                                        # Enter tuşu gelmediği sürece authentication yapma
                                        continue
                                    
                                    # Password ile authentication yap (sadece Enter tuşu ile geldiğinde)
                                    if password_received:
                                        try:
                                            ssh_channel = await asyncio.to_thread(connect_ssh, password_value)
                                            if ssh_channel:
                                                logger.info("SSH authentication başarılı (password ile)")
                                                # Thread'leri başlat
                                                import threading
                                                
                                                def read_output():
                                                    try:
                                                        while True:
                                                            if ssh_channel.recv_ready():
                                                                data = ssh_channel.recv(4096)
                                                                if data:
                                                                    output_queue.put(data.decode('utf-8', errors='ignore'))
                                                            elif ssh_channel.exit_status_ready():
                                                                break
                                                            time.sleep(0.1)
                                                    except Exception as e:
                                                        logger.error(f"SSH output read error: {e}")
                                                        output_queue.put(f"\r\n[ERROR] SSH output okuma hatası: {str(e)}\r\n")
                                                
                                                def send_input():
                                                    try:
                                                        while True:
                                                            try:
                                                                data = input_queue.get(timeout=0.1)
                                                                if data:
                                                                    logger.debug(f"SSH channel'a input gönderiliyor: {repr(data)}")
                                                                    ssh_channel.send(data.encode('utf-8'))
                                                            except queue.Empty:
                                                                continue
                                                            except Exception as e:
                                                                logger.error(f"SSH input send error: {e}")
                                                                break
                                                    except Exception as e:
                                                        logger.error(f"SSH input send thread error: {e}")
                                                
                                                read_thread = threading.Thread(target=read_output, daemon=True)
                                                send_thread = threading.Thread(target=send_input, daemon=True)
                                                read_thread.start()
                                                send_thread.start()
                                            else:
                                                # Authentication başarısız, tekrar password iste
                                                password_received = False
                                                password_value = None
                                                password_buffer = []
                                                # Admin için root, customer için username kullan
                                                prompt_username = 'root' if not is_customer else username
                                                output_queue.put(f"\r\nPermission denied, please try again.\r\n{prompt_username}@{ip_addr}'s password: ")
                                        except paramiko.ssh_exception.AuthenticationException:
                                            # Password yanlış, tekrar password iste
                                            password_received = False
                                            password_value = None
                                            password_buffer = []
                                            output_queue.put(f"\r\nPermission denied, please try again.\r\n{username}@{ip_addr}'s password: ")
                                        except Exception as e:
                                            logger.error(f"SSH authentication error: {e}")
                                            password_received = False
                                            password_value = None
                                            password_buffer = []
                                            # Admin için root, customer için username kullan
                                            prompt_username = 'root' if not is_customer else username
                                            output_queue.put(f"\r\n[ERROR] SSH authentication hatası: {str(e)}\r\n{prompt_username}@{ip_addr}'s password: ")
                                else:
                                    # Normal input, SSH'a gönder
                                    logger.debug(f"Input mesajı SSH'a gönderiliyor: {repr(input_data)}")
                                input_queue.put(input_data)
                            else:
                                logger.warning(f"Bilinmeyen mesaj tipi: {message.get('type')}")
                        except json.JSONDecodeError:
                            # Plain text input
                            logger.debug(f"Plain text input alındı: {repr(data)}")
                            
                            # Password gerekiyorsa ve henüz alınmadıysa, password'ü al
                            # Password input'u karakter karakter gelir, Enter tuşu ile bitirilir
                            if password_needed and not password_received:
                                # Enter tuşu (newline veya carriage return) kontrolü
                                if '\n' in data or '\r' in data or data.endswith('\n') or data.endswith('\r'):
                                    # Enter tuşu ile password gönderildi, buffer'daki password'ü al
                                    password_value = ''.join(password_buffer).strip()
                                    password_buffer = []  # Buffer'ı temizle
                                    if password_value:  # Boş password gönderilmediyse
                                        password_received = True
                                        logger.info(f"Password WebSocket'ten alındı (plain text, Enter ile, {len(password_value)} karakter), authentication deneniyor...")
                                        
                                        # Password ile authentication yap (key-based authentication'ı atla)
                                        try:
                                            ssh_channel = await asyncio.to_thread(connect_ssh, password_value, skip_key_auth=True)
                                            if ssh_channel:
                                                logger.info("SSH authentication başarılı (password ile)")
                                                # Thread'leri başlat
                                                import threading
                                                
                                                def read_output():
                                                    try:
                                                        while True:
                                                            if ssh_channel.recv_ready():
                                                                data = ssh_channel.recv(4096)
                                                                if data:
                                                                    output_queue.put(data.decode('utf-8', errors='ignore'))
                                                            elif ssh_channel.exit_status_ready():
                                                                break
                                                            time.sleep(0.1)
                                                    except Exception as e:
                                                        logger.error(f"SSH output read error: {e}")
                                                        output_queue.put(f"\r\n[ERROR] SSH output okuma hatası: {str(e)}\r\n")
                                                
                                                def send_input():
                                                    try:
                                                        while True:
                                                            try:
                                                                data = input_queue.get(timeout=0.1)
                                                                if data:
                                                                    logger.debug(f"SSH channel'a input gönderiliyor: {repr(data)}")
                                                                    ssh_channel.send(data.encode('utf-8'))
                                                            except queue.Empty:
                                                                continue
                                                            except Exception as e:
                                                                logger.error(f"SSH input send error: {e}")
                                                                break
                                                    except Exception as e:
                                                        logger.error(f"SSH input send thread error: {e}")
                                                
                                                read_thread = threading.Thread(target=read_output, daemon=True)
                                                send_thread = threading.Thread(target=send_input, daemon=True)
                                                read_thread.start()
                                                send_thread.start()
                                            else:
                                                # Authentication başarısız, tekrar password iste
                                                password_received = False
                                                password_value = None
                                                password_buffer = []
                                                # Admin için root, customer için username kullan
                                                prompt_username = 'root' if not is_customer else username
                                                output_queue.put(f"\r\nPermission denied, please try again.\r\n{prompt_username}@{ip_addr}'s password: ")
                                        except paramiko.ssh_exception.AuthenticationException:
                                            # Password yanlış, tekrar password iste
                                            password_received = False
                                            password_value = None
                                            password_buffer = []
                                            output_queue.put(f"\r\nPermission denied, please try again.\r\n{username}@{ip_addr}'s password: ")
                                        except Exception as e:
                                            logger.error(f"SSH authentication error: {e}")
                                            password_received = False
                                            password_value = None
                                            password_buffer = []
                                            # Admin için root, customer için username kullan
                                            prompt_username = 'root' if not is_customer else username
                                            output_queue.put(f"\r\n[ERROR] SSH authentication hatası: {str(e)}\r\n{prompt_username}@{ip_addr}'s password: ")
                                else:
                                    # Karakter karakter password alınıyor, buffer'a ekle
                                    # Terminal üzerinden password genelde karakter karakter gelir
                                    # Backspace karakteri (\x7f veya \b) kontrolü
                                    if '\x7f' in data or '\b' in data:
                                        # Backspace tuşu, buffer'dan son karakteri sil
                                        if password_buffer:
                                            password_buffer.pop()
                                    else:
                                        # Normal karakter, buffer'a ekle
                                        password_buffer.extend(data)
                                    # Enter tuşu gelmediği sürece authentication yapma
                                    continue
                            else:
                                # Normal input, SSH'a gönder
                                logger.debug(f"Plain text input SSH'a gönderiliyor: {repr(data)}")
                            input_queue.put(data)
                    except Exception as e:
                        # WebSocket kapandıysa normal, hata değil
                        error_str = str(e).lower()
                        if "connection closed" in error_str or "1012" in error_str or "disconnect" in error_str:
                            logger.debug(f"WebSocket connection closed: {e}")
                        break
                        logger.error(f"WebSocket receive error: {e}", exc_info=True)
                        break
            except asyncio.CancelledError:
                logger.debug("WebSocket receive task cancelled")
                raise
            except Exception as e:
                logger.error(f"WebSocket receive task error: {e}", exc_info=True)
        
        # SSH output'u WebSocket'e gönder
        async def send_output():
            try:
                while True:
                    # WebSocket bağlantısı kapalı mı kontrol et
                    if websocket.client_state.name in ["DISCONNECTED", "CLOSED"]:
                        logger.debug("WebSocket disconnected, exiting send_output")
                        break
                    
                    try:
                        output = output_queue.get(timeout=0.1)
                        if output:
                            # WebSocket bağlantısı kapalı mı kontrol et
                            if websocket.client_state.name in ["DISCONNECTED", "CLOSED"]:
                                logger.debug("WebSocket disconnected, exiting send_output")
                                break
                            
                            await websocket.send_text(json.dumps({"type": "output", "data": output}))
                    except queue.Empty:
                        await asyncio.sleep(0.1)
                        continue
                    except Exception as e:
                        # WebSocket kapandıysa normal, hata değil
                        error_str = str(e).lower()
                        if "connection closed" in error_str or "1012" in error_str or "disconnect" in error_str:
                            logger.debug(f"WebSocket connection closed in send: {e}")
                            break
                        logger.error(f"WebSocket send error: {e}", exc_info=True)
                        break
            except asyncio.CancelledError:
                logger.debug("WebSocket send task cancelled")
                raise
            except Exception as e:
                # WebSocket kapandıysa normal, hata değil
                error_str = str(e).lower()
                if "connection closed" in error_str or "1012" in error_str or "disconnect" in error_str:
                    logger.debug(f"WebSocket connection closed: {e}")
                else:
                    logger.error(f"WebSocket send error: {e}", exc_info=True)
        
        # Her iki task'i çalıştır
        receive_task = asyncio.create_task(receive_messages())
        send_task = asyncio.create_task(send_output())
        
        try:
            # Task'leri başlat ve exception'ları yakala
            await asyncio.gather(receive_task, send_task, return_exceptions=True)
        except Exception as e:
            logger.error(f"WebSocket task error: {e}", exc_info=True)
        finally:
            # Task'leri düzgün kapat (timeout ile zorla kapat)
            try:
                if not receive_task.done():
                    receive_task.cancel()
                if not send_task.done():
                    send_task.cancel()
                
                # Task'lerin cancel olmasını bekle (timeout ile - 2 saniye)
                try:
                    await asyncio.wait_for(
                        asyncio.gather(receive_task, send_task, return_exceptions=True),
                        timeout=2.0
                    )
                except asyncio.TimeoutError:
                    logger.warning("WebSocket tasks did not cancel in time, forcing shutdown")
                except Exception as e:
                    logger.debug(f"Error waiting for tasks to cancel: {e}")
            except Exception as e:
                logger.debug(f"Error in task cleanup: {e}")
            
    except Exception as e:
        # Password gerekiyorsa exception fırlatma, WebSocket task'leri çalışsın
        if not password_needed:
            logger.error(f"SSH console error: {e}", exc_info=True)
            error_msg = f"SSH console hatası: {str(e)}"
            try:
                await websocket.send_text(json.dumps({"type": "error", "error": error_msg}))
                await asyncio.sleep(0.5)  # Error mesajının gönderilmesi için bekleme
            except:
                pass
        else:
            # Password gerekiyorsa, sadece log'a yaz, WebSocket task'leri çalışsın
            logger.error(f"SSH console error (password needed): {e}", exc_info=True)
    finally:
        # SSH bağlantılarını düzgün kapat
        try:
            if ssh_channel:
                try:
                    ssh_channel.close()
                except Exception as e:
                    logger.debug(f"Error closing ssh_channel: {e}")
        except Exception as e:
            logger.warning(f"Error in ssh_channel cleanup: {e}")
        
        try:
            if ssh_client:
                try:
                    # Transport'ı da kapat
                    if hasattr(ssh_client, '_transport') and ssh_client._transport:
                        try:
                            ssh_client._transport.close()
                        except Exception:
                            pass
                    ssh_client.close()
                except Exception as e:
                    logger.debug(f"Error closing ssh_client: {e}")
        except Exception as e:
            logger.warning(f"Error in ssh_client cleanup: {e}")
        
        # WebSocket'i kapat
        try:
            if websocket.client_state.name != "DISCONNECTED":
                await websocket.close()
        except Exception as e:
            logger.debug(f"Error closing websocket: {e}")


@router.post("/mount-iso")
async def mount_iso(
    request: ISOMountRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """ISO mount"""
    vm_service = VMService(db)
    audit_service = AuditService()
    
    # VM bilgilerini al (power state için)
    vm = vm_service.vm_repo.get_by_id(request.vm_id)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
        )
    
    vm_power_state = vm.power_state.value if hasattr(vm.power_state, 'value') else str(vm.power_state)
    
    try:
        result = vm_service.mount_iso(request.vm_id, request.datastore_path)
        
        if not result:
            # Hata durumunda audit log
            try:
                audit_service.log_action(
                    db=db,
                    user_id=current_user.id if current_user.id <= 1000000 else None,
                    action="vm_iso_mount_failed",
                    resource_type="vm",
                    resource_id=str(request.vm_id),
                    details={
                        "datastore_path": request.datastore_path,
                        "username": current_user.username,
                        "vm_name": vm.name,
                        "vm_power_state": vm_power_state,
                        "error": "ISO mount işlemi başarısız oldu",
                    },
                )
            except Exception as e:
                logger.warning(f"Audit log failed for ISO mount error: {e}")
            
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ISO mount edilemedi",
            )
        
        # Başarılı durumda audit log
        try:
            audit_service.log_action(
                db=db,
                user_id=current_user.id if current_user.id <= 1000000 else None,
                action="vm_iso_mounted",
                resource_type="vm",
                resource_id=str(request.vm_id),
                details={
                    "datastore_path": request.datastore_path,
                    "username": current_user.username,
                    "vm_name": vm.name,
                    "vm_power_state": vm_power_state,
                    "iso_name": request.datastore_path.split("/")[-1] if "/" in request.datastore_path else request.datastore_path,
                },
            )
        except Exception as e:
            logger.warning(f"Audit log failed for ISO mount success: {e}")
        
        return {"status": "success", "message": "ISO mount edildi"}
    
    except HTTPException:
        # HTTPException'ı tekrar fırlat (yukarıda zaten audit log yapıldı)
        raise
    except Exception as e:
        # Beklenmeyen hata durumunda audit log
        error_message = str(e)
        try:
            audit_service.log_action(
                db=db,
                user_id=current_user.id if current_user.id <= 1000000 else None,
                action="vm_iso_mount_failed",
                resource_type="vm",
                resource_id=str(request.vm_id),
                details={
                    "datastore_path": request.datastore_path,
                    "username": current_user.username,
                    "vm_name": vm.name,
                    "vm_power_state": vm_power_state,
                    "error": error_message,
                },
            )
        except Exception as audit_error:
            logger.warning(f"Audit log failed for ISO mount error: {audit_error}")
        
        logger.error(f"ISO mount error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"ISO mount edilirken bir hata oluştu: {error_message}",
        )


@router.post("/disconnect-iso", response_model=ISODisconnectResponse)
async def disconnect_iso(
    request: ISODisconnectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """ISO disconnect"""
    vm_service = VMService(db)
    audit_service = AuditService()
    
    # VM bilgilerini al (IAM kontrolü ile)
    vm = vm_service.get_vm_by_id(request.vm_id, user=current_user)
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı veya erişim izniniz yok",
        )
    
    vm_power_state = vm.power_state.value if hasattr(vm.power_state, 'value') else str(vm.power_state)
    
    try:
        result = vm_service.disconnect_iso(request.vm_id)
        
        if not result:
            # Hata durumunda audit log
            try:
                audit_service.log_action(
                    db=db,
                    user_id=current_user.id if current_user.id <= 1000000 else None,
                    action="vm_iso_disconnect_failed",
                    resource_type="vm",
                    resource_id=str(request.vm_id),
                    details={
                        "username": current_user.username,
                        "vm_name": vm.name,
                        "vm_power_state": vm_power_state,
                        "error": "ISO disconnect işlemi başarısız oldu",
                    },
                )
            except Exception as e:
                logger.warning(f"Audit log failed for ISO disconnect error: {e}")
            
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ISO disconnect edilemedi",
            )
        
        # Başarılı durumda audit log
        try:
            audit_service.log_action(
                db=db,
                user_id=current_user.id if current_user.id <= 1000000 else None,
                action="vm_iso_disconnected",
                resource_type="vm",
                resource_id=str(request.vm_id),
                details={
                    "username": current_user.username,
                    "vm_name": vm.name,
                    "vm_power_state": vm_power_state,
                    "previous_iso_path": vm.iso_mounted_path or "unknown",
                },
            )
        except Exception as e:
            logger.warning(f"Audit log failed for ISO disconnect success: {e}")
        
        return ISODisconnectResponse(status="success", message="ISO disconnect edildi")
    
    except HTTPException:
        # HTTPException'ı tekrar fırlat (yukarıda zaten audit log yapıldı)
        raise
    except Exception as e:
        # Beklenmeyen hata durumunda audit log
        error_message = str(e)
        
        # InvalidDeviceBacking hatası olsa bile disconnect başarılı sayılabilir
        # (Backing değişikliği başarısız ama disconnect yapılmış)
        if "InvalidDeviceBacking" in error_message or "Incompatible device backing" in error_message:
            logger.info(f"InvalidDeviceBacking hatası ama disconnect yapılmış, başarılı sayılıyor: {error_message}")
            # Başarılı durumda audit log
            try:
                audit_service.log_action(
                    db=db,
                    user_id=current_user.id if current_user.id <= 1000000 else None,
                    action="vm_iso_disconnected",
                    resource_type="vm",
                    resource_id=str(request.vm_id),
                    details={
                        "username": current_user.username,
                        "vm_name": vm.name,
                        "vm_power_state": vm_power_state,
                        "note": "Disconnect başarılı, backing değişikliği başarısız (InvalidDeviceBacking)",
                    },
                )
            except Exception as audit_error:
                logger.warning(f"Audit log failed for ISO disconnect success: {audit_error}")
            
            return ISODisconnectResponse(status="success", message="ISO disconnect edildi")
        
        try:
            audit_service.log_action(
                db=db,
                user_id=current_user.id if current_user.id <= 1000000 else None,
                action="vm_iso_disconnect_failed",
                resource_type="vm",
                resource_id=str(request.vm_id),
                details={
                    "username": current_user.username,
                    "vm_name": vm.name,
                    "vm_power_state": vm_power_state,
                    "error": error_message,
                },
            )
        except Exception as audit_error:
            logger.warning(f"Audit log failed for ISO disconnect error: {audit_error}")
        
        logger.error(f"ISO disconnect error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"ISO disconnect edilirken bir hata oluştu: {error_message}",
        )


@router.get("/{vm_id}/mounted-iso", response_model=ISOMountedStatus)
async def get_mounted_iso(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    VM üzerindeki CD/DVD cihazında takılı ISO var mı bilgisini döndür.
    """
    vm_service = VMService(db)
    datastore_path = vm_service.get_mounted_iso(vm_id)
    if not datastore_path:
        return ISOMountedStatus(mounted=False, datastore_path=None, iso_name=None)
    
    # ISO adı olarak path'in son kısmını kullan
    iso_name = datastore_path.split("/")[-1] if "/" in datastore_path else datastore_path
    return ISOMountedStatus(mounted=True, datastore_path=datastore_path, iso_name=iso_name)


@router.get("/{vm_id}/available-isos", response_model=List[ISOFileResponse])
async def list_available_isos(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Belirli bir VM için vCenter ISO path altındaki mevcut ISO dosyalarını listele.
    """
    iso_upload_service = ISOUploadService(db)
    try:
        iso_files = iso_upload_service.list_available_isos_for_vm(vm_id)
        return iso_files
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"available_isos_list_failed vm_id={vm_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="ISO listesi alınırken bir hata oluştu",
        )


# İptal edilen upload'ları takip etmek için (yarım kalan dosyaları silmek için)
upload_tasks: dict = {}  # {vm_id: {"remote_path": str, "ssh_client": paramiko.SSHClient, "temp_path": str}}

@router.post("/{vm_id}/mount-iso-direct")
async def mount_iso_direct(
    vm_id: int,
    iso_file: UploadFile = File(...),
    mount_point: str = Form("/mnt/cdrom"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    ISO dosyasını direkt VM'e SCP ile upload edip mount et (En hızlı yöntem)
    - ISO dosyasını multipart/form-data ile alır
    - SCP ile VM'in /mnt dizinine upload eder
    - SSH ile mount komutunu çalıştırır
    """
    vm_service = VMService(db)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
        )
    
    if not vm.ip_address:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM IP adresi bulunamadı",
        )
    
    if vm.power_state.value != 'poweredOn':
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM powered on durumda değil. ISO mount için VM'nin açık olması gerekir.",
        )
    
    # ISO dosya uzantısı kontrolü
    if not iso_file.filename.lower().endswith(('.iso', '.img')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lütfen geçerli bir ISO/IMG dosyası yükleyin",
        )
    
    temp_iso_path = None
    ssh_client = None
    
    try:
        # ISO dosyasını geçici bir yere kaydet
        temp_dir = tempfile.mkdtemp()
        temp_iso_path = os.path.join(temp_dir, iso_file.filename)
        
        logger.info(f"ISO dosyası alınıyor: {iso_file.filename}, boyut: {iso_file.size if hasattr(iso_file, 'size') else 'bilinmiyor'}")
        
        # ISO dosyasını disk'e yaz
        with open(temp_iso_path, 'wb') as f:
            content = await iso_file.read()
            f.write(content)
        
        iso_size_mb = len(content) / (1024 * 1024)
        logger.info(f"ISO dosyası kaydedildi: {temp_iso_path}, boyut: {iso_size_mb:.2f} MB")
        
        # SSH bağlantısı kur
        ssh_client = paramiko.SSHClient()
        ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        
        # SSH key'leri bul
        import os
        key_paths = [
            '/root/.ssh/id_rsa',
            '/root/.ssh/id_ed25519',
            '/root/.ssh/id_ecdsa',
            '/root/.ssh/id_dsa',
        ]
        
        key_file = None
        for key_path in key_paths:
            if os.path.exists(key_path) and os.access(key_path, os.R_OK):
                key_file = key_path
                break
        
        # SSH bağlantısı
        if key_file:
            ssh_client.connect(
                hostname=vm.ip_address,
                username='root',
                timeout=30,
                key_filename=key_file,
                look_for_keys=False,
                allow_agent=False,
            )
        else:
            ssh_client.connect(
                hostname=vm.ip_address,
                username='root',
                timeout=30,
                look_for_keys=True,
                allow_agent=True,
            )
        
        logger.info(f"SSH bağlantısı başarılı: {vm.ip_address}")
        
        # /mnt dizini yoksa oluştur
        stdin, stdout, stderr = ssh_client.exec_command('mkdir -p /mnt && mkdir -p /mnt/cdrom')
        exit_status = stdout.channel.recv_exit_status()
        
        # SCP ile ISO dosyasını VM'e upload et
        logger.info(f"ISO dosyası SCP ile VM'e upload ediliyor: {vm.ip_address}:/mnt/{iso_file.filename}")
        
        scp_client = ssh_client.open_sftp()
        remote_iso_path = f"/mnt/{iso_file.filename}"
        scp_client.put(temp_iso_path, remote_iso_path)
        scp_client.close()
        
        logger.info(f"ISO dosyası upload edildi: {remote_iso_path}")
        
        # ISO'yu mount et
        logger.info(f"ISO mount ediliyor: {remote_iso_path} -> {mount_point}")
        
        # Mount point oluştur
        stdin, stdout, stderr = ssh_client.exec_command(f'mkdir -p {mount_point}')
        stdout.channel.recv_exit_status()
        
        # Önceki mount'u unmount et (varsa)
        stdin, stdout, stderr = ssh_client.exec_command(f'umount {mount_point} 2>/dev/null || true')
        stdout.channel.recv_exit_status()
        
        # ISO'yu mount et
        mount_cmd = f'mount -o loop {remote_iso_path} {mount_point}'
        stdin, stdout, stderr = ssh_client.exec_command(mount_cmd)
        exit_status = stdout.channel.recv_exit_status()
        stderr_output = stderr.read().decode('utf-8')
        
        if exit_status != 0:
            error_msg = stderr_output or "Mount komutu başarısız"
            logger.error(f"ISO mount hatası: {error_msg}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"ISO mount edilemedi: {error_msg}",
            )
        
        logger.info(f"ISO başarıyla mount edildi: {mount_point}")
        
        # Audit log
        audit_service = AuditService()
        audit_service.log_action(
            db=db,
            user_id=current_user.id if current_user.id <= 1000000 else None,
            action="vm_iso_mounted_direct",
            resource_type="vm",
            resource_id=str(vm_id),
            details={
                "iso_filename": iso_file.filename,
                "mount_point": mount_point,
                "remote_path": remote_iso_path,
                "iso_size_mb": round(iso_size_mb, 2),
                "username": current_user.username,
            },
        )
        
        return {
            "status": "success",
            "message": f"ISO başarıyla mount edildi: {mount_point}",
            "iso_filename": iso_file.filename,
            "mount_point": mount_point,
            "remote_path": remote_iso_path,
        }
        
    except paramiko.AuthenticationException as e:
        logger.error(f"SSH authentication hatası: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"SSH authentication başarısız: {str(e)}. Passwordless SSH erişiminin yapılandırıldığından emin olun.",
        )
    except paramiko.SSHException as e:
        logger.error(f"SSH hatası: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"SSH bağlantı hatası: {str(e)}",
        )
    except Exception as e:
        logger.error(f"ISO mount direct hatası: {e}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"ISO mount edilemedi: {str(e)}",
        )
    finally:
        # Temizlik
        if ssh_client:
            try:
                ssh_client.close()
            except:
                pass
        
        if temp_iso_path and os.path.exists(temp_iso_path):
            try:
                os.remove(temp_iso_path)
                os.rmdir(os.path.dirname(temp_iso_path))
            except:
                pass
        
        # Task'ı temizle
        if vm_id in upload_tasks:
            del upload_tasks[vm_id]


@router.delete("/{vm_id}/mount-iso-direct-cancel")
async def cancel_iso_mount(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """ISO mount işlemini iptal et ve yarım kalan dosyayı sil"""
    if vm_id not in upload_tasks:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="İptal edilecek aktif ISO mount işlemi bulunamadı",
        )
    
    task_info = upload_tasks[vm_id]
    remote_path = task_info.get("remote_path")
    ssh_client = task_info.get("ssh_client")
    
    if remote_path and ssh_client:
        try:
            # Yarım kalan dosyayı sil
            stdin, stdout, stderr = ssh_client.exec_command(f'rm -f {remote_path}')
            exit_status = stdout.channel.recv_exit_status()
            logger.info(f"Yarım kalan ISO dosyası silindi: {remote_path}")
            
            # SSH bağlantısını kapat
            ssh_client.close()
        except Exception as e:
            logger.error(f"Yarım kalan ISO dosyası silinirken hata: {e}")
    
    # Temp dosyayı sil
    temp_path = task_info.get("temp_path")
    if temp_path and os.path.exists(temp_path):
        try:
            os.remove(temp_path)
            os.rmdir(os.path.dirname(temp_path))
        except:
            pass
    
    # Task'ı temizle
    del upload_tasks[vm_id]
    
    return {"status": "success", "message": "ISO mount işlemi iptal edildi ve yarım kalan dosya silindi"}


@router.get("/{vm_id}/datastores")
async def get_datastores(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """VM'nin vCenter'ındaki datastore'ları getir"""
    vm_service = VMService(db)
    datastores = vm_service.get_datastores(vm_id)
    
    return {"datastores": datastores}


def sync_single_vcenter(vcenter_id: int, vcenter_name: str, db: Session) -> Dict[str, Any]:
    """Tek bir vCenter'dan VM'leri senkronize et (thread pool'da çalışır - sync fonksiyon)"""
    try:
        # Her vCenter için yeni bir DB session oluştur (thread-safe için)
        from app.core.database import SessionLocal
        local_db = SessionLocal()
        try:
            vm_service = VMService(local_db)
            count = vm_service.sync_vms_from_vcenter(vcenter_id)
            return {
                "vcenter_id": vcenter_id,
                "vcenter_name": vcenter_name,
                "status": "success",
                "vm_count": count,
                "error": None,
            }
        finally:
            local_db.close()
    except Exception as e:
        logger.error(f"vCenter sync failed: {vcenter_id}", exc_info=True)
        return {
            "vcenter_id": vcenter_id,
            "vcenter_name": vcenter_name,
            "status": "error",
            "vm_count": 0,
            "error": str(e),
        }


@router.post("/sync")
async def sync_vms(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """vCenter'lardan VM'leri senkronize et (Paralel sync ile - Otomatik duplicate temizlik ile - Admin only)"""
    job_id = str(uuid.uuid4())
    start_time = datetime.now()
    
    try:
        vcenter_service = VCenterService(db)
        vcenter_repo = VCenterRepository(db)
        
        # 1. DUPLICATE TEMİZLİK: Aynı hostname/IP'ye sahip duplicate kayıtları bul ve temizle
        from sqlalchemy import text
        duplicates = vcenter_repo.find_duplicate_vcenters()
        cleaned_count = 0
        if duplicates:
            logger.info(f"Duplicate vCenter kayıtları bulundu: {len(duplicates)} çift")
            for old_vc, new_vc in duplicates:
                # En son sync edilmiş olanı tut, diğerini sil
                old_sync = old_vc.last_sync or datetime.min.replace(tzinfo=old_vc.last_sync.tzinfo if old_vc.last_sync else None)
                new_sync = new_vc.last_sync or datetime.min.replace(tzinfo=new_vc.last_sync.tzinfo if new_vc.last_sync else None)
                
                if old_sync < new_sync:
                    # new_vc daha yeni, old_vc'yi sil
                    # Önce VM'leri yeni kayda taşı
                    db.execute(
                        text("UPDATE vms SET vcenter_id = :new_id WHERE vcenter_id = :old_id"),
                        {"new_id": new_vc.id, "old_id": old_vc.id}
                    )
                    vcenter_repo.delete(old_vc.id)
                    cleaned_count += 1
                    logger.info(f"Duplicate vCenter silindi: {old_vc.id} ({old_vc.hostname}) -> {new_vc.id} ({new_vc.hostname})")
                else:
                    # old_vc daha yeni, new_vc'yi sil
                    db.execute(
                        text("UPDATE vms SET vcenter_id = :old_id WHERE vcenter_id = :new_id"),
                        {"old_id": old_vc.id, "new_id": new_vc.id}
                    )
                    vcenter_repo.delete(new_vc.id)
                    cleaned_count += 1
                    logger.info(f"Duplicate vCenter silindi: {new_vc.id} ({new_vc.hostname}) -> {old_vc.id} ({old_vc.hostname})")
            
            db.commit()
            logger.info(f"Duplicate temizlik tamamlandı: {cleaned_count} kayıt silindi")
        
        # 2. Normal sync işlemi
        vcenters = vcenter_service.get_all_vcenters()
        
        if not vcenters:
            return {
                "status": "success",
                "message": "Senkronize edilecek vCenter bulunamadı",
                "vms_synced": 0,
                "job_id": job_id,
                "cleaned_duplicates": cleaned_count,
            }
        
        # Sync status'u başlat
        _set_sync_status(job_id, {
            "status": "running",
            "started_at": start_time.isoformat(),
            "vcenters": len(vcenters),
            "completed": 0,
            "total_vms": 0,
            "results": [],
        })
        
        # Paralel sync - Her vCenter için ayrı thread'de çalış
        sync_tasks = []
        for vcenter in vcenters:
            # Sync fonksiyonunu thread pool'da çalıştır
            task = asyncio.to_thread(
                sync_single_vcenter,
                vcenter.id,
                vcenter.environment_name or f"vCenter-{vcenter.id}",
                db
            )
            sync_tasks.append(task)
        
        # Tüm vCenter'ları paralel olarak sync et
        results = await asyncio.gather(*sync_tasks, return_exceptions=True)
        
        # Sonuçları işle
        total_vms = 0
        successful_vcenters = 0
        processed_results = []
        
        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Sync task exception: {result}", exc_info=True)
                processed_results.append({
                    "status": "error",
                    "error": str(result),
                })
            else:
                processed_results.append(result)
                if result["status"] == "success":
                    total_vms += result["vm_count"]
                    successful_vcenters += 1
        
        # Prometheus targets'ı güncelle (sync sonrası)
        try:
            prometheus_service = PrometheusService(db)
            prometheus_service.update_prometheus_targets()
        except Exception as e:
            logger.warning(f"Prometheus update failed: {e}")
        
        # Sync status'u güncelle
        _set_sync_status(job_id, {
            "status": "completed",
            "started_at": start_time.isoformat(),
            "vcenters": len(vcenters),
            "completed": len(vcenters),
            "total_vms": total_vms,
            "results": processed_results,
            "completed_at": datetime.now().isoformat(),
            "duration_seconds": (datetime.now() - start_time).total_seconds(),
        })
        _invalidate_vm_list_cache_namespace()
        
        # Audit log - Hem toplu hem vCenter bazında ayrı ayrı
        audit_service = AuditService()
        
        # 1. Toplu audit log (tüm sync özeti)
        audit_service.log_action(
            db=db,
            user_id=current_user.id if current_user.id <= 1000000 else None,
            action="vm_sync_triggered",
            resource_type="vm",
            details={
                "vms_synced": total_vms,
                "vcenters_synced": successful_vcenters,
                "total_vcenters": len(vcenters),
                "username": current_user.username,
                "job_id": job_id,
                "vcenters": [
                    {
                        "id": r.get("vcenter_id"),
                        "name": r.get("vcenter_name"),
                        "status": r.get("status"),
                        "vm_count": r.get("vm_count"),
                        "error": r.get("error"),
                    }
                    for r in processed_results
                ],
            },
        )
        
        # 2. Her vCenter için ayrı audit log (VCenter Management'taki gibi)
        for result in processed_results:
            if result.get("status") == "success":
                vcenter_id = result.get("vcenter_id")
                vcenter_name = result.get("vcenter_name")
                vm_count = result.get("vm_count", 0)
                
                # vCenter bilgisini bul
                vcenter = next((vc for vc in vcenters if vc.id == vcenter_id), None)
                environment_name = vcenter.environment_name if vcenter else vcenter_name
                
                audit_service.log_action(
                    db=db,
                    user_id=current_user.id if current_user.id <= 1000000 else None,
                    action="vcenter_vm_sync",
                    resource_type="vcenter",
                    resource_id=str(vcenter_id),
                    details={
                        "environment_name": environment_name,
                        "vms_synced": vm_count,
                        "username": current_user.username,
                        "sync_source": "full_sync",  # FULL SYNC'ten geldiğini belirt
                "job_id": job_id,
            },
        )
        
        return {
            "status": "success",
            "message": f"VM senkronizasyonu tamamlandı ({successful_vcenters}/{len(vcenters)} vCenter başarılı)",
            "cleaned_duplicates": cleaned_count,
            "vms_synced": total_vms,
            "job_id": job_id,
            "vcenters_synced": successful_vcenters,
            "total_vcenters": len(vcenters),
        }
    except Exception as e:
        logger.error(f"VM sync failed: {e}", exc_info=True)
        
        # Sync status'u hata ile güncelle
        existing_status = _get_sync_status(job_id)
        if existing_status:
            existing_status.update({
                "status": "failed",
                "error": str(e),
                "completed_at": datetime.now().isoformat(),
            })
            _set_sync_status(job_id, existing_status)
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"VM senkronizasyonu başarısız: {str(e)}",
        )


@router.get("/sync/status/{job_id}")
async def get_sync_status(
    job_id: str,
    current_user: User = Depends(get_current_admin),
):
    """Sync işleminin durumunu kontrol et (Admin only)"""
    status_data = _get_sync_status(job_id)
    if not status_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sync job bulunamadı",
        )

    return status_data


@router.post("/{vm_id}/upload-iso")
async def upload_iso(
    vm_id: int,
    iso_file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """ISO dosyasını vCenter'a upload et"""
    import uuid
    import tempfile
    
    vm_service = VMService(db)
    vm = vm_service.vm_repo.get_by_id(vm_id)
    
    if not vm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="VM bulunamadı",
        )
    
    if not vm.vcenter:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="VM'nin vCenter'ı bulunamadı",
        )
    
    vcenter = vm.vcenter
    
    # ISO path kontrolü
    if not vcenter.iso_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target vCenter üzerinde ISO Path bulunamadı, admin ile iletişime geçin",
        )
    
    # ISO dosya uzantısı kontrolü
    if not iso_file.filename.lower().endswith(('.iso', '.img')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lütfen geçerli bir ISO/IMG dosyası yükleyin",
        )
    
    # ISO path'in vCenter'da mevcut olup olmadığını kontrol et
    iso_upload_service = ISOUploadService(db)
    if not iso_upload_service.check_iso_path_exists(vcenter, vcenter.iso_path):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target vCenter üzerinde ISO Path bulunamadı, admin ile iletişime geçin",
        )
    
    # Geçici dosya oluştur
    upload_id = str(uuid.uuid4())
    temp_dir = tempfile.mkdtemp()
    temp_iso_path = os.path.join(temp_dir, iso_file.filename)
    
    # Get max file size from settings (default: 5GB)
    max_size_bytes = 5 * 1024 * 1024 * 1024  # Default 5GB
    size_setting = db.query(IAMSettings).filter(IAMSettings.key == "iso_upload_max_size_bytes").first()
    if size_setting and size_setting.value:
        try:
            max_size_bytes = int(size_setting.value)
        except (ValueError, TypeError):
            pass
    
    logger.info(f"ISO upload başlatılıyor: upload_id={upload_id}, vm_id={vm_id}, filename={iso_file.filename}, max_size: {max_size_bytes / (1024**3):.2f} GB")
    
    try:
        # ISO dosyasını geçici yere kaydet (chunk'lar halinde)
        logger.info(f"Dosya kaydediliyor: {temp_iso_path}, max_size: {max_size_bytes / (1024**3):.2f} GB")
        file_size = 0
        chunk_size = 1024 * 1024  # 1MB chunks
        with open(temp_iso_path, "wb") as f:
            while True:
                chunk = iso_file.file.read(chunk_size)
                if not chunk:
                    break
                file_size += len(chunk)
                
                # Check file size during upload
                if file_size > max_size_bytes:
                    f.close()
                    os.remove(temp_iso_path)
                    max_size_gb = max_size_bytes / (1024 ** 3)
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"ISO file size ({file_size / (1024**3):.2f} GB) exceeds maximum allowed size ({max_size_gb:.2f} GB)"
                    )
                
                f.write(chunk)
                logger.debug(f"Dosya kaydediliyor: {file_size} bytes")
        
        logger.info(f"Dosya kaydedildi: {temp_iso_path}, boyut: {file_size} bytes")
        
        # Background thread'de upload işlemini başlat
        logger.info(f"Upload thread başlatılıyor: upload_id={upload_id}")
        upload_thread = threading.Thread(
            target=iso_upload_service.upload_iso_to_vcenter,
            args=(vm_id, temp_iso_path, iso_file.filename, upload_id, current_user.id),
            daemon=True,
        )
        upload_thread.start()
        logger.info(f"Upload thread başlatıldı: upload_id={upload_id}")
        
        # Audit log
        audit_service = AuditService()
        audit_service.log_action(
            db=db,
            user_id=current_user.id,
            action="iso_upload_started",
            resource_type="vm",
            resource_id=str(vm_id),
            details={
                "vm_name": vm.name,
                "vcenter_id": vcenter.id,
                "vcenter_name": vcenter.environment_name,
                "iso_filename": iso_file.filename,
                "iso_path": vcenter.iso_path,
                "upload_id": upload_id,
            },
        )
        
        return {
            "status": "started",
            "upload_id": upload_id,
            "message": "Upload başlatıldı",
        }
        
    except Exception as e:
        logger.error(f"ISO upload başlatma hatası: {e}", exc_info=True)
        # Geçici dosyayı temizle
        try:
            if os.path.exists(temp_iso_path):
                os.remove(temp_iso_path)
        except:
            pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Upload başlatılamadı: {str(e)}",
        )


@router.get("/upload-iso/{upload_id}/progress")
async def get_upload_progress(
    upload_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """ISO upload progress bilgisini getir"""
    iso_upload_service = ISOUploadService(db)
    progress = iso_upload_service.get_upload_progress(upload_id)
    
    if not progress:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Upload işlemi bulunamadı",
        )
    
    return progress


@router.get("/snapshot/status/{task_id}")
async def get_snapshot_status(
    task_id: str,
    current_user: User = Depends(get_current_user),
):
    """
    Asenkron snapshot işleminin durumunu getir.
    
    Redis'ten task progress'i okur ve döner.
    """
    try:
        redis_client = get_redis_client()
        progress_key = f"snapshot_task:{task_id}"
        progress_data = redis_client.get(progress_key)
        
        if not progress_data:
            # Redis'te yok, Celery task durumunu kontrol et
            from celery_app import celery_app
            task_result = celery_app.AsyncResult(task_id)
            
            if task_result.state == 'PENDING':
                return {
                    "task_id": task_id,
                    "status": "pending",
                    "progress": 0,
                    "message": "Task kuyruğunda bekliyor..."
                }
            elif task_result.state == 'SUCCESS':
                result = task_result.result
                return {
                    "task_id": task_id,
                    "status": "completed",
                    "progress": 100,
                    "message": "Snapshot tamamlandı",
                    "result": result
                }
            elif task_result.state == 'FAILURE':
                return {
                    "task_id": task_id,
                    "status": "error",
                    "progress": 100,
                    "message": str(task_result.info) if task_result.info else "Snapshot başarısız"
                }
            else:
                return {
                    "task_id": task_id,
                    "status": task_result.state.lower(),
                    "progress": 50,
                    "message": f"Task durumu: {task_result.state}"
                }
        
        return json.loads(progress_data)
        
    except Exception as e:
        logger.error(f"Error getting snapshot status for {task_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Snapshot durumu alınamadı: {str(e)}"
        )


@router.post("/upload-iso/{upload_id}/cancel")
async def cancel_upload(
    upload_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """ISO upload işlemini iptal et"""
    iso_upload_service = ISOUploadService(db)
    
    progress = iso_upload_service.get_upload_progress(upload_id)
    if not progress:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Upload işlemi bulunamadı",
        )
    
    if progress["status"] not in ["uploading", "started"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sadece devam eden upload işlemleri iptal edilebilir",
        )
    
    cancelled = iso_upload_service.cancel_upload(upload_id)
    
    if cancelled:
        # Audit log
        try:
            audit_service = AuditService()
            audit_service.log_action(
                db=db,
                user_id=current_user.id,
                action="iso_upload_cancelled",
                resource_type="vm",
                resource_id=str(progress.get("vm_id", "unknown")),
                details={
                    "upload_id": upload_id,
                    "vm_name": progress.get("vm_name", "unknown"),
                    "iso_filename": progress.get("iso_filename", "unknown"),
                },
            )
            logger.info(f"Audit log yazıldı: iso_upload_cancelled, user_id={current_user.id}, upload_id={upload_id}")
        except Exception as audit_error:
            logger.error(f"Audit log yazılamadı: {audit_error}", exc_info=True)
        
        return {"status": "cancelled", "message": "Upload işlemi iptal edildi"}
    
    return {"status": "error", "message": "Upload iptal edilemedi"}
