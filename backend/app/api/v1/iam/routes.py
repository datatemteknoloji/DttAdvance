from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
import os
import ssl
from app.core.logging import get_logger

logger = get_logger(__name__)

# Cryptography için optional import (DER formatı desteği için)
try:
    from cryptography import x509
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import serialization
    CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
    default_backend = None
    CRYPTOGRAPHY_AVAILABLE = False
    logger.warning("cryptography kütüphanesi yüklü değil, DER formatı desteği devre dışı")
from app.core.database import get_db
from app.core.dependencies import get_current_admin, get_current_user
from app.models.user import User
from app.models.local_group import LocalGroup
from app.models.ad_user import ADUser, ADUserRole
from app.models.ad_config import ADConfig
from app.models.ad_group import ADGroup, ADGroupRole
from app.models.iam_settings import IAMSettings
from app.models.host_permissions import ADUserHostPermissions, ADGroupHostPermissions
from app.services.ad_service import ADService
from app.services.ad_group_service import ADGroupService
from app.services.user_service import UserService
from app.core.security import encrypt_secret
from app.core.audit import AuditService
from app.services.host_target_service import HostTargetService
from app.services.vm_service import VMService
from app.repositories.ad_repository import ADUserRepository
from app.repositories.ad_group_repository import ADGroupRepository
from app.repositories.user_repository import UserRepository
from app.models.user import UserRole, UserType
from app.api.websocket.connection_manager import connection_manager
from app.services.cache_service import invalidate_vm_list_cache

router = APIRouter()


async def _notify_rbac_change(username: str, event_type: str, data: dict) -> None:
    """RBAC değişiklik bildirimini WebSocket üzerinden yayınlar ve
    /api/v1/vms response cache namespace'ini invalidate eder.

    `/api/v1/vms` endpoint'i Redis cache kullanır ve cache anahtarı global
    bir `vm_list_cache_buster` değerine bağlıdır. Host target/permission/role
    değişikliklerinde buster bump edilmezse customer client `force=true` ile
    yeniden istek atsa bile backend cache'lenmiş eski listeyi döndürür.
    Bu helper invalidate ile broadcast'i tek noktada güvene alır.
    """
    try:
        invalidate_vm_list_cache()
    except Exception:
        # Cache invalidate hatası kullanıcı işlemini bloklamamalı
        pass
    # NOT: Burada helper kendisini değil, gerçek WebSocket broadcaster'ı
    # çağırmalı. Aksi halde sonsuz recursion oluşur.
    await connection_manager.broadcast_to_user(
        username=username,
        event_type=event_type,
        data=data,
    )


class ADConfigCreate(BaseModel):
    domain: str
    server: str
    port: int = 389
    base_dn: str
    bind_username: str
    bind_password: str
    use_ssl: bool = False


class ADConfigResponse(BaseModel):
    id: int
    domain: str
    server: str
    port: int
    base_dn: str
    bind_username: str
    use_ssl: bool
    is_active: bool
    
    class Config:
        from_attributes = True


class ADGroupBasicResponse(BaseModel):
    id: int
    group_name: str
    group_role: str
    
    class Config:
        from_attributes = True


class ADUserResponse(BaseModel):
    id: int
    username: str
    email: Optional[str]
    display_name: Optional[str]
    user_role: str
    is_active: bool
    last_sync_at: Optional[str]
    groups: Optional[List[ADGroupBasicResponse]] = []
    host_targets: Optional[List[str]] = []
    user_type: Optional[str] = "ad"  # Always "ad" for AD users
    
    class Config:
        from_attributes = True


class UpdateUserRoleRequest(BaseModel):
    role: str  # "none", "admin", "customer"


@router.post("/config", response_model=ADConfigResponse, status_code=status.HTTP_201_CREATED)
async def create_ad_config(
    config_data: ADConfigCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """AD konfigürasyonu oluştur (Admin only)"""
    ad_service = ADService(db)
    
    # Password'u encrypt et
    encrypted_password = encrypt_secret(config_data.bind_password)
    
    config = ADConfig(
        domain=config_data.domain,
        server=config_data.server,
        port=config_data.port,
        base_dn=config_data.base_dn,
        bind_username=config_data.bind_username,
        bind_password=encrypted_password,
        use_ssl=config_data.use_ssl,
        is_active=True,
    )
    
    # Config'i oluştur (commit edildikten sonra exception olsa bile config korunmalı)
    try:
        ad_service.config_repo.create(config)
    except Exception as e:
        logger.error(f"AD config oluşturma hatası: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"AD konfigürasyonu oluşturulurken hata oluştu: {str(e)}"
        )
    
    # SSL açıksa sertifika kontrolü yap (ama config oluşturulmuş olmalı)
    if config_data.use_ssl:
        try:
            # Sertifika parse kontrolü (yanlış sertifika varsa uyarı ver)
            ca_cert_path = ad_service._get_ad_ca_cert_path()
            if ca_cert_path:
                try:
                    # Sertifika dosyasını parse etmeyi dene
                    if CRYPTOGRAPHY_AVAILABLE:
                        with open(ca_cert_path, 'rb') as f:
                            cert_data = f.read()
                        try:
                            # PEM formatında parse et
                            cert_str = cert_data.decode('utf-8', errors='ignore')
                            if 'BEGIN CERTIFICATE' in cert_str or 'BEGIN CERT' in cert_str:
                                x509.load_pem_x509_certificate(cert_data, default_backend())
                            else:
                                # DER formatında parse et
                                x509.load_der_x509_certificate(cert_data, default_backend())
                        except Exception as cert_error:
                            logger.warning(f"AD CA sertifikası parse edilemedi (yanlış format olabilir): {cert_error}")
                            # Sertifika parse edilemese bile config oluşturulmuş, sadece uyarı ver
                except Exception as cert_check_error:
                    logger.warning(f"AD CA sertifikası kontrolü başarısız: {cert_check_error}")
                    # Sertifika kontrolü başarısız olsa bile config oluşturulmuş, devam et
        except Exception as ssl_check_error:
            logger.warning(f"SSL sertifika kontrolü sırasında hata: {ssl_check_error}")
            # SSL kontrolü başarısız olsa bile config oluşturulmuş, devam et
    
    # Audit log (hata olsa bile log'lanmalı)
    try:
        audit_service = AuditService()
        audit_details = {"domain": config.domain, "server": config.server}
        audit_service.log_action(
            db=db,
            user_id=current_user.id,
            action="ad_config_created",
            resource_type="ad_config",
            resource_id=str(config.id),
            details=audit_details,
        )
    except Exception as audit_error:
        logger.warning(f"Audit log oluşturulamadı: {audit_error}")
        # Audit log başarısız olsa bile config oluşturulmuş, devam et
    
    return ADConfigResponse(
        id=config.id,
        domain=config.domain,
        server=config.server,
        port=config.port,
        base_dn=config.base_dn,
        bind_username=config.bind_username,
        use_ssl=config.use_ssl,
        is_active=config.is_active,
    )


@router.get("/config", response_model=Optional[ADConfigResponse])
async def get_ad_config(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Aktif AD konfigürasyonunu getir"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        return None
    
    return ADConfigResponse(
        id=config.id,
        domain=config.domain,
        server=config.server,
        port=config.port,
        base_dn=config.base_dn,
        bind_username=config.bind_username,
        use_ssl=config.use_ssl,
        is_active=config.is_active,
    )


@router.post("/config/test-connection")
async def test_ad_connection(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """AD bağlantısını test et"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AD konfigürasyonu bulunamadı",
        )
    
    result = ad_service.test_connection(config)
    
    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["message"],
        )
    
    return result


@router.get("/config/all", response_model=List[ADConfigResponse])
async def get_all_ad_configs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Tüm AD konfigürasyonlarını getir (aktif ve inactive)"""
    ad_service = ADService(db)
    all_configs = ad_service.config_repo.get_all()
    
    return [
        ADConfigResponse(
            id=config.id,
            domain=config.domain,
            server=config.server,
            port=config.port,
            base_dn=config.base_dn,
            bind_username=config.bind_username,
            use_ssl=config.use_ssl,
            is_active=config.is_active,
        )
        for config in all_configs
    ]


@router.put("/config/{config_id}/activate")
async def activate_ad_config(
    config_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Mevcut AD config'i tekrar aktif et"""
    ad_service = ADService(db)
    config = ad_service.config_repo.get_by_id(config_id)
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AD konfigürasyonu bulunamadı",
        )
    
    # Tüm config'leri deaktive et (sadece bir aktif olabilir)
    all_configs = ad_service.config_repo.get_all()
    for c in all_configs:
        if c.is_active:
            c.is_active = False
            ad_service.config_repo.update(c)
    
    # Seçilen config'i aktif et
    config.is_active = True
    ad_service.config_repo.update(config)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_config_activated",
        resource_type="ad_config",
        resource_id=str(config.id),
        details={"domain": config.domain, "server": config.server},
    )
    
    return {
        "success": True,
        "message": "AD konfigürasyonu aktif edildi",
        "config": ADConfigResponse(
            id=config.id,
            domain=config.domain,
            server=config.server,
            port=config.port,
            base_dn=config.base_dn,
            bind_username=config.bind_username,
            use_ssl=config.use_ssl,
            is_active=config.is_active,
        )
    }


@router.delete("/config")
async def deactivate_ad_config(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Aktif AD konfigürasyonunu deaktive et (bağlantıyı kes)"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aktif AD konfigürasyonu bulunamadı",
        )
    
    # Config'i deaktive et
    config.is_active = False
    ad_service.config_repo.update(config)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_config_deactivated",
        resource_type="ad_config",
        resource_id=str(config.id),
        details={"domain": config.domain, "server": config.server},
    )
    
    return {"success": True, "message": "AD konfigürasyonu deaktive edildi"}


@router.delete("/config/delete-all")
async def delete_ad_connection_with_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Aktif AD konfigürasyonunu, tüm AD kullanıcılarını ve gruplarını sil"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aktif AD konfigürasyonu bulunamadı",
        )
    
    # Önce kullanıcı ve grup sayılarını al (frontend'e bilgi vermek için)
    user_repo = ADUserRepository(db)
    group_repo = ADGroupRepository(db)
    all_users = user_repo.get_all()
    all_groups = group_repo.get_all()
    users_count = len(all_users)
    groups_count = len(all_groups)
    
    # Config bilgilerini sakla (silme sonrası erişilemez)
    config_domain = config.domain
    config_server = config.server
    config_id = config.id
    
    # Tüm AD users'ları sil (cascade ile ilişkili kayıtlar da silinir)
    deleted_users_count = 0
    for user in all_users:
        try:
            user_repo.delete(user.id)
            deleted_users_count += 1
        except Exception as e:
            # Transaction abort veya başka bir hata oluşursa rollback yap ve devam et
            error_str = str(e).lower()
            if "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                try:
                    db.rollback()
                except Exception:
                    pass
            logger.warning(f"Failed to delete AD user {user.id}: {e}")
    
    # Tüm AD groups'ları sil (cascade ile ilişkili kayıtlar da silinir)
    deleted_groups_count = 0
    for group in all_groups:
        try:
            group_repo.delete(group.id)
            deleted_groups_count += 1
        except Exception as e:
            # Transaction abort veya başka bir hata oluşursa rollback yap ve devam et
            error_str = str(e).lower()
            if "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                try:
                    db.rollback()
                except Exception:
                    pass
            logger.warning(f"Failed to delete AD group {group.id}: {e}")
    
    # Config'i sil (transaction abort kontrolü ile)
    try:
        ad_service.config_repo.delete(config_id)
    except Exception as e:
        # Transaction abort veya başka bir hata oluşursa rollback yap
        error_str = str(e).lower()
        if "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
            try:
                db.rollback()
            except Exception:
                pass
        # Config silme başarısız olsa bile devam et (kullanıcılar ve gruplar silindi)
        logger.warning(f"Failed to delete AD config {config_id}: {e}")
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_connection_deleted_with_data",
        resource_type="ad_config",
        resource_id=str(config_id),
        details={
            "domain": config_domain,
            "server": config_server,
            "deleted_users": deleted_users_count,
            "deleted_groups": deleted_groups_count,
        },
    )
    
    return {
        "success": True,
        "message": f"AD bağlantısı ve tüm kayıtlar silindi. {deleted_users_count} kullanıcı, {deleted_groups_count} grup silindi.",
        "deleted_users": deleted_users_count,
        "deleted_groups": deleted_groups_count,
        "users_count": users_count,
        "groups_count": groups_count,
    }


@router.delete("/config/{config_id}")
async def delete_ad_config(
    config_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Belirli bir AD config'i sil (aktif olmayan config'ler silinebilir)"""
    ad_service = ADService(db)
    config = ad_service.config_repo.get_by_id(config_id)
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AD konfigürasyonu bulunamadı",
        )
    
    # Aktif config silinemez (önce disconnect yapılmalı)
    if config.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Aktif AD konfigürasyonu silinemez. Önce bağlantıyı kesin.",
        )
    
    # Config bilgilerini sakla (silme sonrası erişilemez)
    config_domain = config.domain
    config_server = config.server
    
    # Config'i sil
    ad_service.config_repo.delete(config_id)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_config_deleted",
        resource_type="ad_config",
        resource_id=str(config_id),
        details={"domain": config_domain, "server": config_server},
    )
    
    return {"success": True, "message": "AD konfigürasyonu silindi"}


@router.get("/config/delete-all/preview")
async def preview_delete_ad_connection(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Silme işlemi öncesi önizleme - kaç kullanıcı ve grup silineceğini göster"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aktif AD konfigürasyonu bulunamadı",
        )
    
    user_repo = ADUserRepository(db)
    group_repo = ADGroupRepository(db)
    all_users = user_repo.get_all()
    all_groups = group_repo.get_all()
    
    return {
        "users_count": len(all_users),
        "groups_count": len(all_groups),
        "config": {
            "domain": config.domain,
            "server": config.server,
            "port": config.port,
        },
    }


@router.post("/sync-all")
async def sync_all_ad(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """AD'den önce grupları, sonra kullanıcıları senkronize et (ÖNERİLEN)"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AD konfigürasyonu bulunamadı. Önce AD konfigürasyonu oluşturun.",
        )
    
    result = ad_service.sync_all(config)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_sync_all",
        resource_type="ad_sync",
        resource_id=None,
        details={
            "groups": result.get("groups", {}),
            "users": result.get("users", {}),
        },
    )
    
    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["message"],
        )
    
    return result


@router.post("/users/sync")
async def sync_ad_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """AD'den kullanıcıları senkronize et (Grup senkronizasyonundan SONRA çağrılmalı)"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AD konfigürasyonu bulunamadı. Önce AD konfigürasyonu oluşturun.",
        )
    
    result = ad_service.sync_users(config)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_users_synced",
        resource_type="ad_users",
        resource_id=None,
        details={
            "synced_count": result.get("synced_count", 0),
            "updated_count": result.get("updated_count", 0),
            "deleted_count": result.get("deleted_count", 0),
        },
    )
    
    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["message"],
        )
    
    return result


class ADUserListResponse(BaseModel):
    users: List[ADUserResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


@router.get("/users", response_model=ADUserListResponse)
async def get_ad_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(5, ge=1, le=100),
    search: Optional[str] = Query(None, description="Search in username, email, display_name, or group name"),
    sort_by: Optional[str] = Query(None, description="Sort by: username, display_name, email, user_role, groups, last_sync_at"),
    sort_order: Optional[str] = Query("asc", description="Sort order: asc or desc"),
    user_type: Optional[str] = Query(None, description="Filter by user type: 'ad' or 'local'"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get all users (AD and/or local) with pagination, search, and sorting. 
    If user_type is not specified, returns only AD users (backward compatibility).
    If user_type='local', returns only local users.
    If user_type='ad', returns only AD users.
    """
    # Handle local users
    if user_type == "local":
        user_service = UserService(db)
        user_repo = UserRepository(db)
        from sqlalchemy import or_, asc, desc
        from app.models.user import User as UserModel
        
        query = db.query(UserModel).filter(UserModel.user_type == UserType.LOCAL)
        
        # Search
        if search:
            search_term = f"%{search}%"
            query = query.filter(
                or_(
                    UserModel.username.ilike(search_term),
                    UserModel.email.ilike(search_term),
                )
            )
        
        # Sorting
        if sort_by:
            if sort_by == "username":
                col = UserModel.username.desc() if sort_order == "desc" else UserModel.username.asc()
                query = query.order_by(col)
            elif sort_by == "email":
                col = UserModel.email.desc() if sort_order == "desc" else UserModel.email.asc()
                query = query.order_by(col)
            elif sort_by == "user_role":
                from sqlalchemy import String, cast
                role_str = cast(UserModel.role, String)
                col = role_str.desc() if sort_order == "desc" else role_str.asc()
                query = query.order_by(col)
        else:
            query = query.order_by(asc(UserModel.username))
        
        # Count total
        total = query.count()
        
        # Pagination
        users = query.offset(skip).limit(limit).all()
        
        # Build response
        result = []
        for user in users:
            host_targets = user_service.get_user_host_targets(user.id)
            result.append(
                ADUserResponse(
                    id=user.id,
                    username=user.username,
                    email=user.get_email if hasattr(user, 'get_email') else None,
                    display_name=None,  # Local users don't have display_name
                    user_role=user.role.value,
                    is_active=user.is_active,
                    last_sync_at=None,  # Local users don't have last_sync_at
                    groups=[],
                    host_targets=host_targets,
                    user_type="local",
                )
            )
        
        total_pages = (total + limit - 1) // limit if limit > 0 else 1
        return ADUserListResponse(
            users=result,
            total=total,
            page=(skip // limit) + 1 if limit > 0 else 1,
            page_size=limit,
            total_pages=total_pages,
        )
    
    # Handle AD users (default behavior for backward compatibility)
    from app.models.ad_user import ADUser
    from app.models.host_target import ADUserHostTarget
    from sqlalchemy.orm import joinedload
    from sqlalchemy import asc, desc, func
    
    # Aktif AD config kontrolü - yoksa boş liste döndür
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    if not config:
        return ADUserListResponse(
            users=[],
            total=0,
            page=1,
            page_size=limit,
            total_pages=1,
        )
    
    # Bağlantı testi yap - başarısızsa boş liste döndür (şifre yanlışsa liste gösterilmemeli)
    connection_test = ad_service.test_connection(config)
    if not connection_test.get("success", False):
        # Bağlantı başarısız (şifre yanlış veya başka bir sorun) - boş liste döndür
        return ADUserListResponse(
            users=[],
            total=0,
            page=1,
            page_size=limit,
            total_pages=1,
        )
    
    query = db.query(ADUser).options(
        joinedload(ADUser.groups),
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
    )
    
    # Sorting (search'ten önce yapılmalı)
    if sort_by:
        from sqlalchemy import String, cast
        is_desc = sort_order and sort_order.lower() == "desc"
        if sort_by == "username":
            col = ADUser.username.desc() if is_desc else ADUser.username.asc()
            query = query.order_by(col)
        elif sort_by == "user_role":
            # Cast enum to string for alphabetical sorting
            role_str = cast(ADUser.user_role, String)
            col = role_str.desc() if is_desc else role_str.asc()
            query = query.order_by(col)
        elif sort_by == "last_sync_at":
            from sqlalchemy import nullslast
            col = ADUser.last_sync_at.desc() if is_desc else ADUser.last_sync_at.asc()
            query = query.order_by(nullslast(col))
        # display_name ve email sorting kaldırıldı (şifrelenmiş alanlar)
    
    # Tüm kullanıcıları çek (search için decrypt edilmiş değerlere ihtiyacımız var)
    all_users = query.all()
    
    # Search filter - Python tarafında filtreleme (şifrelenmiş alanlar için)
    search_term = None
    if search:
        search_term = search.lower()
        from app.models.ad_group import ADGroup
        # Grup isimlerini de kontrol et
        matching_group_ids = set()
        for group in db.query(ADGroup).all():
            group_name = group.get_group_name or ""
            if search_term in group_name.lower():
                matching_group_ids.add(group.id)
        
        filtered_users = []
        for user in all_users:
            # Username kontrolü
            if search_term in user.username.lower():
                filtered_users.append(user)
                continue
            # Email kontrolü (decrypt edilmiş)
            email = user.get_email or ""
            if search_term in email.lower():
                filtered_users.append(user)
                continue
            # Display name kontrolü (decrypt edilmiş)
            display_name = user.get_display_name or ""
            if search_term in display_name.lower():
                filtered_users.append(user)
                continue
            # Grup üyeliği kontrolü
            if user.groups:
                for group in user.groups:
                    if group.id in matching_group_ids:
                        filtered_users.append(user)
                        break
        all_users = filtered_users
    
    # Get total count
    total = len(all_users)
    
    # Pagination
    users = all_users[skip:skip + limit]
    
    result = []
    for user in users:
        # Get user's groups
        user_groups: List[ADGroupBasicResponse] = []
        if user.groups:
            user_groups = [
                ADGroupBasicResponse(
                    id=group.id,
                    group_name=group.get_group_name or "Unknown",
                    group_role=group.group_role.value,
                )
                for group in user.groups
            ]

        # Host targets (doğrudan kullanıcıya atanmış olanlar)
        user_host_targets: List[str] = []
        for rel in getattr(user, "host_targets", []) or []:
            host_target = getattr(rel, "host_target", None)
            if host_target and host_target.name:
                user_host_targets.append(host_target.name)

        result.append(
            ADUserResponse(
                id=user.id,
                username=user.username,
                email=user.get_email,
                display_name=user.get_display_name,
                user_role=user.user_role.value,
                is_active=user.is_active,
                last_sync_at=user.last_sync_at.isoformat() if user.last_sync_at else None,
                groups=user_groups,
                host_targets=user_host_targets,
                user_type="ad",
            )
        )
    
    page = (skip // limit) + 1
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    
    return ADUserListResponse(
        users=result,
        total=total,
        page=page,
        page_size=limit,
        total_pages=total_pages,
    )


@router.put("/users/{user_id}/role", response_model=ADUserResponse)
async def update_user_role(
    user_id: int,
    request: UpdateUserRoleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Kullanıcı rolünü güncelle"""
    try:
        role = ADUserRole(request.role.lower())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Geçersiz rol: {request.role}. Geçerli roller: none, admin, customer",
        )
    
    ad_service = ADService(db)
    user = ad_service.update_user_role(user_id, role)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_user_role_updated",
        resource_type="ad_user",
        resource_id=str(user.id),
        details={
            "username": user.username,
            "old_role": "unknown",
            "new_role": role.value,
        },
    )

    # WebSocket bildirimi - kullanıcı rolü değiştiğinde client'lar haberdar olsun
    try:
        await _notify_rbac_change(
            username=user.username,
            event_type="role_updated",
            data={
                "user_id": user.id,
                "username": user.username,
                "new_role": role.value,
            },
        )
    except Exception:
        # WS hatası rol güncellemesini etkilemesin
        pass
    
    # Get user's groups
    user_groups: List[ADGroupBasicResponse] = []
    if user.groups:
        user_groups = [
            ADGroupBasicResponse(
                id=group.id,
                group_name=group.get_group_name or "Unknown",
                group_role=group.group_role.value,
            )
            for group in user.groups
        ]
    
    return ADUserResponse(
        id=user.id,
        username=user.username,
        email=user.get_email,
        display_name=user.get_display_name,
        user_role=user.user_role.value,
        is_active=user.is_active,
        last_sync_at=user.last_sync_at.isoformat() if user.last_sync_at else None,
        groups=user_groups,
    )


# ========== Local Users Endpoints ==========

class LocalUserCreateRequest(BaseModel):
    username: str
    password: str
    password_again: str
    role: Optional[str] = None  # "none", "admin", or "customer" - default is "none"
    email: Optional[str] = None
    is_unlimited_access: bool = False
    access_expires_at: Optional[datetime] = None
    group_names: Optional[List[str]] = []


class LocalUserUpdateRequest(BaseModel):
    username: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    is_unlimited_access: Optional[bool] = None
    access_expires_at: Optional[datetime] = None
    group_names: Optional[List[str]] = None
    # is_active is not used for local users (they are always active)
    # Keeping it for backward compatibility but it will be ignored


class LocalUserPasswordResetRequest(BaseModel):
    new_password: str


class LocalUserResponse(BaseModel):
    id: int
    username: str
    email: Optional[str]
    user_type: str
    role: str
    is_active: bool
    created_at: Optional[str]
    updated_at: Optional[str]
    host_targets: Optional[List[str]] = []
    is_unlimited_access: bool = False
    access_expires_at: Optional[str] = None
    groups: Optional[List[ADGroupBasicResponse]] = []
    
    class Config:
        from_attributes = True


class LocalUserListResponse(BaseModel):
    users: List[LocalUserResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class LocalGroupCreateRequest(BaseModel):
    name: str
    description: Optional[str] = None


class LocalGroupResponse(BaseModel):
    id: int
    group_name: str
    distinguished_name: Optional[str] = None
    sam_account_name: Optional[str] = None
    group_role: str = "none"
    is_active: bool = True
    member_count: int
    last_sync_at: Optional[str] = None
    host_targets: Optional[List[str]] = []
    source: str = "local"


class LocalGroupListResponse(BaseModel):
    groups: List[LocalGroupResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class UserHostTargetsResponse(BaseModel):
    targets: List[str]


class HostTargetUpdateRequest(BaseModel):
    targets: List[str]


class VMPermissionInfo(BaseModel):
    vm_id: int
    vm_name: str
    vcenter_name: Optional[str]
    host_targets: List[str]
    console_permission: bool
    power_permission: bool
    iso_permission: bool
    snapshot_permission: bool


class UserVMPermissionsResponse(BaseModel):
    vms: List[VMPermissionInfo]


class UserVMPermissionsResponseWithRole(BaseModel):
    user_role: str
    message: Optional[str] = None
    vms: Optional[List[VMPermissionInfo]] = None


class PendingPurgeUserItem(BaseModel):
    id: int
    username: str
    access_expires_at: str
    purge_at: str


class PendingPurgeSoonResponse(BaseModel):
    users: List[PendingPurgeUserItem]
    grace_days: int
    hours: int


@router.get("/local-users/pending-purge-soon", response_model=PendingPurgeSoonResponse)
async def list_local_users_pending_purge_soon(
    hours: int = Query(24, ge=1, le=168),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Local users who will be permanently deleted within the next `hours` (after access lock + grace)."""
    user_service = UserService(db)
    grace = UserService.get_purge_grace_days(db)
    raw = user_service.list_local_users_pending_purge_within_hours(hours=hours)
    return PendingPurgeSoonResponse(
        users=[
            PendingPurgeUserItem(
                id=u["id"],
                username=u["username"],
                access_expires_at=u["access_expires_at"],
                purge_at=u["purge_at"],
            )
            for u in raw
        ],
        grace_days=grace,
        hours=hours,
    )


@router.post("/local-users", response_model=LocalUserResponse, status_code=status.HTTP_201_CREATED)
async def create_local_user(
    request: LocalUserCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Create a new local user"""
    # Validate password match
    if request.password != request.password_again:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match",
        )
    
    # Validate role (default is NONE if not provided)
    role = None
    if request.role:
        try:
            # Convert to uppercase to match enum values (NONE, ADMIN, CUSTOMER)
            role = UserRole(request.role.upper())
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid role: {request.role}. Valid roles: none, admin, customer",
            )
    
    user_service = UserService(db)
    try:
        user = user_service.create_local_user(
            username=request.username,
            password=request.password,
            role=role,  # None means default (NONE)
            email=request.email,
            is_unlimited_access=request.is_unlimited_access,
            access_expires_at=request.access_expires_at,
            group_names=request.group_names or [],
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="local_user_created",
        resource_type="user",
        resource_id=str(user.id),
        details={
            "username": user.username,
            "role": (role.value if role else user.role.value),
            "is_unlimited_access": user.is_unlimited_access,
            "access_expires_at": user.access_expires_at.isoformat() if user.access_expires_at else None,
            "groups": [g.name for g in (user.local_groups or [])],
        },
    )
    
    # Get host targets
    host_targets = user_service.get_user_host_targets(user.id)
    
    return LocalUserResponse(
        id=user.id,
        username=user.username,
        email=user.get_email if hasattr(user, 'get_email') else None,
        user_type=user.user_type.value,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.isoformat() if user.created_at else None,
        updated_at=user.updated_at.isoformat() if user.updated_at else None,
        host_targets=host_targets,
        is_unlimited_access=user.is_unlimited_access,
        access_expires_at=user.access_expires_at.isoformat() if user.access_expires_at else None,
        groups=[
            ADGroupBasicResponse(id=g.id, group_name=g.name, group_role="none")
            for g in (user.local_groups or [])
        ],
    )


@router.get("/local-users", response_model=LocalUserListResponse)
async def get_local_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(5, ge=1, le=100),
    search: Optional[str] = Query(None, description="Search in username or email"),
    sort_by: Optional[str] = Query(None, description="Sort by: username, email, role, created_at"),
    sort_order: Optional[str] = Query("asc", description="Sort order: asc or desc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get all local users with pagination, search, and sorting"""
    from sqlalchemy import or_, asc, desc, func
    from app.models.user import User as UserModel
    
    query = db.query(UserModel).filter(UserModel.user_type == UserType.LOCAL)
    
    # Search
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            or_(
                UserModel.username.ilike(search_term),
                UserModel.email.ilike(search_term),
            )
        )
    
    # Sorting
    if sort_by:
        sort_column = None
        if sort_by == "username":
            sort_column = UserModel.username
        elif sort_by == "email":
            sort_column = UserModel.email
        elif sort_by == "role":
            sort_column = UserModel.role
        elif sort_by == "created_at":
            sort_column = UserModel.created_at
        
        if sort_column:
            if sort_order == "desc":
                query = query.order_by(desc(sort_column))
            else:
                query = query.order_by(asc(sort_column))
    else:
        query = query.order_by(asc(UserModel.username))
    
    # Count total
    total = query.count()
    
    # Pagination
    users = query.offset(skip).limit(limit).all()
    
    # Get host targets for each user
    user_service = UserService(db)
    user_responses = []
    for user in users:
        host_targets = user_service.get_user_host_targets(user.id)
        user_responses.append(
            LocalUserResponse(
                id=user.id,
                username=user.username,
                email=user.get_email if hasattr(user, 'get_email') else None,
                user_type=user.user_type.value,
                role=user.role.value,
                is_active=user.is_active,
                created_at=user.created_at.isoformat() if user.created_at else None,
                updated_at=user.updated_at.isoformat() if user.updated_at else None,
                host_targets=host_targets,
                is_unlimited_access=user.is_unlimited_access,
                access_expires_at=user.access_expires_at.isoformat() if user.access_expires_at else None,
                groups=[
                    ADGroupBasicResponse(id=g.id, group_name=g.name, group_role="none")
                    for g in (user.local_groups or [])
                ],
            )
        )
    
    total_pages = (total + limit - 1) // limit if limit > 0 else 1
    
    return LocalUserListResponse(
        users=user_responses,
        total=total,
        page=(skip // limit) + 1 if limit > 0 else 1,
        page_size=limit,
        total_pages=total_pages,
    )


@router.get("/local-users/{user_id}", response_model=LocalUserResponse)
async def get_local_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get a specific local user"""
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user or user.user_type != UserType.LOCAL:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local user not found",
        )
    
    host_targets = user_service.get_user_host_targets(user.id)
    
    return LocalUserResponse(
        id=user.id,
        username=user.username,
        email=user.get_email if hasattr(user, 'get_email') else None,
        user_type=user.user_type.value,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.isoformat() if user.created_at else None,
        updated_at=user.updated_at.isoformat() if user.updated_at else None,
        host_targets=host_targets,
        is_unlimited_access=user.is_unlimited_access,
        access_expires_at=user.access_expires_at.isoformat() if user.access_expires_at else None,
        groups=[
            ADGroupBasicResponse(id=g.id, group_name=g.name, group_role="none")
            for g in (user.local_groups or [])
        ],
    )


@router.put("/local-users/{user_id}", response_model=LocalUserResponse)
async def update_local_user(
    user_id: int,
    request: LocalUserUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Update a local user"""
    from app.models.user import UserType
    
    # Check if target user is root user (early check)
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    
    # Root user protection - role and username cannot be changed
    if target_user.user_type == UserType.ROOT or target_user.username == "root":
        if request.role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Root user role cannot be changed",
            )
        if request.username and request.username != target_user.username:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Root user username cannot be changed",
            )
    
    user_service = UserService(db)
    
    # Validate role if provided
    role = None
    if request.role:
        try:
            # Convert to uppercase to match enum values (NONE, ADMIN, CUSTOMER)
            role = UserRole(request.role.upper())
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid role: {request.role}. Valid roles: none, admin, customer",
            )
    
    try:
        # Local users are always active, ignore is_active field
        user = user_service.update_local_user(
            user_id=user_id,
            username=request.username,
            email=request.email,
            role=role,
            is_active=None,  # Always None for local users
            is_unlimited_access=request.is_unlimited_access,
            access_expires_at=request.access_expires_at,
            group_names=request.group_names,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local user not found",
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="local_user_updated",
        resource_type="user",
        resource_id=str(user.id),
        details={
            "username": user.username,
            "updated_fields": request.dict(exclude_unset=True),
        },
    )
    
    host_targets = user_service.get_user_host_targets(user.id)
    
    return LocalUserResponse(
        id=user.id,
        username=user.username,
        email=user.get_email if hasattr(user, 'get_email') else None,
        user_type=user.user_type.value,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.isoformat() if user.created_at else None,
        updated_at=user.updated_at.isoformat() if user.updated_at else None,
        host_targets=host_targets,
        is_unlimited_access=user.is_unlimited_access,
        access_expires_at=user.access_expires_at.isoformat() if user.access_expires_at else None,
        groups=[
            ADGroupBasicResponse(id=g.id, group_name=g.name, group_role="none")
            for g in (user.local_groups or [])
        ],
    )


@router.put("/local-users/{user_id}/password")
async def reset_local_user_password(
    user_id: int,
    request: LocalUserPasswordResetRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Reset password for a local user (admin only)"""
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    
    try:
        success = user_service.reset_password(user_id, request.new_password)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="local_user_password_reset",
        resource_type="user",
        resource_id=str(user_id),
        details={
            "username": user.username,
        },
    )
    
    return {"message": "Password reset successfully"}


@router.delete("/local-users/{user_id}")
async def delete_local_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Delete a local user"""
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    
    username = user.username
    
    try:
        deleted = user_service.delete_local_user(user_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="local_user_deleted",
        resource_type="user",
        resource_id=str(user_id),
        details={
            "username": username,
        },
    )
    
    return {"message": "User deleted successfully"}


@router.get("/local-users/{user_id}/host-targets", response_model=UserHostTargetsResponse)
async def get_local_user_host_targets(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host targets for a local user"""
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user or user.user_type != UserType.LOCAL:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local user not found",
        )
    
    targets = user_service.get_user_host_targets(user_id)
    return UserHostTargetsResponse(targets=targets)


@router.put("/local-users/{user_id}/host-targets", response_model=List[str])
async def update_local_user_host_targets(
    user_id: int,
    request: HostTargetUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Update host targets for a local user"""
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user or user.user_type != UserType.LOCAL:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local user not found",
        )
    
    try:
        targets = user_service.update_user_host_targets(user_id, request.targets)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="local_user_host_targets_updated",
        resource_type="user",
        resource_id=str(user_id),
        details={
            "username": user.username,
            "targets": targets,
        },
    )
    
    # WebSocket bildirimi gönder
    await _notify_rbac_change(
        username=user.username,
        event_type="host_targets_updated",
        data={
            "user_id": user.id,
            "username": user.username,
            "targets": targets,
        }
    )
    
    return targets


@router.get("/local-users/{user_id}/host-permissions")
async def get_local_user_host_permissions(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host permissions for a local user"""
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user or user.user_type != UserType.LOCAL:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local user not found",
        )
    
    permissions = user_service.get_user_host_permissions(user_id)
    return permissions


@router.put("/local-users/{user_id}/host-permissions")
async def update_local_user_host_permissions(
    user_id: int,
    request: Dict[str, bool],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Update host permissions for a local user"""
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    logger.info(f"Updating host permissions for local user {user_id}, request: {request}")
    
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user or user.user_type != UserType.LOCAL:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local user not found",
        )
    
    # Extract permissions from request
    console_permission = request.get("console_permission", True)
    power_permission = request.get("power_permission", False)
    iso_permission = request.get("iso_permission", False)
    snapshot_permission = request.get("snapshot_permission", False)
    
    logger.info(f"Extracted permissions for user {user.username}: console={console_permission}, power={power_permission}, iso={iso_permission}, snapshot={snapshot_permission}")
    
    try:
        permissions = user_service.update_user_host_permissions(
            user_id,
            console_permission,
            power_permission,
            iso_permission,
            snapshot_permission,
        )
        logger.info(f"Permissions updated successfully for user {user.username}: {permissions}")
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="local_user_host_permissions_updated",
        resource_type="user",
        resource_id=str(user_id),
        details={
            "username": user.username,
            "permissions": permissions,
        },
    )
    
    # WebSocket bildirimi gönder
    await _notify_rbac_change(
        username=user.username,
        event_type="host_permissions_updated",
        data={
            "user_id": user.id,
            "username": user.username,
            "console_permission": permissions.get("console_permission", True),
            "power_permission": permissions.get("power_permission", False),
            "iso_permission": permissions.get("iso_permission", False),
            "snapshot_permission": permissions.get("snapshot_permission", False),
        }
    )
    
    return permissions


@router.get("/local-users/{user_id}/vm-permissions", response_model=UserVMPermissionsResponseWithRole)
async def get_local_user_vm_permissions(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get VM permissions for a local user"""
    user_service = UserService(db)
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    
    if not user or user.user_type != UserType.LOCAL:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local user not found",
        )
    
    try:
        result = user_service.get_user_vm_permissions(user_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    
    return UserVMPermissionsResponseWithRole(**result)


# ========== Local Groups Endpoints ==========

@router.post("/local-groups", response_model=LocalGroupResponse, status_code=status.HTTP_201_CREATED)
async def create_local_group(
    request: LocalGroupCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    group_name = (request.name or "").strip()
    if not group_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Group name is required")

    existing = db.query(LocalGroup).filter(LocalGroup.name.ilike(group_name)).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Local group already exists")

    group = LocalGroup(name=group_name, description=(request.description or None))
    db.add(group)
    db.commit()
    db.refresh(group)

    AuditService().log_action(
        db=db,
        user_id=current_user.id,
        action="local_group_created",
        resource_type="local_group",
        resource_id=str(group.id),
        details={"group_name": group.name},
    )

    return LocalGroupResponse(
        id=group.id,
        group_name=group.name,
        member_count=len(group.users or []),
    )


@router.get("/local-groups", response_model=LocalGroupListResponse)
async def get_local_groups(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    search: Optional[str] = Query(None),
    sort_by: Optional[str] = Query(None, description="Sort by: group_name, member_count, created_at"),
    sort_order: Optional[str] = Query("asc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    query = db.query(LocalGroup)

    if search:
        query = query.filter(LocalGroup.name.ilike(f"%{search}%"))

    all_groups = query.all()
    is_desc = (sort_order or "asc").lower() == "desc"
    if sort_by == "member_count":
        all_groups.sort(key=lambda g: len(g.users or []), reverse=is_desc)
    elif sort_by == "created_at":
        all_groups.sort(key=lambda g: g.created_at or datetime.min, reverse=is_desc)
    else:
        all_groups.sort(key=lambda g: (g.name or "").lower(), reverse=is_desc)

    total = len(all_groups)
    page_items = all_groups[skip:skip + limit]
    groups = [
        LocalGroupResponse(
            id=g.id,
            group_name=g.name,
            member_count=len(g.users or []),
        )
        for g in page_items
    ]

    page = (skip // limit) + 1 if limit > 0 else 1
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    return LocalGroupListResponse(
        groups=groups,
        total=total,
        page=page,
        page_size=limit,
        total_pages=total_pages,
    )


@router.get("/local-groups/{group_id}/members", response_model=List[ADUserResponse])
async def get_local_group_members(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Local group members (local users linked via local_group_members)."""
    from sqlalchemy.orm import joinedload

    group = (
        db.query(LocalGroup)
        .options(joinedload(LocalGroup.users))
        .filter(LocalGroup.id == group_id)
        .first()
    )
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local group not found")

    result: List[ADUserResponse] = []
    for m in group.users or []:
        if m.user_type != UserType.LOCAL:
            continue
        result.append(
            ADUserResponse(
                id=m.id,
                username=m.username,
                email=m.get_email,
                display_name=None,
                user_role=m.role.value.lower(),
                is_active=m.is_active,
                last_sync_at=None,
                groups=[],
                host_targets=[],
                user_type="local",
            )
        )
    return result


@router.delete("/local-groups/{group_id}")
async def delete_local_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    group = db.query(LocalGroup).filter(LocalGroup.id == group_id).first()
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local group not found")

    group_name = group.name
    db.delete(group)
    db.commit()

    AuditService().log_action(
        db=db,
        user_id=current_user.id,
        action="local_group_deleted",
        resource_type="local_group",
        resource_id=str(group_id),
        details={"group_name": group_name},
    )
    return {"message": "Local group deleted"}


# ========== AD Groups Endpoints ==========

class ADGroupResponse(BaseModel):
    id: int
    group_name: str
    distinguished_name: Optional[str]
    sam_account_name: Optional[str]
    group_role: str
    is_active: bool
    member_count: int
    last_sync_at: Optional[str]
    host_targets: Optional[List[str]] = []
    
    class Config:
        from_attributes = True


class ADGroupListResponse(BaseModel):
    groups: List[ADGroupResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class UpdateGroupRoleRequest(BaseModel):
    role: str  # "none", "admin", "customer"


@router.get("/host-targets", response_model=List[str])
async def get_host_targets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Tüm uniq host target isimlerini listele."""
    service = HostTargetService(db)
    targets = service.host_target_repo.get_all()
    return [t.name for t in targets]


@router.get("/users/{user_id}/host-targets", response_model=UserHostTargetsResponse)
async def get_user_host_targets(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host targets for a specific AD user"""
    ad_user_repo = ADUserRepository(db)
    ad_user = ad_user_repo.get_by_id(user_id)
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )
    
    service = HostTargetService(db)
    targets = service.get_user_targets(ad_user.id)
    return UserHostTargetsResponse(targets=[t.name for t in targets])


@router.get("/groups/{group_id}/host-targets", response_model=UserHostTargetsResponse)
async def get_group_host_targets(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host targets for a specific AD group"""
    ad_group_repo = ADGroupRepository(db)
    group = ad_group_repo.get_by_id(group_id)
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )
    
    service = HostTargetService(db)
    targets = service.get_group_targets(group.id)
    return UserHostTargetsResponse(targets=[t.name for t in targets])


@router.get("/users/{user_id}/vm-permissions", response_model=UserVMPermissionsResponseWithRole)
async def get_user_vm_permissions(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get VM-based permissions for a specific AD user"""
    from app.models.user import UserRole
    
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.id == user_id).first()
    
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )
    
    # Admin rolü için özel mesaj
    if ad_user.user_role == ADUserRole.ADMIN:
        return UserVMPermissionsResponseWithRole(
            user_role="admin",
            message="iam.adminFullAccess",
            vms=None,
        )
    
    # None rolü için özel mesaj
    if ad_user.user_role == ADUserRole.NONE:
        return UserVMPermissionsResponseWithRole(
            user_role="none",
            message="iam.noAccess",
            vms=None,
        )
    
    # Customer rolü için detaylı VM listesi
    # Create a synthetic User object for VMService
    # AD users have IDs > 1000000
    # Note: We need to create a User instance, but we'll use a simple approach
    # by creating a minimal object with required fields
    class SyntheticUser:
        def __init__(self, ad_user: ADUser):
            self.id = 1000000 + ad_user.id
            self.username = ad_user.username
            self.email = ad_user.email or ""
            self.role = UserRole.CUSTOMER
            self.user_type = UserType.AD  # AD user type
            self.customer_id = None
    
    synthetic_user = SyntheticUser(ad_user)
    
    # Get all VMs the user can access
    vm_service = VMService(db)
    authorized_vms = vm_service.get_all_vms(user=synthetic_user)
    
    # Get user's direct permissions (from eager loaded relationship)
    user_permissions = ad_user.host_permissions
    
    # Get effective host targets
    host_target_service = HostTargetService(db)
    user_direct_targets = host_target_service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Determine which permissions to use based on user's direct targets
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    # Initialize permission variables
    user_console = False
    user_power = False
    user_iso = False
    user_snapshot = False
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        if not user_permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
            # Reload ad_user to include the new permissions
            ad_user = db.query(ADUser).options(
                joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
                joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
                joinedload(ADUser.host_permissions)
            ).filter(ADUser.id == user_id).first()
            user_permissions = ad_user.host_permissions
        
        user_console = user_permissions.console_permission if user_permissions else True
        user_power = user_permissions.power_permission if user_permissions else False
        user_iso = user_permissions.iso_permission if user_permissions else False
        user_snapshot = user_permissions.snapshot_permission if user_permissions else False
    else:
        # User has no direct targets, use group permissions (Kural 5)
        if ad_user.groups:
            for group in ad_user.groups:
                group_perm = db.query(ADGroupHostPermissions).filter(
                    ADGroupHostPermissions.ad_group_id == group.id
                ).first()
                if group_perm:
                    user_console = user_console or group_perm.console_permission
                    user_power = user_power or group_perm.power_permission
                    user_iso = user_iso or group_perm.iso_permission
                    user_snapshot = user_snapshot or group_perm.snapshot_permission
    
    # Get group permissions and targets
    group_permissions_map: Dict[int, Dict[str, bool]] = {}  # group_id -> {console, power, iso}
    group_targets_map: Dict[int, Set[str]] = {}  # group_id -> set of target names
    
    if ad_user.groups:
        for group in ad_user.groups:
            group_perm = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            
            if group_perm:
                group_permissions_map[group.id] = {
                    "console": group_perm.console_permission,
                    "power": group_perm.power_permission,
                    "iso": group_perm.iso_permission,
                    "snapshot": group_perm.snapshot_permission,
                }
            
            # Get group's host targets
            group_targets = set()
            for rel in group.host_targets or []:
                if rel.host_target and rel.host_target.name:
                    group_targets.add(rel.host_target.name)
            group_targets_map[group.id] = group_targets
    
    # Process each VM
    vm_permissions_list = []
    for vm in authorized_vms:
        # Extract host targets from VM tags
        vm_targets = HostTargetService._extract_target_names_from_tags(vm.tags or [])
        
        # Determine permissions for this VM
        # If user has direct targets, use only those
        if user_direct_targets:
            # Check if VM's targets intersect with user's direct targets
            if vm_targets.intersection(user_direct_targets):
                # Use user's direct permissions (already determined above)
                console_perm = user_console
                power_perm = user_power
                iso_perm = user_iso
                snapshot_perm = user_snapshot
            else:
                # VM not in user's direct targets, no access
                console_perm = False
                power_perm = False
                iso_perm = False
                snapshot_perm = False
        else:
            # No direct targets, check group targets
            # Use group permissions (already determined above)
            console_perm = user_console
            power_perm = user_power
            iso_perm = user_iso
            snapshot_perm = user_snapshot
            
            # But only if VM's targets intersect with any group's targets
            has_group_target_match = False
            for group in ad_user.groups or []:
                group_targets = group_targets_map.get(group.id, set())
                if vm_targets.intersection(group_targets):
                    has_group_target_match = True
                    break
            
            if not has_group_target_match:
                # VM not in any group's targets, no access
                console_perm = False
                power_perm = False
                iso_perm = False
                snapshot_perm = False
        
        # Get vCenter name (prefer vcenter_name, fallback to environment_name)
        vcenter_name = None
        if vm.vcenter:
            vcenter_name = vm.vcenter.vcenter_name or vm.vcenter.environment_name
        
        vm_permissions_list.append(VMPermissionInfo(
            vm_id=vm.id,
            vm_name=vm.name,
            vcenter_name=vcenter_name,
            host_targets=list(vm_targets),
            console_permission=console_perm,
            power_permission=power_perm,
            iso_permission=iso_perm,
            snapshot_permission=snapshot_perm,
        ))
    
    return UserVMPermissionsResponseWithRole(
        user_role="customer",
        message=None,
        vms=vm_permissions_list,
    )


@router.put("/users/{user_id}/host-targets", response_model=List[str])
async def assign_host_targets_to_user(
    user_id: int,
    request: HostTargetUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Belirli bir AD kullanıcıya host target (tag) ataması yap."""
    from sqlalchemy.orm import joinedload
    
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships for effective target calculation
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target)
    ).filter(ADUser.id == user_id).first()
    
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )

    service = HostTargetService(db)
    
    # Check if user had any host targets before this assignment
    # ad_user.host_targets is None means no assignment was ever made
    had_no_targets = ad_user.host_targets is None or len(ad_user.host_targets) == 0
    
    # 1. ÖNCE DB'E YAZ (DB yazma önceliği - Kural 7)
    logger.info(
        f"Assigning host targets to user {ad_user.username}",
        user_id=ad_user.id,
        username=ad_user.username,
        targets=request.targets,
        had_no_targets=had_no_targets
    )
    
    targets = service.assign_targets_to_user(ad_user.id, request.targets)
    db.commit()  # DB'e yaz

    # 2. SONRA İŞLEME (DB yazma önceliği - Kural 7)
    # Reload user with relationships to get updated state
    db.refresh(ad_user)
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.id == user_id).first()
    
    # 6. Eğer hiçbir hosttarget'a sahip olmayan bir user'a bir host target ataması yapılırsa 
    # default console=True, iso=True, power=False yetkileri verilir.
    # update_user_host_permissions fonksiyonundaki mantığı kullanarak permissions oluştur/güncelle
    # targets değişkeni assign_targets_to_user'dan dönen target name'lerin listesi
    if had_no_targets and request.targets:
        logger.info(
            f"First host target assignment detected for {ad_user.username}, creating/updating default permissions",
            user_id=ad_user.id,
            username=ad_user.username,
            targets=targets
        )
        
        # Get or create permissions (update_user_host_permissions mantığı)
        permissions = db.query(ADUserHostPermissions).filter(
            ADUserHostPermissions.ad_user_id == user_id
        ).first()
        
        if not permissions:
            # Create default permissions: console=True, power=False, iso=False (only console by default)
            permissions = ADUserHostPermissions(
                ad_user_id=user_id,
                console_permission=True,
                power_permission=False,
                iso_permission=False,  # Default: only console
            )
            db.add(permissions)
        else:
            # Ensure console permission is enabled (default for customer users with host targets)
            if not permissions.console_permission:
                permissions.console_permission = True
                permissions.power_permission = False
                permissions.iso_permission = False
        
        db.commit()
        db.refresh(permissions)
        
        logger.info(
            f"Created/updated default user permissions for {ad_user.username} (first host target assignment)",
            user_id=ad_user.id,
            username=ad_user.username,
            console_permission=permissions.console_permission,
            power_permission=permissions.power_permission,
            iso_permission=permissions.iso_permission
        )
        
        # WebSocket bildirimi gönder (update_user_host_permissions ile aynı format)
        await _notify_rbac_change(
            username=ad_user.username,
            event_type="host_permissions_updated",
            data={
                "user_id": ad_user.id,
                "username": ad_user.username,
                "console_permission": permissions.console_permission,
                "power_permission": permissions.power_permission,
                "iso_permission": permissions.iso_permission,
            }
        )

    # Audit log - Detaylı loglama (Kural 8)
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_user_host_targets_assigned",
        resource_type="ad_user_host_target",
        resource_id=str(ad_user.id),
        details={
            "username": ad_user.username,
            "added_targets": request.targets,
            "had_no_targets_before": had_no_targets,
            "targets_count": len(targets),
            "auto_imported_permissions": had_no_targets and targets and ad_user.host_permissions is not None,
        },
    )

    # WebSocket bildirimi gönder - kullanıcıya host target değişikliği olduğunu bildir
    await _notify_rbac_change(
        username=ad_user.username,
        event_type="host_targets_updated",
        data={
            "user_id": ad_user.id,
            "username": ad_user.username,
            "targets": [t.name for t in targets],
        }
    )

    return [t.name for t in targets]


@router.delete("/users/{user_id}/host-targets/{target_name}")
async def remove_host_target_from_user(
    user_id: int,
    target_name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Bir AD kullanıcıdan tek bir host target'ı sil."""
    from sqlalchemy.orm import joinedload
    
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.id == user_id).first()
    
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )

    service = HostTargetService(db)
    
    # 1. ÖNCE DB'E YAZ (DB yazma önceliği - Kural 7)
    logger.info(
        f"Removing host target from user {ad_user.username}",
        user_id=ad_user.id,
        username=ad_user.username,
        target_name=target_name
    )
    
    removed = service.remove_target_from_user(ad_user.id, target_name)
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Host target bulunamadı veya kullanıcıya atanmış değil",
        )

    db.commit()  # DB'e yaz
    
    # 2. SONRA İŞLEME (DB yazma önceliği - Kural 7)
    # Reload user with relationships to check if any targets remain
    db.refresh(ad_user)
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.id == user_id).first()
    
    # 2. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    if not effective_targets:
        # User'ın hiç effective target'ı yok, tüm permissions'ı sıfırla
        user_permissions = ad_user.host_permissions
        if user_permissions:
            # DB'e yaz (önce DB)
            user_permissions.console_permission = False
            user_permissions.power_permission = False
            user_permissions.iso_permission = False
            db.commit()
            db.refresh(user_permissions)
            
            logger.info(
                f"Reset all host permissions for user {ad_user.username} (no targets remaining)",
                user_id=ad_user.id,
                username=ad_user.username
            )
            
            # WebSocket notification
            await _notify_rbac_change(
                username=ad_user.username,
                event_type="host_permissions_updated",
                data={
                    "user_id": ad_user.id,
                    "username": ad_user.username,
                    "console_permission": False,
                    "power_permission": False,
                    "iso_permission": False,
                    "reason": "all_targets_removed",
                }
            )
        else:
            # Create permissions record with all False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
            
            logger.info(
                f"Created permissions record with all False for user {ad_user.username} (no targets)",
                user_id=ad_user.id,
                username=ad_user.username
            )

    # Audit log - Detaylı loglama (Kural 8)
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_user_host_target_removed",
        resource_type="ad_user_host_target",
        resource_id=str(ad_user.id),
        details={
            "username": ad_user.username,
            "removed_target": target_name,
            "remaining_targets_count": len(ad_user.host_targets) if ad_user.host_targets else 0,
            "effective_targets_count": len(effective_targets),
            "permissions_reset": not effective_targets,
        },
    )

    # WebSocket bildirimi gönder
    await _notify_rbac_change(
        username=ad_user.username,
        event_type="host_targets_updated",
        data={
            "user_id": ad_user.id,
            "username": ad_user.username,
            "removed_target": target_name,
        }
    )

    return {"success": True}


@router.put("/groups/{group_id}/host-targets", response_model=List[str])
async def assign_host_targets_to_group(
    group_id: int,
    request: HostTargetUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Belirli bir AD gruba host target (tag) ataması yap."""
    ad_group_repo = ADGroupRepository(db)
    group = ad_group_repo.get_by_id(group_id)
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )

    service = HostTargetService(db)
    
    # 1. ÖNCE DB'E YAZ (DB yazma önceliği - Kural 7)
    logger.info(
        f"Assigning host targets to group {group.get_group_name or 'Unknown'}",
        group_id=group.id,
        group_name=group.get_group_name or "Unknown",
        targets=request.targets,
        member_count=len(group.members) if group.members else 0
    )
    
    targets = service.assign_targets_to_group(group.id, request.targets)
    db.commit()  # DB'e yaz

    # 2. SONRA İŞLEME (DB yazma önceliği - Kural 7)
    # 4. Ancak ve ancak bu user'a ait grupta host target update gerçekleşirse user'ada yansımalıdır.
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    
    # Reload group with members
    db.refresh(group)
    if group.members:
        from sqlalchemy.orm import joinedload
        from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
        
        for member in group.members:
            # Reload member with relationships
            member = db.query(ADUser).options(
                joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
                joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
                joinedload(ADUser.host_permissions)
            ).filter(ADUser.id == member.id).first()
            
            if member:
                # Check if user has direct targets
                user_has_direct_targets = member.host_targets is not None and len(member.host_targets) > 0
                
                # Only update if user has no direct targets (Kural 5)
                if not user_has_direct_targets:
                    # User has no direct targets, group update should reflect
                    effective_targets = service.get_effective_host_targets_for_ad_user(member)
                    
                    # If user has no permissions yet, create from group permissions
                    if not member.host_permissions and effective_targets:
                        group_perm = db.query(ADGroupHostPermissions).filter(
                            ADGroupHostPermissions.ad_group_id == group.id
                        ).first()
                        
                        if group_perm:
                            from app.models.host_permissions import MatchMode
                            user_permissions = ADUserHostPermissions(
                                ad_user_id=member.id,
                                console_permission=group_perm.console_permission,
                                power_permission=group_perm.power_permission,
                                iso_permission=group_perm.iso_permission,
                                user_only=True,
                                match_mode=MatchMode.ANY.value,
                            )
                            db.add(user_permissions)
                            
                            logger.info(
                                f"Created user permissions from group for {member.username}",
                                user_id=member.id,
                                username=member.username,
                                group_id=group.id,
                                group_name=group.group_name
                            )
        
        db.commit()  # Commit user permission updates

    # Audit log - Detaylı loglama (Kural 8)
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_group_host_targets_assigned",
        resource_type="ad_group_host_target",
        resource_id=str(group.id),
        details={
            "group_name": group.get_group_name,
            "added_targets": request.targets,
            "targets_count": len(targets),
            "member_count": len(group.members) if group.members else 0,
        },
    )

    # WebSocket bildirimi gönder - grubun tüm üyelerine bildir
    if group.members:
        for member in group.members:
            await _notify_rbac_change(
                username=member.username,
                event_type="host_targets_updated",
                data={
                    "group_id": group.id,
                    "group_name": group.get_group_name or "Unknown",
                    "targets": [t.name for t in targets],
                }
            )

    return [t.name for t in targets]


@router.delete("/groups/{group_id}/host-targets/{target_name}")
async def remove_host_target_from_group(
    group_id: int,
    target_name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Bir AD gruptan tek bir host target'ı sil."""
    ad_group_repo = ADGroupRepository(db)
    group = ad_group_repo.get_by_id(group_id)
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )

    service = HostTargetService(db)
    removed = service.remove_target_from_group(group.id, target_name)
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Host target bulunamadı veya gruba atanmış değil",
        )

    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_group_host_target_removed",
        resource_type="ad_group_host_target",
        resource_id=str(group.id),
        details={
            "group_name": group.get_group_name,
            "removed_target": target_name,
        },
    )

    # WebSocket bildirimi gönder - grubun tüm üyelerine bildir
    if group.members:
        for member in group.members:
            await _notify_rbac_change(
                username=member.username,
                event_type="host_targets_updated",
                data={
                    "group_id": group.id,
                    "group_name": group.get_group_name,
                    "removed_target": target_name,
                }
    )

    return {"success": True}


@router.post("/groups/sync")
async def sync_ad_groups(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """AD'den grupları senkronize et (Kullanıcı senkronizasyonundan ÖNCE çağrılmalı)"""
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AD konfigürasyonu bulunamadı. Önce AD konfigürasyonu oluşturun.",
        )
    
    result = ad_service.sync_groups(config)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_groups_synced",
        resource_type="ad_groups",
        resource_id=None,
        details={
            "synced_count": result.get("synced_count", 0),
            "updated_count": result.get("updated_count", 0),
            "deleted_count": result.get("deleted_count", 0),
        },
    )
    
    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["message"],
        )
    
    return result


@router.get("/groups", response_model=ADGroupListResponse)
async def get_ad_groups(
    skip: int = Query(0, ge=0),
    limit: int = Query(5, ge=1, le=500),
    search: Optional[str] = Query(None, description="Search in group_name"),
    sort_by: Optional[str] = Query(None, description="Sort by: group_name, group_role, member_count, last_sync_at"),
    sort_order: Optional[str] = Query("asc", description="Sort order: asc or desc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Tüm AD gruplarını getir (sayfalandırma, arama ve sıralama ile)"""
    from app.models.ad_group import ADGroup
    from sqlalchemy import asc, desc, func
    
    # Aktif AD config kontrolü
    ad_service = ADService(db)
    config = ad_service.get_active_config()
    if not config:
        return ADGroupListResponse(
            groups=[],
            total=0,
            page=1,
            page_size=limit,
            total_pages=1,
        )
    
    # Bağlantı testi yap - başarısızsa boş liste döndür (şifre yanlışsa liste gösterilmemeli)
    connection_test = ad_service.test_connection(config)
    if not connection_test.get("success", False):
        # Bağlantı başarısız (şifre yanlış veya başka bir sorun) - boş liste döndür
        return ADGroupListResponse(
            groups=[],
            total=0,
            page=1,
            page_size=limit,
            total_pages=1,
        )
    
    query = db.query(ADGroup)
    
    # Tüm grupları çek (search ve sorting için decrypt edilmiş değerlere ihtiyacımız var)
    all_groups = query.all()
    
    # Search filter - Python tarafında filtreleme (şifrelenmiş alanlar için)
    if search:
        search_term = search.lower()
        filtered_groups = []
        for group in all_groups:
            group_name = group.get_group_name or ""
            if search_term in group_name.lower():
                filtered_groups.append(group)
        all_groups = filtered_groups
    
    # Sorting - Python tarafında sıralama
    if sort_by:
        is_desc = sort_order and sort_order.lower() == "desc"
        if sort_by == "group_name":
            all_groups.sort(key=lambda g: (g.get_group_name or "").lower(), reverse=is_desc)
        elif sort_by == "group_role":
            all_groups.sort(key=lambda g: g.group_role.value, reverse=is_desc)
        elif sort_by == "member_count":
            all_groups.sort(key=lambda g: len(g.members), reverse=is_desc)
        elif sort_by == "last_sync_at":
            all_groups.sort(key=lambda g: g.last_sync_at or datetime.min, reverse=is_desc)
    else:
        # Default sorting by group_name
        all_groups.sort(key=lambda g: (g.get_group_name or "").lower())
    
    # Get total count
    total = len(all_groups)
    
    # Pagination
    groups = all_groups[skip:skip + limit]
    
    result: List[ADGroupResponse] = []
    for group in groups:
        group_host_targets: List[str] = []
        for rel in getattr(group, "host_targets", []) or []:
            host_target = getattr(rel, "host_target", None)
            if host_target and host_target.name:
                group_host_targets.append(host_target.name)

        result.append(
            ADGroupResponse(
                id=group.id,
                group_name=group.get_group_name,
                distinguished_name=group.get_distinguished_name,
                sam_account_name=group.get_sam_account_name,
                group_role=group.group_role.value,
                is_active=group.is_active,
                member_count=len(group.members),
                last_sync_at=group.last_sync_at.isoformat() if group.last_sync_at else None,
                host_targets=group_host_targets,
            )
        )
    
    page = (skip // limit) + 1
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    
    return ADGroupListResponse(
        groups=result,
        total=total,
        page=page,
        page_size=limit,
        total_pages=total_pages,
    )


@router.put("/groups/{group_id}/role", response_model=ADGroupResponse)
async def update_group_role(
    group_id: int,
    request: UpdateGroupRoleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Grup rolünü güncelle ve içindeki tüm kullanıcıların rollerini de güncelle"""
    try:
        role = ADGroupRole(request.role.lower())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Geçersiz rol: {request.role}. Geçerli roller: none, admin, customer",
        )
    
    group_service = ADGroupService(db)
    group = group_service.update_group_role(group_id, role)
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )
    
    # Audit log - Detaylı loglama
    audit_service = AuditService()
    member_usernames = [member.username for member in group.members]
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_group_role_updated",
        resource_type="ad_group",
        resource_id=str(group.id),
        details={
            "group_name": group.get_group_name,
            "old_role": "unknown",
            "new_role": role.value,
            "member_count": len(group.members),
            "affected_users": member_usernames,
        },
    )
    
    # Her bir kullanıcı için de ayrı audit log
    for member in group.members:
        audit_service.log_action(
            db=db,
            user_id=current_user.id,
            action="ad_user_role_updated_via_group",
            resource_type="ad_user",
            resource_id=str(member.id),
            details={
                "username": member.username,
                "group_name": group.get_group_name,
                "group_role": role.value,
                "new_user_role": member.user_role.value,
            },
        )
    
    return ADGroupResponse(
        id=group.id,
        group_name=group.get_group_name,
        distinguished_name=group.get_distinguished_name,
        sam_account_name=group.get_sam_account_name,
        group_role=group.group_role.value,
        is_active=group.is_active,
        member_count=len(group.members),
        last_sync_at=group.last_sync_at.isoformat() if group.last_sync_at else None,
    )


@router.get("/groups/{group_id}/members", response_model=List[ADUserResponse])
async def get_group_members(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Grup üyelerini listele"""
    group_service = ADGroupService(db)
    members = group_service.get_group_members(group_id)
    
    if members is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )
    
    return [
        ADUserResponse(
            id=member.id,
            username=member.username,
            email=member.email,
            display_name=member.display_name,
            user_role=member.user_role.value,
            is_active=member.is_active,
            last_sync_at=member.last_sync_at.isoformat() if member.last_sync_at else None,
        )
        for member in members
    ]


# ============================================================================
# SSO Settings Endpoints
# ============================================================================

class SSOSettingsResponse(BaseModel):
    sso_enabled: bool
    sso_service_principal: Optional[str]
    sso_keytab_path: Optional[str]


class SSOSettingsUpdate(BaseModel):
    sso_enabled: Optional[bool] = None
    sso_service_principal: Optional[str] = None
    sso_keytab_path: Optional[str] = None


@router.get("/sso-settings", response_model=SSOSettingsResponse)
async def get_sso_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """
    Get current SSO settings
    Admin only
    """
    # Get settings from database
    settings = {}
    for key in ['sso_enabled', 'sso_service_principal', 'sso_keytab_path']:
        setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
        if setting:
            settings[key] = setting.get_typed_value()
        else:
            settings[key] = False if key == 'sso_enabled' else None
    
    return SSOSettingsResponse(**settings)


@router.put("/sso-settings", response_model=SSOSettingsResponse)
async def update_sso_settings(
    settings_update: SSOSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """
    Update SSO settings
    Admin only
    """
    updated_settings = {}
    
    # Update each setting
    # exclude_unset=True kullanarak sadece gönderilen değerleri güncelle
    # Bu sayede sadece değiştirilen alanlar güncellenir, diğerleri korunur
    for key, value in settings_update.dict(exclude_unset=True).items():
        setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
        
        if not setting:
            # Create new setting
            setting = IAMSettings(
                key=key,
                description=f"SSO configuration: {key}"
            )
            db.add(setting)
        
        setting.set_typed_value(value)
        updated_settings[key] = value
    
    # After updating settings, check if SSO is disabled and clear related fields
    sso_enabled_setting = db.query(IAMSettings).filter(IAMSettings.key == "sso_enabled").first()
    sso_enabled = sso_enabled_setting.get_typed_value() if sso_enabled_setting else False
    
    if not sso_enabled:
        # Clear Service Principal and Keytab Path when SSO is disabled
        for key_to_clear in ['sso_service_principal', 'sso_keytab_path']:
            setting_to_clear = db.query(IAMSettings).filter(IAMSettings.key == key_to_clear).first()
            if setting_to_clear:
                setting_to_clear.set_typed_value(None)
                updated_settings[key_to_clear] = None
    
    db.commit()
    # Refresh all updated settings to ensure changes are persisted
    for key in updated_settings.keys():
        setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
        if setting:
            db.refresh(setting)
    
    # Log audit
    audit_service = AuditService()
    try:
        audit_service.log_action(
            db=db,
            user_id=current_user.id,
            action="update_sso_settings",
            resource_type="iam_settings",
            details=updated_settings,
        )
    except Exception as e:
        logger.warning(f"Audit log failed: {e}")
    
    # Send WebSocket notification to reload SSO middleware
    try:
        await connection_manager.broadcast_admin({
            "type": "sso_settings_updated",
            "data": updated_settings
        })
    except Exception as e:
        logger.warning(f"WebSocket broadcast failed: {e}")
    
    logger.info(f"SSO settings updated by {current_user.username}: {updated_settings}")
    
    # Get all settings for response
    all_settings = {}
    for key in ['sso_enabled', 'sso_service_principal', 'sso_keytab_path']:
        setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
        if setting:
            all_settings[key] = setting.get_typed_value()
        else:
            all_settings[key] = False if key == 'sso_enabled' else None
    
    return SSOSettingsResponse(**all_settings)


# ============================================================================
# Host Permissions Endpoints
# ============================================================================

class HostPermissionsResponse(BaseModel):
    console_permission: bool
    power_permission: bool
    iso_permission: bool
    snapshot_permission: bool


class HostPermissionsUpdate(BaseModel):
    console_permission: bool
    power_permission: bool
    iso_permission: bool
    snapshot_permission: bool


@router.get("/users/{user_id}/host-permissions", response_model=HostPermissionsResponse)
async def get_user_host_permissions(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host permissions for a specific AD user"""
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.id == user_id).first()
    
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )
    
    service = HostTargetService(db)
    
    # ÖNCE: User'ın direct target'ı var mı kontrol et
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        permissions = ad_user.host_permissions
        if not permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            permissions = ADUserHostPermissions(
                ad_user_id=user_id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(permissions)
            db.commit()
            db.refresh(permissions)
        
        return HostPermissionsResponse(
            console_permission=permissions.console_permission,
            power_permission=permissions.power_permission,
            iso_permission=permissions.iso_permission,
            snapshot_permission=permissions.snapshot_permission,
        )
    # User has no direct targets, check effective targets (group targets)
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    # 2. Bu user için host functionların hepsi sıfırlanarak disabled olmalıdır.
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        # DB'e yaz (önce DB - Kural 7)
        permissions = ad_user.host_permissions
        if not permissions:
            from app.models.host_permissions import MatchMode
            permissions = ADUserHostPermissions(
                ad_user_id=user_id,
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(permissions)
            db.commit()
            db.refresh(permissions)
        else:
            # Update existing permissions to False if not already
            if permissions.console_permission or permissions.power_permission or permissions.iso_permission:
                permissions.console_permission = False
                permissions.power_permission = False
                permissions.iso_permission = False
                db.commit()
                db.refresh(permissions)
        
        logger.info(
            f"User {ad_user.username} has no effective targets, returning all False permissions",
            user_id=ad_user.id,
            username=ad_user.username
        )
        
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets from groups, use group permissions (Kural 5)
    console_permission = False
    power_permission = False
    iso_permission = False
    
    if ad_user.groups:
        for group in ad_user.groups:
            group_perm = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            if group_perm:
                console_permission = console_permission or group_perm.console_permission
                power_permission = power_permission or group_perm.power_permission
                iso_permission = iso_permission or group_perm.iso_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )


@router.get("/current-user/host-permissions", response_model=HostPermissionsResponse)
async def get_current_user_host_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get host permissions for the current logged-in user (combines user and group permissions)"""
    from app.models.ad_user import ADUser
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    # Check if user is local or AD
    from app.services.user_service import UserService
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    logger.info(f"[ENDPOINT] get_current_user_host_permissions called for user: {current_user.username} (id: {current_user.id}, type: {current_user.user_type.value})")
    
    if current_user.user_type == UserType.LOCAL:
        # Local user - get permissions from UserService
        logger.info(f"Getting host permissions for local user: {current_user.username} (id: {current_user.id})")
        user_service = UserService(db)
        user_permissions = user_service.get_user_host_permissions(current_user.id)
        logger.info(f"Retrieved permissions from UserService: {user_permissions}")
        
        # Check if user has any host targets
        user_targets = user_service.get_user_host_targets(current_user.id)
        logger.info(f"User host targets: {user_targets}")
        if not user_targets:
            # No host targets, return all false
            logger.warning(f"User {current_user.username} has no host targets, returning all False permissions")
            return HostPermissionsResponse(
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                snapshot_permission=False,
            )
        
        # Return local user permissions
        response = HostPermissionsResponse(
            console_permission=user_permissions.get("console_permission", True),
            power_permission=user_permissions.get("power_permission", False),
            iso_permission=user_permissions.get("iso_permission", False),
            snapshot_permission=user_permissions.get("snapshot_permission", False),
        )
        logger.info(f"Returning permissions for user {current_user.username}: console={response.console_permission}, power={response.power_permission}, iso={response.iso_permission}")
        return response
    
    # AD user - existing logic
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.username == current_user.username).first()
    
    if not ad_user:
        # Not an AD user, return default permissions (all false for non-AD users)
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    service = HostTargetService(db)
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets, check if user has direct permissions
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        user_permissions = ad_user.host_permissions
        if not user_permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
        
        return HostPermissionsResponse(
            console_permission=user_permissions.console_permission,
            power_permission=user_permissions.power_permission,
            iso_permission=user_permissions.iso_permission,
            snapshot_permission=user_permissions.snapshot_permission,
        )
    else:
        # User has no direct targets, use group permissions (Kural 5)
        console_permission = False
        power_permission = False
        iso_permission = False
        snapshot_permission = False
        
    if ad_user.groups:
        for group in ad_user.groups:
            group_permissions = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            
            if group_permissions:
                # OR logic: if group has permission, user has it
                console_permission = console_permission or group_permissions.console_permission
                power_permission = power_permission or group_permissions.power_permission
                iso_permission = iso_permission or group_permissions.iso_permission
                snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )


@router.put("/users/{user_id}/host-permissions", response_model=HostPermissionsResponse)
async def update_user_host_permissions(
    user_id: int,
    request: HostPermissionsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Update host permissions for a specific AD user"""
    ad_user_repo = ADUserRepository(db)
    ad_user = ad_user_repo.get_by_id(user_id)
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )
    
    # Get or create permissions
    permissions = db.query(ADUserHostPermissions).filter(
        ADUserHostPermissions.ad_user_id == user_id
    ).first()
    
    # Get old permissions before update for audit log
    old_permissions = {}
    if permissions:
        old_permissions = {
            "console_permission": permissions.console_permission,
            "power_permission": permissions.power_permission,
            "iso_permission": permissions.iso_permission,
            "snapshot_permission": permissions.snapshot_permission,
        }
    
    if not permissions:
        permissions = ADUserHostPermissions(
            ad_user_id=user_id,
            console_permission=request.console_permission,
            power_permission=request.power_permission,
            iso_permission=request.iso_permission,
            snapshot_permission=request.snapshot_permission,
        )
        db.add(permissions)
    else:
        permissions.console_permission = request.console_permission
        permissions.power_permission = request.power_permission
        permissions.iso_permission = request.iso_permission
        permissions.snapshot_permission = request.snapshot_permission
    
    db.commit()
    db.refresh(permissions)
    
    # Audit log - Detaylı loglama
    audit_service = AuditService()
    permission_changes = []
    if old_permissions:
        # Check what changed
        if old_permissions.get("console_permission") != request.console_permission:
            permission_changes.append(f"Console yetkisi: {'verildi' if request.console_permission else 'kaldırıldı'}")
        if old_permissions.get("power_permission") != request.power_permission:
            permission_changes.append(f"Power yetkisi: {'verildi' if request.power_permission else 'kaldırıldı'}")
        if old_permissions.get("iso_permission") != request.iso_permission:
            permission_changes.append(f"ISO yetkisi: {'verildi' if request.iso_permission else 'kaldırıldı'}")
        if old_permissions.get("snapshot_permission") != request.snapshot_permission:
            permission_changes.append(f"Snapshot yetkisi: {'verildi' if request.snapshot_permission else 'kaldırıldı'}")
    else:
        permission_changes.append("İlk yetki tanımlaması yapıldı")
        if request.console_permission:
            permission_changes.append("Console yetkisi: verildi")
        if request.power_permission:
            permission_changes.append("Power yetkisi: verildi")
        if request.iso_permission:
            permission_changes.append("ISO yetkisi: verildi")
        if request.snapshot_permission:
            permission_changes.append("Snapshot yetkisi: verildi")
    
    audit_message = f"Admin tarafında '{ad_user.username}' kullanıcısına host function yetkileri tanımlandı. " + "; ".join(permission_changes)
    
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_user_host_permissions_updated",
        resource_type="ad_user_host_permissions",
        resource_id=str(ad_user.id),
        details={
            "username": ad_user.username,
            "old_permissions": old_permissions,
            "new_permissions": {
                "console_permission": request.console_permission,
                "power_permission": request.power_permission,
                "iso_permission": request.iso_permission,
                "snapshot_permission": request.snapshot_permission,
            },
            "permission_changes": permission_changes,
            "audit_message": audit_message,
        },
    )
    
    # WebSocket bildirimi gönder
    await _notify_rbac_change(
        username=ad_user.username,
        event_type="host_permissions_updated",
        data={
            "user_id": ad_user.id,
            "username": ad_user.username,
            "console_permission": request.console_permission,
            "power_permission": request.power_permission,
            "iso_permission": request.iso_permission,
            "snapshot_permission": request.snapshot_permission,
        }
    )
    
    return HostPermissionsResponse(
        console_permission=permissions.console_permission,
        power_permission=permissions.power_permission,
        iso_permission=permissions.iso_permission,
        snapshot_permission=permissions.snapshot_permission,
    )


@router.get("/groups/{group_id}/host-permissions", response_model=HostPermissionsResponse)
async def get_group_host_permissions(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host permissions for a specific AD group"""
    ad_group_repo = ADGroupRepository(db)
    group = ad_group_repo.get_by_id(group_id)
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )
    
    # Get or create permissions
    permissions = db.query(ADGroupHostPermissions).filter(
        ADGroupHostPermissions.ad_group_id == group_id
    ).first()
    
    if not permissions:
        # Create default permissions
        permissions = ADGroupHostPermissions(
            ad_group_id=group_id,
            console_permission=True,
            power_permission=False,
            iso_permission=False,
        )
        db.add(permissions)
        db.commit()
        db.refresh(permissions)
    
    return HostPermissionsResponse(
        console_permission=permissions.console_permission,
        power_permission=permissions.power_permission,
        iso_permission=permissions.iso_permission,
    )


@router.get("/current-user/host-permissions", response_model=HostPermissionsResponse)
async def get_current_user_host_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get host permissions for the current logged-in user (combines user and group permissions)"""
    from app.models.ad_user import ADUser
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    # Check if user is local or AD
    from app.services.user_service import UserService
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    logger.info(f"[ENDPOINT] get_current_user_host_permissions called for user: {current_user.username} (id: {current_user.id}, type: {current_user.user_type.value})")
    
    if current_user.user_type == UserType.LOCAL:
        # Local user - get permissions from UserService
        logger.info(f"Getting host permissions for local user: {current_user.username} (id: {current_user.id})")
        user_service = UserService(db)
        user_permissions = user_service.get_user_host_permissions(current_user.id)
        logger.info(f"Retrieved permissions from UserService: {user_permissions}")
        
        # Check if user has any host targets
        user_targets = user_service.get_user_host_targets(current_user.id)
        logger.info(f"User host targets: {user_targets}")
        if not user_targets:
            # No host targets, return all false
            logger.warning(f"User {current_user.username} has no host targets, returning all False permissions")
            return HostPermissionsResponse(
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                snapshot_permission=False,
            )
        
        # Return local user permissions
        response = HostPermissionsResponse(
            console_permission=user_permissions.get("console_permission", True),
            power_permission=user_permissions.get("power_permission", False),
            iso_permission=user_permissions.get("iso_permission", False),
            snapshot_permission=user_permissions.get("snapshot_permission", False),
        )
        logger.info(f"Returning permissions for user {current_user.username}: console={response.console_permission}, power={response.power_permission}, iso={response.iso_permission}")
        return response
    
    # AD user - existing logic
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.username == current_user.username).first()
    
    if not ad_user:
        # Not an AD user, return default permissions (all false for non-AD users)
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    service = HostTargetService(db)
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets, check if user has direct permissions
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        user_permissions = ad_user.host_permissions
        if not user_permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
        
        return HostPermissionsResponse(
            console_permission=user_permissions.console_permission,
            power_permission=user_permissions.power_permission,
            iso_permission=user_permissions.iso_permission,
            snapshot_permission=user_permissions.snapshot_permission,
        )
    else:
        # User has no direct targets, use group permissions (Kural 5)
        console_permission = False
        power_permission = False
        iso_permission = False
        snapshot_permission = False
        
    if ad_user.groups:
        for group in ad_user.groups:
            group_permissions = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            
            if group_permissions:
                # OR logic: if group has permission, user has it
                console_permission = console_permission or group_permissions.console_permission
                power_permission = power_permission or group_permissions.power_permission
                iso_permission = iso_permission or group_permissions.iso_permission
                snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )


@router.put("/groups/{group_id}/host-permissions", response_model=HostPermissionsResponse)
async def update_group_host_permissions(
    group_id: int,
    request: HostPermissionsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Update host permissions for a specific AD group"""
    ad_group_repo = ADGroupRepository(db)
    group = ad_group_repo.get_by_id(group_id)
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )
    
    # Get or create permissions
    permissions = db.query(ADGroupHostPermissions).filter(
        ADGroupHostPermissions.ad_group_id == group_id
    ).first()
    
    # Get old permissions before update for audit log
    old_permissions = {}
    if permissions:
        old_permissions = {
            "console_permission": permissions.console_permission,
            "power_permission": permissions.power_permission,
            "iso_permission": permissions.iso_permission,
            "snapshot_permission": permissions.snapshot_permission,
        }
    
    if not permissions:
        permissions = ADGroupHostPermissions(
            ad_group_id=group_id,
            console_permission=request.console_permission,
            power_permission=request.power_permission,
            iso_permission=request.iso_permission,
        )
        db.add(permissions)
    else:
        permissions.console_permission = request.console_permission
        permissions.power_permission = request.power_permission
        permissions.iso_permission = request.iso_permission
        permissions.snapshot_permission = request.snapshot_permission
    
    db.commit()
    db.refresh(permissions)
    
    # Audit log - Detaylı loglama
    audit_service = AuditService()
    permission_changes = []
    if old_permissions:
        # Check what changed
        if old_permissions.get("console_permission") != request.console_permission:
            permission_changes.append(f"Console yetkisi: {'verildi' if request.console_permission else 'kaldırıldı'}")
        if old_permissions.get("power_permission") != request.power_permission:
            permission_changes.append(f"Power yetkisi: {'verildi' if request.power_permission else 'kaldırıldı'}")
        if old_permissions.get("iso_permission") != request.iso_permission:
            permission_changes.append(f"ISO yetkisi: {'verildi' if request.iso_permission else 'kaldırıldı'}")
        if old_permissions.get("snapshot_permission") != request.snapshot_permission:
            permission_changes.append(f"Snapshot yetkisi: {'verildi' if request.snapshot_permission else 'kaldırıldı'}")
    else:
        permission_changes.append("İlk yetki tanımlaması yapıldı")
        if request.console_permission:
            permission_changes.append("Console yetkisi: verildi")
        if request.power_permission:
            permission_changes.append("Power yetkisi: verildi")
        if request.iso_permission:
            permission_changes.append("ISO yetkisi: verildi")
        if request.snapshot_permission:
            permission_changes.append("Snapshot yetkisi: verildi")
    
    group_name = group.get_group_name or "Unknown"
    audit_message = f"Admin tarafında '{group_name}' grubuna host function yetkileri tanımlandı. " + "; ".join(permission_changes)
    
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_group_host_permissions_updated",
        resource_type="ad_group_host_permissions",
        resource_id=str(group.id),
        details={
            "group_name": group.get_group_name,
            "old_permissions": old_permissions,
            "new_permissions": {
                "console_permission": request.console_permission,
                "power_permission": request.power_permission,
                "iso_permission": request.iso_permission,
                "snapshot_permission": request.snapshot_permission,
            },
            "permission_changes": permission_changes,
            "audit_message": audit_message,
        },
    )
    
    # WebSocket bildirimi gönder - grubun tüm üyelerine bildir
    if group.members:
        for member in group.members:
            await _notify_rbac_change(
                username=member.username,
                event_type="host_permissions_updated",
                data={
                    "group_id": group.id,
                    "group_name": group.get_group_name,
                    "console_permission": request.console_permission,
                    "power_permission": request.power_permission,
                    "iso_permission": request.iso_permission,
                }
            )
    
    return HostPermissionsResponse(
        console_permission=permissions.console_permission,
        power_permission=permissions.power_permission,
        iso_permission=permissions.iso_permission,
    )


@router.get("/current-user/host-permissions", response_model=HostPermissionsResponse)
async def get_current_user_host_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get host permissions for the current logged-in user (combines user and group permissions)"""
    from app.models.ad_user import ADUser
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    # Check if user is local or AD
    from app.services.user_service import UserService
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    logger.info(f"[ENDPOINT] get_current_user_host_permissions called for user: {current_user.username} (id: {current_user.id}, type: {current_user.user_type.value})")
    
    if current_user.user_type == UserType.LOCAL:
        # Local user - get permissions from UserService
        logger.info(f"Getting host permissions for local user: {current_user.username} (id: {current_user.id})")
        user_service = UserService(db)
        user_permissions = user_service.get_user_host_permissions(current_user.id)
        logger.info(f"Retrieved permissions from UserService: {user_permissions}")
        
        # Check if user has any host targets
        user_targets = user_service.get_user_host_targets(current_user.id)
        logger.info(f"User host targets: {user_targets}")
        if not user_targets:
            # No host targets, return all false
            logger.warning(f"User {current_user.username} has no host targets, returning all False permissions")
            return HostPermissionsResponse(
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                snapshot_permission=False,
            )
        
        # Return local user permissions
        response = HostPermissionsResponse(
            console_permission=user_permissions.get("console_permission", True),
            power_permission=user_permissions.get("power_permission", False),
            iso_permission=user_permissions.get("iso_permission", False),
            snapshot_permission=user_permissions.get("snapshot_permission", False),
        )
        logger.info(f"Returning permissions for user {current_user.username}: console={response.console_permission}, power={response.power_permission}, iso={response.iso_permission}")
        return response
    
    # AD user - existing logic
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.username == current_user.username).first()
    
    if not ad_user:
        # Not an AD user, return default permissions (all false for non-AD users)
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    service = HostTargetService(db)
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets, check if user has direct permissions
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        user_permissions = ad_user.host_permissions
        if not user_permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
        
        return HostPermissionsResponse(
            console_permission=user_permissions.console_permission,
            power_permission=user_permissions.power_permission,
            iso_permission=user_permissions.iso_permission,
            snapshot_permission=user_permissions.snapshot_permission,
        )
    else:
        # User has no direct targets, use group permissions (Kural 5)
        console_permission = False
        power_permission = False
        iso_permission = False
        snapshot_permission = False
        
    if ad_user.groups:
        for group in ad_user.groups:
            group_permissions = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            
            if group_permissions:
                # OR logic: if group has permission, user has it
                console_permission = console_permission or group_permissions.console_permission
                power_permission = power_permission or group_permissions.power_permission
                iso_permission = iso_permission or group_permissions.iso_permission
                snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )


# ============================================================================
# Host Permissions Endpoints
# ============================================================================

class HostPermissionsResponse(BaseModel):
    console_permission: bool
    power_permission: bool
    iso_permission: bool
    snapshot_permission: bool


class HostPermissionsUpdate(BaseModel):
    console_permission: bool
    power_permission: bool
    iso_permission: bool
    snapshot_permission: bool


@router.get("/users/{user_id}/host-permissions", response_model=HostPermissionsResponse)
async def get_user_host_permissions(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host permissions for a specific AD user"""
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.id == user_id).first()
    
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )
    
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    # 2. Bu user için host functionların hepsi sıfırlanarak disabled olmalıdır.
    service = HostTargetService(db)
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        # DB'e yaz (önce DB - Kural 7)
        permissions = ad_user.host_permissions
        if not permissions:
            from app.models.host_permissions import MatchMode
            permissions = ADUserHostPermissions(
                ad_user_id=user_id,
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(permissions)
            db.commit()
            db.refresh(permissions)
        else:
            # Update existing permissions to False if not already
            if permissions.console_permission or permissions.power_permission or permissions.iso_permission:
                permissions.console_permission = False
                permissions.power_permission = False
                permissions.iso_permission = False
                db.commit()
                db.refresh(permissions)
        
        logger.info(
            f"User {ad_user.username} has no effective targets, returning all False permissions",
            user_id=ad_user.id,
            username=ad_user.username
        )
        
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets, check if user has direct permissions
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        permissions = ad_user.host_permissions
        if not permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            permissions = ADUserHostPermissions(
                ad_user_id=user_id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(permissions)
            db.commit()
            db.refresh(permissions)
        
        return HostPermissionsResponse(
            console_permission=permissions.console_permission,
            power_permission=permissions.power_permission,
            iso_permission=permissions.iso_permission,
            snapshot_permission=permissions.snapshot_permission,
        )
    # User has no direct targets, check effective targets (group targets)
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    # 2. Bu user için host functionların hepsi sıfırlanarak disabled olmalıdır.
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        # DB'e yaz (önce DB - Kural 7)
        permissions = ad_user.host_permissions
        if not permissions:
            from app.models.host_permissions import MatchMode
            permissions = ADUserHostPermissions(
                ad_user_id=user_id,
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(permissions)
            db.commit()
            db.refresh(permissions)
        else:
            # Update existing permissions to False if not already
            if permissions.console_permission or permissions.power_permission or permissions.iso_permission:
                permissions.console_permission = False
                permissions.power_permission = False
                permissions.iso_permission = False
                db.commit()
                db.refresh(permissions)
        
        logger.info(
            f"User {ad_user.username} has no effective targets, returning all False permissions",
            user_id=ad_user.id,
            username=ad_user.username
        )
        
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets from groups, use group permissions (Kural 5)
    console_permission = False
    power_permission = False
    iso_permission = False
    
    if ad_user.groups:
        for group in ad_user.groups:
            group_perm = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            if group_perm:
                console_permission = console_permission or group_perm.console_permission
                power_permission = power_permission or group_perm.power_permission
                iso_permission = iso_permission or group_perm.iso_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )


@router.get("/current-user/host-permissions", response_model=HostPermissionsResponse)
async def get_current_user_host_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get host permissions for the current logged-in user (combines user and group permissions)"""
    from app.models.ad_user import ADUser
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    # Check if user is local or AD
    from app.services.user_service import UserService
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    logger.info(f"[ENDPOINT] get_current_user_host_permissions called for user: {current_user.username} (id: {current_user.id}, type: {current_user.user_type.value})")
    
    if current_user.user_type == UserType.LOCAL:
        # Local user - get permissions from UserService
        logger.info(f"Getting host permissions for local user: {current_user.username} (id: {current_user.id})")
        user_service = UserService(db)
        user_permissions = user_service.get_user_host_permissions(current_user.id)
        logger.info(f"Retrieved permissions from UserService: {user_permissions}")
        
        # Check if user has any host targets
        user_targets = user_service.get_user_host_targets(current_user.id)
        logger.info(f"User host targets: {user_targets}")
        if not user_targets:
            # No host targets, return all false
            logger.warning(f"User {current_user.username} has no host targets, returning all False permissions")
            return HostPermissionsResponse(
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                snapshot_permission=False,
            )
        
        # Return local user permissions
        response = HostPermissionsResponse(
            console_permission=user_permissions.get("console_permission", True),
            power_permission=user_permissions.get("power_permission", False),
            iso_permission=user_permissions.get("iso_permission", False),
            snapshot_permission=user_permissions.get("snapshot_permission", False),
        )
        logger.info(f"Returning permissions for user {current_user.username}: console={response.console_permission}, power={response.power_permission}, iso={response.iso_permission}")
        return response
    
    # AD user - existing logic
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.username == current_user.username).first()
    
    if not ad_user:
        # Not an AD user, return default permissions (all false for non-AD users)
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    service = HostTargetService(db)
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets, check if user has direct permissions
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        user_permissions = ad_user.host_permissions
        if not user_permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
        
        return HostPermissionsResponse(
            console_permission=user_permissions.console_permission,
            power_permission=user_permissions.power_permission,
            iso_permission=user_permissions.iso_permission,
            snapshot_permission=user_permissions.snapshot_permission,
        )
    else:
        # User has no direct targets, use group permissions (Kural 5)
        console_permission = False
        power_permission = False
        iso_permission = False
        snapshot_permission = False
        
    if ad_user.groups:
        for group in ad_user.groups:
            group_permissions = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            
            if group_permissions:
                # OR logic: if group has permission, user has it
                console_permission = console_permission or group_permissions.console_permission
                power_permission = power_permission or group_permissions.power_permission
                iso_permission = iso_permission or group_permissions.iso_permission
                snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )


@router.put("/users/{user_id}/host-permissions", response_model=HostPermissionsResponse)
async def update_user_host_permissions(
    user_id: int,
    request: HostPermissionsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Update host permissions for a specific AD user"""
    ad_user_repo = ADUserRepository(db)
    ad_user = ad_user_repo.get_by_id(user_id)
    if not ad_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kullanıcı bulunamadı",
        )
    
    # Get or create permissions
    permissions = db.query(ADUserHostPermissions).filter(
        ADUserHostPermissions.ad_user_id == user_id
    ).first()
    
    # Get old permissions before update for audit log
    old_permissions = {}
    if permissions:
        old_permissions = {
            "console_permission": permissions.console_permission,
            "power_permission": permissions.power_permission,
            "iso_permission": permissions.iso_permission,
            "snapshot_permission": permissions.snapshot_permission,
        }
    
    if not permissions:
        permissions = ADUserHostPermissions(
            ad_user_id=user_id,
            console_permission=request.console_permission,
            power_permission=request.power_permission,
            iso_permission=request.iso_permission,
            snapshot_permission=request.snapshot_permission,
        )
        db.add(permissions)
    else:
        permissions.console_permission = request.console_permission
        permissions.power_permission = request.power_permission
        permissions.iso_permission = request.iso_permission
        permissions.snapshot_permission = request.snapshot_permission
    
    db.commit()
    db.refresh(permissions)
    
    # Audit log - Detaylı loglama
    audit_service = AuditService()
    permission_changes = []
    if old_permissions:
        # Check what changed
        if old_permissions.get("console_permission") != request.console_permission:
            permission_changes.append(f"Console yetkisi: {'verildi' if request.console_permission else 'kaldırıldı'}")
        if old_permissions.get("power_permission") != request.power_permission:
            permission_changes.append(f"Power yetkisi: {'verildi' if request.power_permission else 'kaldırıldı'}")
        if old_permissions.get("iso_permission") != request.iso_permission:
            permission_changes.append(f"ISO yetkisi: {'verildi' if request.iso_permission else 'kaldırıldı'}")
        if old_permissions.get("snapshot_permission") != request.snapshot_permission:
            permission_changes.append(f"Snapshot yetkisi: {'verildi' if request.snapshot_permission else 'kaldırıldı'}")
    else:
        permission_changes.append("İlk yetki tanımlaması yapıldı")
        if request.console_permission:
            permission_changes.append("Console yetkisi: verildi")
        if request.power_permission:
            permission_changes.append("Power yetkisi: verildi")
        if request.iso_permission:
            permission_changes.append("ISO yetkisi: verildi")
        if request.snapshot_permission:
            permission_changes.append("Snapshot yetkisi: verildi")
    
    audit_message = f"Admin tarafında '{ad_user.username}' kullanıcısına host function yetkileri tanımlandı. " + "; ".join(permission_changes)
    
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_user_host_permissions_updated",
        resource_type="ad_user_host_permissions",
        resource_id=str(ad_user.id),
        details={
            "username": ad_user.username,
            "old_permissions": old_permissions,
            "new_permissions": {
                "console_permission": request.console_permission,
                "power_permission": request.power_permission,
                "iso_permission": request.iso_permission,
                "snapshot_permission": request.snapshot_permission,
            },
            "permission_changes": permission_changes,
            "audit_message": audit_message,
        },
    )
    
    # WebSocket bildirimi gönder
    await _notify_rbac_change(
        username=ad_user.username,
        event_type="host_permissions_updated",
        data={
            "user_id": ad_user.id,
            "username": ad_user.username,
            "console_permission": request.console_permission,
            "power_permission": request.power_permission,
            "iso_permission": request.iso_permission,
            "snapshot_permission": request.snapshot_permission,
        }
    )
    
    return HostPermissionsResponse(
        console_permission=permissions.console_permission,
        power_permission=permissions.power_permission,
        iso_permission=permissions.iso_permission,
        snapshot_permission=permissions.snapshot_permission,
    )


@router.get("/groups/{group_id}/host-permissions", response_model=HostPermissionsResponse)
async def get_group_host_permissions(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Get host permissions for a specific AD group"""
    ad_group_repo = ADGroupRepository(db)
    group = ad_group_repo.get_by_id(group_id)
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )
    
    # Get or create permissions
    permissions = db.query(ADGroupHostPermissions).filter(
        ADGroupHostPermissions.ad_group_id == group_id
    ).first()
    
    if not permissions:
        # Create default permissions
        permissions = ADGroupHostPermissions(
            ad_group_id=group_id,
            console_permission=True,
            power_permission=False,
            iso_permission=False,
        )
        db.add(permissions)
        db.commit()
        db.refresh(permissions)
    
    return HostPermissionsResponse(
        console_permission=permissions.console_permission,
        power_permission=permissions.power_permission,
        iso_permission=permissions.iso_permission,
    )


@router.get("/current-user/host-permissions", response_model=HostPermissionsResponse)
async def get_current_user_host_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get host permissions for the current logged-in user (combines user and group permissions)"""
    from app.models.ad_user import ADUser
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    # Check if user is local or AD
    from app.services.user_service import UserService
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    logger.info(f"[ENDPOINT] get_current_user_host_permissions called for user: {current_user.username} (id: {current_user.id}, type: {current_user.user_type.value})")
    
    if current_user.user_type == UserType.LOCAL:
        # Local user - get permissions from UserService
        logger.info(f"Getting host permissions for local user: {current_user.username} (id: {current_user.id})")
        user_service = UserService(db)
        user_permissions = user_service.get_user_host_permissions(current_user.id)
        logger.info(f"Retrieved permissions from UserService: {user_permissions}")
        
        # Check if user has any host targets
        user_targets = user_service.get_user_host_targets(current_user.id)
        logger.info(f"User host targets: {user_targets}")
        if not user_targets:
            # No host targets, return all false
            logger.warning(f"User {current_user.username} has no host targets, returning all False permissions")
            return HostPermissionsResponse(
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                snapshot_permission=False,
            )
        
        # Return local user permissions
        response = HostPermissionsResponse(
            console_permission=user_permissions.get("console_permission", True),
            power_permission=user_permissions.get("power_permission", False),
            iso_permission=user_permissions.get("iso_permission", False),
            snapshot_permission=user_permissions.get("snapshot_permission", False),
        )
        logger.info(f"Returning permissions for user {current_user.username}: console={response.console_permission}, power={response.power_permission}, iso={response.iso_permission}")
        return response
    
    # AD user - existing logic
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.username == current_user.username).first()
    
    if not ad_user:
        # Not an AD user, return default permissions (all false for non-AD users)
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    service = HostTargetService(db)
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets, check if user has direct permissions
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        user_permissions = ad_user.host_permissions
        if not user_permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
        
        return HostPermissionsResponse(
            console_permission=user_permissions.console_permission,
            power_permission=user_permissions.power_permission,
            iso_permission=user_permissions.iso_permission,
            snapshot_permission=user_permissions.snapshot_permission,
        )
    else:
        # User has no direct targets, use group permissions (Kural 5)
        console_permission = False
        power_permission = False
        iso_permission = False
        snapshot_permission = False
        
    if ad_user.groups:
        for group in ad_user.groups:
            group_permissions = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            
            if group_permissions:
                # OR logic: if group has permission, user has it
                console_permission = console_permission or group_permissions.console_permission
                power_permission = power_permission or group_permissions.power_permission
                iso_permission = iso_permission or group_permissions.iso_permission
                snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )


@router.put("/groups/{group_id}/host-permissions", response_model=HostPermissionsResponse)
async def update_group_host_permissions(
    group_id: int,
    request: HostPermissionsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Update host permissions for a specific AD group"""
    ad_group_repo = ADGroupRepository(db)
    group = ad_group_repo.get_by_id(group_id)
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grup bulunamadı",
        )
    
    # Get or create permissions
    permissions = db.query(ADGroupHostPermissions).filter(
        ADGroupHostPermissions.ad_group_id == group_id
    ).first()
    
    # Get old permissions before update for audit log
    old_permissions = {}
    if permissions:
        old_permissions = {
            "console_permission": permissions.console_permission,
            "power_permission": permissions.power_permission,
            "iso_permission": permissions.iso_permission,
            "snapshot_permission": permissions.snapshot_permission,
        }
    
    if not permissions:
        permissions = ADGroupHostPermissions(
            ad_group_id=group_id,
            console_permission=request.console_permission,
            power_permission=request.power_permission,
            iso_permission=request.iso_permission,
        )
        db.add(permissions)
    else:
        permissions.console_permission = request.console_permission
        permissions.power_permission = request.power_permission
        permissions.iso_permission = request.iso_permission
        permissions.snapshot_permission = request.snapshot_permission
    
    db.commit()
    db.refresh(permissions)
    
    # Audit log - Detaylı loglama
    audit_service = AuditService()
    permission_changes = []
    if old_permissions:
        # Check what changed
        if old_permissions.get("console_permission") != request.console_permission:
            permission_changes.append(f"Console yetkisi: {'verildi' if request.console_permission else 'kaldırıldı'}")
        if old_permissions.get("power_permission") != request.power_permission:
            permission_changes.append(f"Power yetkisi: {'verildi' if request.power_permission else 'kaldırıldı'}")
        if old_permissions.get("iso_permission") != request.iso_permission:
            permission_changes.append(f"ISO yetkisi: {'verildi' if request.iso_permission else 'kaldırıldı'}")
        if old_permissions.get("snapshot_permission") != request.snapshot_permission:
            permission_changes.append(f"Snapshot yetkisi: {'verildi' if request.snapshot_permission else 'kaldırıldı'}")
    else:
        permission_changes.append("İlk yetki tanımlaması yapıldı")
        if request.console_permission:
            permission_changes.append("Console yetkisi: verildi")
        if request.power_permission:
            permission_changes.append("Power yetkisi: verildi")
        if request.iso_permission:
            permission_changes.append("ISO yetkisi: verildi")
        if request.snapshot_permission:
            permission_changes.append("Snapshot yetkisi: verildi")
    
    group_name = group.get_group_name or "Unknown"
    audit_message = f"Admin tarafında '{group_name}' grubuna host function yetkileri tanımlandı. " + "; ".join(permission_changes)
    
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="ad_group_host_permissions_updated",
        resource_type="ad_group_host_permissions",
        resource_id=str(group.id),
        details={
            "group_name": group.get_group_name,
            "old_permissions": old_permissions,
            "new_permissions": {
                "console_permission": request.console_permission,
                "power_permission": request.power_permission,
                "iso_permission": request.iso_permission,
                "snapshot_permission": request.snapshot_permission,
            },
            "permission_changes": permission_changes,
            "audit_message": audit_message,
        },
    )
    
    # WebSocket bildirimi gönder - grubun tüm üyelerine bildir
    if group.members:
        for member in group.members:
            await _notify_rbac_change(
                username=member.username,
                event_type="host_permissions_updated",
                data={
                    "group_id": group.id,
                    "group_name": group.get_group_name,
                    "console_permission": request.console_permission,
                    "power_permission": request.power_permission,
                    "iso_permission": request.iso_permission,
                }
            )
    
    return HostPermissionsResponse(
        console_permission=permissions.console_permission,
        power_permission=permissions.power_permission,
        iso_permission=permissions.iso_permission,
    )


@router.get("/current-user/host-permissions", response_model=HostPermissionsResponse)
async def get_current_user_host_permissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get host permissions for the current logged-in user (combines user and group permissions)"""
    from app.models.ad_user import ADUser
    from sqlalchemy.orm import joinedload
    from app.models.host_target import ADUserHostTarget, ADGroupHostTarget
    
    # Check if user is local or AD
    from app.services.user_service import UserService
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    logger.info(f"[ENDPOINT] get_current_user_host_permissions called for user: {current_user.username} (id: {current_user.id}, type: {current_user.user_type.value})")
    
    if current_user.user_type == UserType.LOCAL:
        # Local user - get permissions from UserService
        logger.info(f"Getting host permissions for local user: {current_user.username} (id: {current_user.id})")
        user_service = UserService(db)
        user_permissions = user_service.get_user_host_permissions(current_user.id)
        logger.info(f"Retrieved permissions from UserService: {user_permissions}")
        
        # Check if user has any host targets
        user_targets = user_service.get_user_host_targets(current_user.id)
        logger.info(f"User host targets: {user_targets}")
        if not user_targets:
            # No host targets, return all false
            logger.warning(f"User {current_user.username} has no host targets, returning all False permissions")
            return HostPermissionsResponse(
                console_permission=False,
                power_permission=False,
                iso_permission=False,
                snapshot_permission=False,
            )
        
        # Return local user permissions
        response = HostPermissionsResponse(
            console_permission=user_permissions.get("console_permission", True),
            power_permission=user_permissions.get("power_permission", False),
            iso_permission=user_permissions.get("iso_permission", False),
            snapshot_permission=user_permissions.get("snapshot_permission", False),
        )
        logger.info(f"Returning permissions for user {current_user.username}: console={response.console_permission}, power={response.power_permission}, iso={response.iso_permission}")
        return response
    
    # AD user - existing logic
    ad_user_repo = ADUserRepository(db)
    # Eager load relationships
    ad_user = db.query(ADUser).options(
        joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
        joinedload(ADUser.groups).joinedload(ADGroup.host_targets).joinedload(ADGroupHostTarget.host_target),
        joinedload(ADUser.host_permissions)
    ).filter(ADUser.username == current_user.username).first()
    
    if not ad_user:
        # Not an AD user, return default permissions (all false for non-AD users)
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # 1. Bu user için host targetların tamamı silinir ve hiçbir host kalmaz ise 
    # o usera atanan bütün host functionlarda sıfırlanmalıdır.
    service = HostTargetService(db)
    effective_targets = service.get_effective_host_targets_for_ad_user(ad_user)
    
    # Eğer effective target'lar boşsa, tüm permissions False döndür
    if not effective_targets:
        return HostPermissionsResponse(
            console_permission=False,
            power_permission=False,
            iso_permission=False,
            snapshot_permission=False,
        )
    
    # User has effective targets, check if user has direct permissions
    # 5. Grup bazında yapılan yetkilendirmeler user bazında yapılan yetkilendirmeleri 
    # birtek eğer userda hiçbir host target mevcut değilse override edebilmelidir.
    # Burada user'ın direct target'ı varsa, sadece user permissions kullanılır
    # Eğer user'ın direct target'ı yoksa, grup permissions kullanılır
    
    user_has_direct_targets = ad_user.host_targets is not None and len(ad_user.host_targets) > 0
    
    if user_has_direct_targets:
        # User has direct targets, use only user permissions
        user_permissions = ad_user.host_permissions
        if not user_permissions:
            # Create default permissions: console=True, iso=True, power=False
            from app.models.host_permissions import MatchMode
            user_permissions = ADUserHostPermissions(
                ad_user_id=ad_user.id,
                console_permission=True,
                power_permission=False,
                iso_permission=True,  # Default: console + iso
                snapshot_permission=False,
                user_only=True,
                match_mode=MatchMode.ANY.value,
            )
            db.add(user_permissions)
            db.commit()
            db.refresh(user_permissions)
        
        return HostPermissionsResponse(
            console_permission=user_permissions.console_permission,
            power_permission=user_permissions.power_permission,
            iso_permission=user_permissions.iso_permission,
            snapshot_permission=user_permissions.snapshot_permission,
        )
    else:
        # User has no direct targets, use group permissions (Kural 5)
        console_permission = False
        power_permission = False
        iso_permission = False
        snapshot_permission = False
        
    if ad_user.groups:
        for group in ad_user.groups:
            group_permissions = db.query(ADGroupHostPermissions).filter(
                ADGroupHostPermissions.ad_group_id == group.id
            ).first()
            
            if group_permissions:
                # OR logic: if group has permission, user has it
                console_permission = console_permission or group_permissions.console_permission
                power_permission = power_permission or group_permissions.power_permission
                iso_permission = iso_permission or group_permissions.iso_permission
                snapshot_permission = snapshot_permission or group_permissions.snapshot_permission
    
    return HostPermissionsResponse(
        console_permission=console_permission,
        power_permission=power_permission,
        iso_permission=iso_permission,
        snapshot_permission=snapshot_permission,
    )




@router.post("/certificates/upload/{cert_type}")
async def upload_certificate(
    cert_type: str,  # "ad" veya "vcenter"
    file: UploadFile = File(...),
    vcenter_id: Optional[int] = Query(None, description="vCenter ID (sadece vcenter için)"),
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """CA sertifikası yükle
    
    cert_type: "ad" veya "vcenter"
    vcenter_id: vCenter ID (sadece cert_type="vcenter" için gerekli)
    """
    if cert_type not in ["ad", "vcenter"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="cert_type 'ad' veya 'vcenter' olmalıdır"
        )
    
    # vCenter için vcenter_id kontrolü
    if cert_type == "vcenter" and vcenter_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="vCenter sertifikası için vcenter_id parametresi gereklidir"
        )
    
    # vCenter ID geçerliliğini kontrol et
    if cert_type == "vcenter" and vcenter_id:
        from app.repositories.vcenter_repository import VCenterRepository
        vcenter_repo = VCenterRepository(db)
        vcenter = vcenter_repo.get_by_id(vcenter_id)
        if not vcenter:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"vCenter ID {vcenter_id} bulunamadı"
            )
    
    # Dosya uzantısını kontrol et
    if not file.filename or not file.filename.lower().endswith(('.pem', '.crt', '.cer')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sertifika dosyası .pem, .crt veya .cer uzantılı olmalıdır"
        )
    
    # Sertifika dizinini oluştur
    cert_dir = "/app/certs"
    os.makedirs(cert_dir, exist_ok=True)
    
    # Dosya adını belirle
    if cert_type == "ad":
        cert_filename = "ad-ca.pem"
    else:  # vcenter
        cert_filename = f"vcenter-{vcenter_id}-ca.pem"
    
    cert_path = os.path.join(cert_dir, cert_filename)
    
    try:
        # Dosyayı oku
        content = await file.read()
        
        # İçeriği string olarak kontrol et
        content_str = content.decode('utf-8', errors='ignore')
        
        # PEM formatı kontrolü
        is_pem = 'BEGIN CERTIFICATE' in content_str or 'BEGIN CERT' in content_str
        
        # DER formatı kontrolü (binary)
        is_der = False
        pem_content = None
        
        if not is_pem:
            # DER formatında olabilir, PEM'e dönüştürmeyi dene
            if CRYPTOGRAPHY_AVAILABLE:
                try:
                    # Önce binary olarak parse etmeyi dene
                    cert = x509.load_der_x509_certificate(content, default_backend())
                    # PEM formatına dönüştür
                    pem_content = cert.public_bytes(serialization.Encoding.PEM).decode('utf-8')
                    is_der = True
                    logger.info(f"{cert_type.upper()} sertifikası DER formatında, PEM'e dönüştürüldü")
                except Exception as der_error:
                    # DER değilse, başka bir format olabilir
                    logger.debug(f"DER formatı kontrolü başarısız: {str(der_error)}")
            else:
                logger.warning("cryptography kütüphanesi yüklü değil, DER formatı desteklenmiyor")
        
        if not is_pem and not is_der:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Geçersiz sertifika formatı. PEM veya DER formatında olmalıdır."
            )
        
        # Sertifikayı parse etmeyi dene (yanlış sertifika kontrolü)
        if CRYPTOGRAPHY_AVAILABLE:
            try:
                if is_der and pem_content:
                    # DER'den dönüştürülen PEM içeriğini parse et
                    x509.load_pem_x509_certificate(pem_content.encode('utf-8'), default_backend())
                else:
                    # PEM formatında parse et
                    cert_str = content.decode('utf-8', errors='ignore')
                    if 'BEGIN CERTIFICATE' in cert_str or 'BEGIN CERT' in cert_str:
                        x509.load_pem_x509_certificate(content, default_backend())
                    else:
                        # DER formatında parse et
                        x509.load_der_x509_certificate(content, default_backend())
            except Exception as cert_parse_error:
                # Sertifika parse edilemedi, yanlış format veya geçersiz sertifika
                logger.error(f"{cert_type.upper()} sertifikası parse edilemedi (yanlış format veya geçersiz sertifika): {cert_parse_error}")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Geçersiz sertifika: Sertifika parse edilemedi. Lütfen geçerli bir PEM veya DER formatında sertifika yükleyin. Hata: {str(cert_parse_error)[:200]}"
                )
        
        # Dosyayı kaydet (PEM formatında) - sadece parse başarılıysa
        with open(cert_path, 'wb') as f:
            if is_der and pem_content:
                # DER'den dönüştürülen PEM içeriğini kaydet
                f.write(pem_content.encode('utf-8'))
            else:
                # Zaten PEM formatında
                f.write(content)
        
        # Dosya izinlerini ayarla (read-only)
        os.chmod(cert_path, 0o644)
        
        logger.info(f"{cert_type.upper()} CA sertifikası yüklendi: {cert_path}")
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action=f"{cert_type}_ca_certificate_uploaded",
            resource_type="certificate",
            resource_id=None,
            details={"message": f"Certificate uploaded: {cert_filename}"}
        )
        
        return {
            "success": True,
            "message": f"{cert_type.upper()} CA sertifikası başarıyla yüklendi",
            "filename": cert_filename,
            "path": cert_path
        }
    except HTTPException:
        # HTTPException'ları tekrar fırlat (zaten işlenmiş)
        raise
    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        logger.error(f"Sertifika yükleme hatası: {str(e)}")
        logger.error(f"Traceback: {error_trace}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sertifika yüklenirken hata oluştu: {str(e)}"
        )


@router.delete("/certificates/{cert_type}")
async def delete_certificate(
    cert_type: str,  # "ad" veya "vcenter"
    vcenter_id: Optional[int] = Query(None, description="vCenter ID (sadece vcenter için)"),
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """CA sertifikasını sil"""
    if cert_type not in ["ad", "vcenter"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="cert_type 'ad' veya 'vcenter' olmalıdır"
        )
    
    # vCenter için vcenter_id kontrolü
    if cert_type == "vcenter" and vcenter_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="vCenter sertifikası için vcenter_id parametresi gereklidir"
        )
    
    if cert_type == "ad":
        cert_filename = "ad-ca.pem"
    else:  # vcenter
        cert_filename = f"vcenter-{vcenter_id}-ca.pem"
    
    cert_path = f"/app/certs/{cert_filename}"
    
    if not os.path.exists(cert_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{cert_type.upper()} CA sertifikası bulunamadı"
        )
    
    try:
        os.remove(cert_path)
        
        logger.info(f"{cert_type.upper()} CA sertifikası silindi: {cert_path}")
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action=f"{cert_type}_ca_certificate_deleted",
            resource_type="certificate",
            resource_id=None,
            details={"message": f"Certificate deleted: {cert_filename}"}
        )
        
        return {
            "success": True,
            "message": f"{cert_type.upper()} CA sertifikası başarıyla silindi"
        }
    except Exception as e:
        logger.error(f"Sertifika silme hatası: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sertifika silinirken hata oluştu: {str(e)}"
        )


@router.get("/certificates/{cert_type}/status")
async def get_certificate_status(
    cert_type: str,  # "ad" veya "vcenter"
    vcenter_id: Optional[int] = Query(None, description="vCenter ID (sadece vcenter için)"),
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """CA sertifikası durumunu kontrol et"""
    if cert_type not in ["ad", "vcenter"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="cert_type 'ad' veya 'vcenter' olmalıdır"
        )
    
    # vCenter için vcenter_id kontrolü
    if cert_type == "vcenter" and vcenter_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="vCenter sertifikası için vcenter_id parametresi gereklidir"
        )
    
    if cert_type == "ad":
        cert_filename = "ad-ca.pem"
    else:  # vcenter
        cert_filename = f"vcenter-{vcenter_id}-ca.pem"
    
    cert_path = f"/app/certs/{cert_filename}"
    exists = os.path.exists(cert_path)
    
    # Sertifika detaylarını al (varsa)
    cert_details = None
    if exists and CRYPTOGRAPHY_AVAILABLE:
        try:
            with open(cert_path, 'rb') as f:
                cert_data = f.read()
                cert = x509.load_pem_x509_certificate(cert_data, default_backend())
                
                # Subject (CN)
                subject = cert.subject
                cn = None
                for attr in subject:
                    if attr.oid._name == 'commonName':
                        cn = attr.value
                        break
                
                # Issuer
                issuer = cert.issuer
                issuer_cn = None
                for attr in issuer:
                    if attr.oid._name == 'commonName':
                        issuer_cn = attr.value
                        break
                
                # Expiry date
                not_after = cert.not_valid_after
                
                cert_details = {
                    "subject": cn or str(subject),
                    "issuer": issuer_cn or str(issuer),
                    "valid_until": not_after.isoformat(),
                    "is_expired": not_after < datetime.now().replace(tzinfo=not_after.tzinfo) if not_after.tzinfo else not_after < datetime.now(),
                    "days_until_expiry": (not_after - datetime.now()).days if not_after > datetime.now() else None
                }
        except Exception as e:
            logger.warning(f"Sertifika detayları okunamadı: {str(e)}")
    
    return {
        "exists": exists,
        "filename": cert_filename,
        "path": cert_path if exists else None,
        "details": cert_details
    }


@router.get("/certificates/list")
async def list_certificates(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Tüm sertifikaları listele"""
    cert_dir = "/app/certs"
    
    # AD sertifikası
    ad_cert_path = f"{cert_dir}/ad-ca.pem"
    ad_exists = os.path.exists(ad_cert_path)
    
    # AD CA parse edilebilirliği kontrol et (CSR için)
    ad_csr_parseable = False
    ad_csr_parse_info = None
    if ad_exists and CRYPTOGRAPHY_AVAILABLE:
        try:
            with open(ad_cert_path, 'rb') as f:
                cert_data = f.read()
            if b'BEGIN CERTIFICATE' in cert_data:
                cert = x509.load_pem_x509_certificate(cert_data, default_backend())
            else:
                cert = x509.load_der_x509_certificate(cert_data, default_backend())
            subject = cert.subject
            parsed_count = 0
            parse_info = {'country': None, 'state': None, 'locality': None}
            for attr in subject:
                if attr.oid == x509.NameOID.COUNTRY_NAME:
                    parse_info['country'] = attr.value
                    parsed_count += 1
                elif attr.oid == x509.NameOID.STATE_OR_PROVINCE_NAME:
                    parse_info['state'] = attr.value
                    parsed_count += 1
                elif attr.oid == x509.NameOID.LOCALITY_NAME:
                    parse_info['locality'] = attr.value
                    parsed_count += 1
            if parsed_count > 0:
                ad_csr_parseable = True
                ad_csr_parse_info = parse_info
        except Exception as e:
            logger.debug(f"AD CA parse kontrolü başarısız: {str(e)}")
    
    # vCenter sertifikaları
    from app.repositories.vcenter_repository import VCenterRepository
    vcenter_repo = VCenterRepository(db)
    vcenters = vcenter_repo.get_all()
    
    vcenter_certs = []
    for vcenter in vcenters:
        vcenter_cert_path = f"{cert_dir}/vcenter-{vcenter.id}-ca.pem"
        vcenter_cert_exists = os.path.exists(vcenter_cert_path)
        
        cert_details = None
        if vcenter_cert_exists and CRYPTOGRAPHY_AVAILABLE:
            try:
                with open(vcenter_cert_path, 'rb') as f:
                    cert_data = f.read()
                    cert = x509.load_pem_x509_certificate(cert_data, default_backend())
                    
                    subject = cert.subject
                    cn = None
                    for attr in subject:
                        if attr.oid._name == 'commonName':
                            cn = attr.value
                            break
                    
                    issuer = cert.issuer
                    issuer_cn = None
                    for attr in issuer:
                        if attr.oid._name == 'commonName':
                            issuer_cn = attr.value
                            break
                    
                    not_after = cert.not_valid_after
                    
                    cert_details = {
                        "subject": cn or str(subject),
                        "issuer": issuer_cn or str(issuer),
                        "valid_until": not_after.isoformat(),
                        "is_expired": not_after < datetime.now().replace(tzinfo=not_after.tzinfo) if not_after.tzinfo else not_after < datetime.now(),
                        "days_until_expiry": (not_after - datetime.now()).days if not_after > datetime.now() else None
                    }
            except Exception as e:
                logger.warning(f"vCenter {vcenter.id} sertifika detayları okunamadı: {str(e)}")
        
        vcenter_certs.append({
            "vcenter_id": vcenter.id,
            "vcenter_name": vcenter.environment_name,
            "vcenter_hostname": vcenter.hostname,
            "exists": vcenter_cert_exists,
            "filename": f"vcenter-{vcenter.id}-ca.pem",
            "path": vcenter_cert_path if vcenter_cert_exists else None,
            "details": cert_details
        })
    
    # AD sertifika detayları
    ad_details = None
    if ad_exists and CRYPTOGRAPHY_AVAILABLE:
        try:
            with open(ad_cert_path, 'rb') as f:
                cert_data = f.read()
                cert = x509.load_pem_x509_certificate(cert_data, default_backend())
                
                subject = cert.subject
                cn = None
                for attr in subject:
                    if attr.oid._name == 'commonName':
                        cn = attr.value
                        break
                
                issuer = cert.issuer
                issuer_cn = None
                for attr in issuer:
                    if attr.oid._name == 'commonName':
                        issuer_cn = attr.value
                        break
                
                not_after = cert.not_valid_after
                
                ad_details = {
                    "subject": cn or str(subject),
                    "issuer": issuer_cn or str(issuer),
                    "valid_until": not_after.isoformat(),
                    "is_expired": not_after < datetime.now().replace(tzinfo=not_after.tzinfo) if not_after.tzinfo else not_after < datetime.now(),
                    "days_until_expiry": (not_after - datetime.now()).days if not_after > datetime.now() else None
                }
        except Exception as e:
            logger.warning(f"AD sertifika detayları okunamadı: {str(e)}")
    
    return {
        "ad": {
            "exists": ad_exists,
            "filename": "ad-ca.pem",
            "path": ad_cert_path if ad_exists else None,
            "details": ad_details,
            "csr_parseable": ad_csr_parseable,  # CSR için parse edilebilirlik
            "csr_parse_info": ad_csr_parse_info  # Parse edilen bilgiler (country, state, locality)
        },
        "vcenters": vcenter_certs
    }
