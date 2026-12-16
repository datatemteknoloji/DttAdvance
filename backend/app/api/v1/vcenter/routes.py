from fastapi import APIRouter, Depends, HTTPException, status, Response, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List
from app.core.database import get_db
from app.core.dependencies import get_current_admin, get_current_user
from app.models.user import User
from app.models.vcenter import VCenter
from app.services.vcenter_service import VCenterService
from app.services.dashboard_cache_service import DashboardCacheService
from app.services.cache_service import get_json_cache, set_json_cache
from app.services.prometheus_vmware_config_service import PrometheusVMwareConfigService
from app.services.vmware_exporter_service import VMwareExporterService
from app.services.vm_service import VMService
from app.core.audit import AuditService
from app.core.logging import get_logger
import asyncio
import os

router = APIRouter()
logger = get_logger(__name__)


class VCenterCreate(BaseModel):
    environment_name: str
    hostname: str
    port: int = 443
    username: str
    password: str
    iso_path: str | None = None


class VCenterUpdate(BaseModel):
    environment_name: str | None = None
    hostname: str | None = None
    port: int | None = None
    username: str | None = None
    password: str | None = None
    iso_path: str | None = None


class VCenterResponse(BaseModel):
    id: int
    environment_name: str
    hostname: str
    port: int
    iso_path: str | None
    is_active: bool
    warning: str | None = None  # Optional warning message
    
    class Config:
        from_attributes = True


class VCenterCredentialsTest(BaseModel):
    """Kaydetmeden bağlantı/kimlik testi.

    vcenter_id verilirse ve password boşsa kayıtlı şifre kullanılır (düzenleme diyaloğu için).
    """
    hostname: str
    port: int = 443
    username: str
    password: str | None = None
    vcenter_id: int | None = None


class VCenterCredentialsTestResult(BaseModel):
    success: bool
    code: str | None = None
    message: str


VCENTER_CONNECT_TIMEOUT_SECONDS = 20


def _probe_vcenter_credentials(hostname: str, port: int, username: str, password: str):
    """Senkron: vCenter'a bağlanmayı dener. (başarılı mı, hata kodu, mesaj) döndürür."""
    from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
    from app.adapters.vcenter.connection_errors import VCenterConnectionError

    adapter = PyVmomiAdapter(hostname=hostname, port=port, username=username, password=password)
    try:
        adapter.connect_or_raise(timeout=VCENTER_CONNECT_TIMEOUT_SECONDS)
        return True, None, "Bağlantı başarılı."
    except VCenterConnectionError as e:
        return False, e.code, e.message
    finally:
        try:
            adapter.disconnect()
        except Exception:
            pass


async def _verify_vcenter_credentials_or_400(hostname: str, port: int, username: str, password: str) -> None:
    """Bağlantı/kimlik doğrulaması başarısızsa nedenini açıklayan 400 fırlatır."""
    ok, code, message = await asyncio.to_thread(
        _probe_vcenter_credentials, hostname, port, username, password
    )
    if not ok:
        logger.warning(f"vCenter connection check failed for {hostname}:{port}: {code}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)


@router.post("/test-credentials", response_model=VCenterCredentialsTestResult)
async def test_vcenter_credentials(
    data: VCenterCredentialsTest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Kaydetmeden vCenter hostname/port/kullanıcı/şifre testi (Admin only).

    Her zaman 200 döner; sonuç `success` alanındadır (UI satır içi gösterir).
    """
    password = data.password
    if not password and data.vcenter_id is not None:
        existing = VCenterService(db).get_vcenter_by_id(data.vcenter_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="vCenter bulunamadı")
        from app.core.security import decrypt_secret
        password = decrypt_secret(existing.encrypted_password)
    if not password:
        return VCenterCredentialsTestResult(
            success=False, code="MISSING_PASSWORD", message="Şifre girilmedi."
        )

    ok, code, message = await asyncio.to_thread(
        _probe_vcenter_credentials, data.hostname.strip(), data.port, data.username.strip(), password
    )
    return VCenterCredentialsTestResult(success=ok, code=code, message=message)


class VCenterSummaryResponse(BaseModel):
    id: int
    environment_name: str
    hostname: str
    summary: dict
    
    class Config:
        from_attributes = True


class DashboardStatsResponse(BaseModel):
    total_vms: int
    powered_on_vms: int
    powered_off_vms: int
    suspended_vms: int
    vcenters_count: int


@router.post("", response_model=VCenterResponse, status_code=status.HTTP_201_CREATED)
async def create_vcenter(
    vcenter_data: VCenterCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Yeni vCenter ekle - Önce şifre doğruluğu test edilir, sonra eklenir (Admin only)"""
    vcenter_service = VCenterService(db)
    
    # Baş/son boşlukları temizle (test edilen değerle kaydedilen değer aynı olsun)
    vcenter_data.hostname = vcenter_data.hostname.strip()
    vcenter_data.username = vcenter_data.username.strip()
    
    # ========== ÖNCE BAĞLANTI + KİMLİK DOĞRULAMASINI TEST ET ==========
    # Başarısızsa (port kapalı, DNS, zaman aşımı, SSL, yanlış şifre...) nedeni açıklayan 400 döner
    # ve veritabanına HİÇBİR kayıt yazılmaz.
    await _verify_vcenter_credentials_or_400(
        vcenter_data.hostname,
        vcenter_data.port,
        vcenter_data.username,
        vcenter_data.password,
    )
    logger.info(f"vCenter connection test successful for {vcenter_data.hostname}")
    
    # ========== ŞİFRE DOĞRU, ŞİMDİ VCENTER'I EKLE ==========
    # vCenter ekleme işlemini izole et - commit edildikten sonra exception olsa bile vCenter korunmalı
    vcenter = None
    vcenter_id = None
    try:
        vcenter = vcenter_service.create_vcenter(
            environment_name=vcenter_data.environment_name,
            hostname=vcenter_data.hostname,
            port=vcenter_data.port,
            username=vcenter_data.username,
            password=vcenter_data.password,
            iso_path=vcenter_data.iso_path,
        )
        vcenter_id = vcenter.id
        # vCenter commit edildi, artık korunmalı
        logger.info(f"vCenter created successfully with ID: {vcenter_id}")
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        # Beklenmeyen hata - vCenter eklenmemiş olabilir
        logger.error(f"Unexpected error during vCenter creation: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"vCenter ekleme işlemi başarısız: {str(e)}"
        )
    
    # vCenter başarıyla eklendi, şimdi audit log ve diğer işlemleri yap
    # Bu işlemler başarısız olsa bile vCenter korunmalı
    try:
        # Audit log
        audit_service = AuditService()
        audit_service.log_action(
            db=db,
            user_id=current_user.id,
            action="vcenter_created",
            resource_type="vcenter",
            resource_id=str(vcenter.id),
            details={"environment_name": vcenter.environment_name},
        )
    except Exception as e:
        # Audit log hatası kritik değil, sadece log yaz
        logger.warning(f"Failed to create audit log for vCenter ID {vcenter.id}: {e}")
    
    # HTML5 Console için vCenter web session'ını background'da oluştur
    try:
        from app.services.vcenter_session_manager import session_manager
        # Session'ı background'da oluştur (fire-and-forget)
        asyncio.create_task(session_manager.get_session(
            vcenter_id=vcenter.id,
            vcenter_hostname=vcenter.hostname,
            vcenter_username=vcenter.username,
            vcenter_password=vcenter_data.password,  # Henüz encrypt edilmemiş
            vcenter_port=vcenter.port,
        ))
        logger.info(f"vCenter session creation initiated for vCenter ID: {vcenter.id}")
    except Exception as e:
        logger.warning(f"Failed to create vCenter session for new vCenter ID {vcenter.id}: {e}")
        # Session oluşturma hatası kritik değil, devam et
    
    # Prometheus VMware config'i güncelle (background'da, exception handling ile)
    async def update_prometheus_config_task():
        """Background task for Prometheus config update with error handling"""
        # Background task'ta yeni DB session oluştur (thread-safe)
        from app.core.database import SessionLocal
        task_db = SessionLocal()
        try:
            # Kısa bir delay ekle - vCenter'ın DB'ye commit edildiğinden emin ol
            await asyncio.sleep(0.5)
            
            config_service = PrometheusVMwareConfigService(task_db)
            success = await asyncio.to_thread(config_service.update_and_reload)
            if success:
                logger.info(f"Prometheus VMware config updated successfully for new vCenter ID: {vcenter.id}")
            else:
                logger.error(f"Prometheus VMware config update failed for new vCenter ID: {vcenter.id}")
                # Retry mekanizması - 3 deneme
                for retry in range(1, 4):
                    await asyncio.sleep(2 * retry)  # Exponential backoff
                    logger.info(f"Retrying Prometheus config update (attempt {retry + 1}/3) for vCenter ID: {vcenter.id}")
                    success = await asyncio.to_thread(config_service.update_and_reload)
                    if success:
                        logger.info(f"Prometheus VMware config updated successfully on retry {retry + 1} for vCenter ID: {vcenter.id}")
                        break
                    else:
                        logger.warning(f"Prometheus config update retry {retry + 1} failed for vCenter ID: {vcenter.id}")
        except Exception as e:
            logger.error(f"Prometheus VMware config update exception for new vCenter ID {vcenter.id}: {e}", exc_info=True)
        finally:
            task_db.close()
    
    try:
        # Task'ı başlat ve exception'ları yakalamak için wrapper ekle
        task = asyncio.create_task(update_prometheus_config_task())
        # Task exception'larını yakalamak için callback ekle
        def task_done_callback(t):
            try:
                t.result()  # Exception varsa burada fırlatılır
            except Exception as e:
                logger.error(f"Prometheus config update task failed for vCenter ID {vcenter.id}: {e}", exc_info=True)
        task.add_done_callback(task_done_callback)
        logger.info(f"Prometheus VMware config update initiated for new vCenter ID: {vcenter.id}")
    except Exception as e:
        logger.error(f"Failed to initiate Prometheus VMware config update for new vCenter ID {vcenter.id}: {e}", exc_info=True)
    
    # VMware Exporter config'i güncelle (background'da, exception handling ile)
    async def update_exporter_config_task():
        """Background task for VMware Exporter config update with error handling"""
        # Background task'ta yeni DB session oluştur (thread-safe)
        from app.core.database import SessionLocal
        task_db = SessionLocal()
        try:
            exporter_service = VMwareExporterService(task_db)
            success = await asyncio.to_thread(exporter_service.update_exporter_config)
            if success:
                logger.info(f"VMware Exporter config updated successfully for new vCenter ID: {vcenter.id}")
            else:
                logger.error(f"VMware Exporter config update failed for new vCenter ID: {vcenter.id}")
        except Exception as e:
            logger.error(f"VMware Exporter config update exception for new vCenter ID {vcenter.id}: {e}", exc_info=True)
        finally:
            task_db.close()
    
    try:
        asyncio.create_task(update_exporter_config_task())
        logger.info(f"VMware Exporter update initiated for new vCenter ID: {vcenter.id}")
    except Exception as e:
        logger.error(f"Failed to initiate VMware Exporter update for new vCenter ID {vcenter.id}: {e}", exc_info=True)
    
    # ========== vCenter ekleme sonrası işlemler (non-blocking, exception-safe) ==========
    # Not: VM sync ve summary oluşturma başarısız olsa bile vCenter eklenmiş olmalı
    # vCenter zaten commit edildi, artık korunmalı
    # Bu işlemlerde exception oluşsa bile vCenter korunmalı ve response dönülmeli
    
    sync_warning = None
    
    # 1. VM Sync (non-blocking - hata olsa bile vCenter eklenmiş olmalı)
    try:
        from app.services.vm_service import VMService
        vm_service = VMService(db)
        logger.info(f"Starting VM sync for new vCenter ID: {vcenter.id}")
        count = vm_service.sync_vms_from_vcenter(vcenter.id)
        logger.info(f"VM sync completed for new vCenter ID: {vcenter.id}, {count} VMs synced")
    except Exception as e:
        logger.error(f"VM sync failed for new vCenter ID {vcenter.id}: {e}", exc_info=True)
        # VM sync hatası - vCenter eklenmiş ama VM sync başarısız
        # HTTPException fırlatma, sadece warning mesajı hazırla
        error_detail = str(e)
        if "connection" in error_detail.lower() or "connect" in error_detail.lower() or "authentication" in error_detail.lower() or "password" in error_detail.lower():
            sync_warning = f"vCenter eklendi ancak bağlantı kurulamadı. Lütfen bilgileri (özellikle şifre) kontrol edin ve 'Test' butonu ile test edin."
        else:
            sync_warning = f"vCenter eklendi ancak VM senkronizasyonu başarısız oldu: {error_detail}"
    
    # 2. Summary oluştur (non-blocking - sadece VM sync başarılıysa)
    if sync_warning is None:
        try:
            from app.services.dashboard_cache_service import DashboardCacheService
            cache_service = DashboardCacheService(db)
            logger.info(f"Creating summary for new vCenter ID: {vcenter.id}")
            cache_service.refresh_summaries_to_db()
            logger.info(f"Summary created for new vCenter ID: {vcenter.id}")
        except Exception as e:
            logger.warning(f"Failed to create summary for new vCenter ID {vcenter.id}: {e}", exc_info=True)
            # Summary hatası kritik değil, devam et
    
    # 3. Connection status cache'ini temizle (yeni vCenter için hemen kontrol edilsin)
    try:
        from app.services.cache_service import delete_json_cache
        delete_json_cache("dashboard:connection_statuses:db")
        logger.info(f"Connection status cache cleared for new vCenter ID: {vcenter.id}")
    except Exception as e:
        logger.warning(f"Failed to clear connection status cache for new vCenter ID {vcenter.id}: {e}")
    
    # 4. Dashboard cache'lerini temizle (yeni vCenter için güncel veriler gösterilsin)
    try:
        from app.services.cache_service import delete_json_cache
        cache_keys_to_delete = [
            "dashboard:top_talkers",
            "dashboard:critical_alarms",
            "dashboard:performance:1h",
            "dashboard:performance:24h",
            "dashboard:performance:168h",
            "dashboard:summaries:db",
            "dashboard:alarms:db",
        ]
        for cache_key in cache_keys_to_delete:
            delete_json_cache(cache_key)
        logger.info(f"Dashboard caches cleared for new vCenter ID: {vcenter.id}")
    except Exception as e:
        logger.warning(f"Failed to clear dashboard caches for new vCenter ID {vcenter.id}: {e}")
    
    # ========== SON ==========
    # vCenter başarıyla eklendi ve commit edildi, artık korunmalı
    # Sonraki işlemlerde exception oluşsa bile vCenter korunmalı ve response dönülmeli
    # Bu sayede kullanıcı vCenter'ı görebilir ve düzenleyebilir
    
    return VCenterResponse(
        id=vcenter.id,
        environment_name=vcenter.environment_name,
        hostname=vcenter.hostname,
        port=vcenter.port,
        iso_path=vcenter.iso_path,
        is_active=vcenter.is_active,
        warning=sync_warning,  # Warning mesajı response'a ekle
    )


@router.get("", response_model=List[VCenterResponse])
async def list_vcenters(
    include_inactive: bool = Query(False, description="Include inactive vCenters"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """vCenter listesi (Admin only)
    
    Args:
        include_inactive: True ise aktif olmayan vCenter'lar da dahil edilir
    
    Returns:
        List[VCenterResponse]: vCenter listesi (hata durumunda bile boş liste döner)
    """
    # CRITICAL: Önce direkt repository'den çekmeyi dene (service layer'ı bypass et)
    # Bu sayede service layer'da exception olsa bile DB'den kayıtları alabiliriz
    # Kullanıcı hatalı vCenter kayıtlarını görmeli ve silebilmeli
    try:
        from app.repositories.vcenter_repository import VCenterRepository
        vcenter_repo = VCenterRepository(db)
        vcenters = vcenter_repo.get_all(include_inactive=include_inactive)
        
        # List comprehension'da da exception olabilir (örn: vCenter objesi corrupt)
        result = []
        for v in vcenters:
            try:
                result.append(
                    VCenterResponse(
                        id=v.id,
                        environment_name=v.environment_name or "",
                        hostname=v.hostname or "",
                        port=v.port or 443,
                        iso_path=v.iso_path,
                        is_active=v.is_active if v.is_active is not None else True,
                    )
                )
            except Exception as ve:
                # Tek bir vCenter'da sorun varsa diğerlerini göster
                logger.warning(f"Error serializing vCenter ID {v.id}: {ve}", exc_info=True)
                # Hatalı vCenter'ı da göster (minimal bilgilerle)
                try:
                    result.append(
                        VCenterResponse(
                            id=v.id,
                            environment_name=getattr(v, 'environment_name', 'Unknown') or "Unknown",
                            hostname=getattr(v, 'hostname', 'Unknown') or "Unknown",
                            port=getattr(v, 'port', 443) or 443,
                            iso_path=getattr(v, 'iso_path', None),
                            is_active=getattr(v, 'is_active', False),
                        )
                    )
                except Exception:
                    # Bu da başarısız olursa atla
                    logger.error(f"Failed to serialize vCenter ID {v.id} even with fallback", exc_info=True)
                    continue
        
        return result
    except Exception as e:
        # DB query hatası - log'la ama boş liste döndür
        logger.error(f"Error fetching vCenters from DB: {e}", exc_info=True)
        # DB bağlantı sorunu varsa boş liste döndür
        return []


@router.get("/summaries", response_model=List[VCenterSummaryResponse])
async def list_vcenter_summaries(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    force_refresh: bool = Query(False, description="Force refresh summaries from vCenter"),
):
    """Tüm vCenter özetleri (Admin/Customer) - DB'den okur (cache ile)"""
    cache_service = DashboardCacheService(db)
    
    # Force refresh: request-path'te blocking refresh yapma, async tetikle.
    if force_refresh:
        try:
            from app.services.cache_service import delete_json_cache
            delete_json_cache("dashboard:summaries:db")
            cache_service.trigger_summaries_refresh()
        except Exception as e:
            logger.error(f"trigger_summaries_refresh failed: {e}", exc_info=True)
    
    try:
        summaries_data = cache_service.get_summaries_from_db(force_refresh=force_refresh)
        return [
            VCenterSummaryResponse(
                id=s["id"],
                environment_name=s["environment_name"],
                hostname=s["hostname"],
                summary=s.get("summary", {}),
            )
            for s in summaries_data
        ]
    except Exception as e:
        logger.error(f"get_summaries_from_db failed: {e}", exc_info=True)
        # Fallback: DB'den vCenter kayıtlarını al, boş summary ile döndür
        # ASLA canlı vCenter bağlantısı yapılmaz (uygulama kilitleniyor)
        try:
            from app.repositories.vcenter_repository import VCenterRepository
            vcenter_repo = VCenterRepository(db)
            vcenters = vcenter_repo.get_all(include_inactive=False)
            return [
                VCenterSummaryResponse(
                    id=v.id,
                    environment_name=v.environment_name or "",
                    hostname=v.hostname or "",
                    summary={},
                )
                for v in vcenters
            ]
        except Exception as e2:
            logger.error(f"Fallback vCenter list from DB failed: {e2}", exc_info=True)
            return []


@router.get("/dashboard-stats", response_model=DashboardStatsResponse)
async def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Dashboard üst kartları için hafif ve role-aware özet endpoint."""
    role_value = str(getattr(current_user, "role", "")).lower()
    is_root = str(getattr(current_user, "username", "")).lower() == "root"
    is_admin_like = is_root or "admin" in role_value

    # Admin/root: DB'de cache'lenmiş vCenter summaries'ten aggregate oku (çok hafif)
    if is_admin_like:
        cache_service = DashboardCacheService(db)
        try:
            summaries = cache_service.get_summaries_from_db(force_refresh=False)
        except Exception:
            summaries = []

        total_vms = sum((s.get("summary", {}) or {}).get("vms", {}).get("total", 0) for s in summaries)
        powered_on = sum((s.get("summary", {}) or {}).get("vms", {}).get("powered_on", 0) for s in summaries)
        powered_off = sum((s.get("summary", {}) or {}).get("vms", {}).get("powered_off", 0) for s in summaries)
        suspended = sum((s.get("summary", {}) or {}).get("vms", {}).get("suspended", 0) for s in summaries)
        return DashboardStatsResponse(
            total_vms=total_vms,
            powered_on_vms=powered_on,
            powered_off_vms=powered_off,
            suspended_vms=suspended,
            vcenters_count=len(summaries),
        )

    # Customer: RBAC filtreli hızlı count/group.
    vm_service = VMService(db)
    try:
        _, total, power_counts = vm_service.get_vms_paginated(
            user=current_user,
            page=1,
            page_size=1,
            sort_field="name",
            sort_order="asc",
            search_term=None,
            search_type=None,
            show_all=True,
        )
        return DashboardStatsResponse(
            total_vms=total,
            powered_on_vms=power_counts.get("powered_on", 0),
            powered_off_vms=power_counts.get("powered_off", 0),
            suspended_vms=power_counts.get("suspended", 0),
            vcenters_count=0,
        )
    except Exception as e:
        logger.error(f"get_dashboard_stats failed: {e}", exc_info=True)
        return DashboardStatsResponse(
            total_vms=0,
            powered_on_vms=0,
            powered_off_vms=0,
            suspended_vms=0,
            vcenters_count=0,
        )


@router.put("/{vcenter_id}", response_model=VCenterResponse)
async def update_vcenter(
    vcenter_id: int,
    vcenter_data: VCenterUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """vCenter güncelle (Admin only)"""
    vcenter_service = VCenterService(db)
    
    # Get existing vCenter
    vcenter = vcenter_service.get_vcenter_by_id(vcenter_id)
    if not vcenter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="vCenter bulunamadı",
        )
    
    # Update fields
    update_data = vcenter_data.dict(exclude_unset=True)
    if not update_data.get('password'):
        # If password is not provided, remove it from update data
        update_data.pop('password', None)
    # Boş gelen alanlar "değiştirme" demektir (düzenleme formunda kullanıcı adı önceden doldurulmaz);
    # aksi halde kayıtlı kullanıcı adı boş string ile ezilirdi.
    for _field in ('hostname', 'username', 'environment_name'):
        if isinstance(update_data.get(_field), str):
            update_data[_field] = update_data[_field].strip()
            if not update_data[_field]:
                update_data.pop(_field)
    
    # Bağlantı bilgileri değişiyorsa KAYDETMEDEN ÖNCE yeni değerlerle test et. Yanlış şifre/port
    # kaydedilirse arka plan oturumları sürekli başarısız giriş denemesi yapıp hesabı kilitleyebilir.
    # (Yalnızca gerçekten değişen alan varsa: sadece ad/ISO yolu değişiyorsa vCenter'a bağlanılmaz.)
    connection_fields_changed = (
        'password' in update_data
        or (update_data.get('hostname') not in (None, vcenter.hostname))
        or (update_data.get('port') not in (None, vcenter.port))
        or (update_data.get('username') not in (None, vcenter.username))
    )
    if connection_fields_changed:
        from app.core.security import decrypt_secret
        test_password = update_data.get('password') or decrypt_secret(vcenter.encrypted_password)
        await _verify_vcenter_credentials_or_400(
            update_data.get('hostname') or vcenter.hostname,
            update_data.get('port') or vcenter.port,
            update_data.get('username') or vcenter.username,
            test_password,
        )
    
    vcenter = vcenter_service.update_vcenter(vcenter_id, **update_data)
    
    credentials_changed = (
        'password' in update_data
        or 'username' in update_data
        or 'hostname' in update_data
        or 'port' in update_data
    )
    # Job adı ve scrape etiketleri environment_name'e bağlı; catalog metrik purge için de gerekli
    prometheus_refresh_needed = credentials_changed or 'environment_name' in update_data or 'is_active' in update_data
    
    # Password veya credentials değiştiyse mevcut session ve connection'ları invalidate et
    if credentials_changed:
        try:
            from app.services.vcenter_session_manager import session_manager
            from app.services.vcenter_connection_pool import connection_pool
            
            # Session'ı invalidate et
            asyncio.create_task(session_manager.invalidate_session(vcenter_id))
            # Connection'ı invalidate et
            connection_pool.invalidate_connection(vcenter_id)
            
            logger.info(f"Invalidated session and connection for updated vCenter ID: {vcenter_id}")
            
            # Yeni credentials ile session oluştur (background'da)
            from app.core.security import decrypt_secret
            vcenter_password = decrypt_secret(vcenter.encrypted_password)
            asyncio.create_task(session_manager.get_session(
                vcenter_id=vcenter.id,
                vcenter_hostname=vcenter.hostname,
                vcenter_username=vcenter.username,
                vcenter_password=vcenter_password,
                vcenter_port=vcenter.port,
            ))
            
            logger.info(f"Initiated new session creation for updated vCenter ID: {vcenter_id}")
        except Exception as e:
            logger.warning(f"Failed to invalidate/refresh session for updated vCenter ID {vcenter_id}: {e}")
    
    if prometheus_refresh_needed:
        async def update_prometheus_config_task():
            """Background task for Prometheus config update with error handling"""
            from app.core.database import SessionLocal
            task_db = SessionLocal()
            try:
                config_service = PrometheusVMwareConfigService(task_db)
                success = await asyncio.to_thread(config_service.update_and_reload)
                if success:
                    logger.info(f"Prometheus VMware config updated successfully for updated vCenter ID: {vcenter_id}")
                else:
                    logger.error(f"Prometheus VMware config update failed for updated vCenter ID: {vcenter_id}")
            except Exception as e:
                logger.error(f"Prometheus VMware config update exception for updated vCenter ID {vcenter_id}: {e}", exc_info=True)
            finally:
                task_db.close()
        
        try:
            asyncio.create_task(update_prometheus_config_task())
            logger.info(f"Prometheus VMware config update initiated for updated vCenter ID: {vcenter_id}")
        except Exception as e:
            logger.error(f"Failed to initiate Prometheus VMware config update for updated vCenter ID {vcenter_id}: {e}", exc_info=True)
    
    if credentials_changed:
        async def update_exporter_config_task():
            """Background task for VMware Exporter config update with error handling"""
            from app.core.database import SessionLocal
            task_db = SessionLocal()
            try:
                exporter_service = VMwareExporterService(task_db)
                success = await asyncio.to_thread(exporter_service.update_exporter_config)
                if success:
                    logger.info(f"VMware Exporter config updated successfully for updated vCenter ID: {vcenter_id}")
                else:
                    logger.error(f"VMware Exporter config update failed for updated vCenter ID: {vcenter_id}")
            except Exception as e:
                logger.error(f"VMware Exporter config update exception for updated vCenter ID {vcenter_id}: {e}", exc_info=True)
            finally:
                task_db.close()
        
        try:
            asyncio.create_task(update_exporter_config_task())
            logger.info(f"VMware Exporter update initiated for updated vCenter ID: {vcenter_id}")
        except Exception as e:
            logger.error(f"Failed to initiate VMware Exporter update for updated vCenter ID {vcenter_id}: {e}", exc_info=True)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="vcenter_updated",
        resource_type="vcenter",
        resource_id=str(vcenter.id),
        details={"environment_name": vcenter.environment_name},
    )
    
    return VCenterResponse(
        id=vcenter.id,
        environment_name=vcenter.environment_name,
        hostname=vcenter.hostname,
        port=vcenter.port,
        iso_path=vcenter.iso_path,
        is_active=vcenter.is_active,
    )


@router.delete("/{vcenter_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vcenter(
    vcenter_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """vCenter sil - Hard delete (VM'ler CASCADE ile silinir) (Admin only)"""
    vcenter_service = VCenterService(db)
    
    vcenter = vcenter_service.get_vcenter_by_id(vcenter_id)
    if not vcenter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="vCenter bulunamadı",
        )
    
    vcenter_service.delete_vcenter(vcenter_id)
    
    # Açık pyVmomi bağlantısı ve REST/UI session'ı bırak (silinen vCenter'a bağlantı sızmasın).
    # Güncelleme rotasıyla aynı mantık; disconnect ağ çağrısı olabilir -> thread'de çalıştır.
    try:
        from app.services.vcenter_session_manager import session_manager
        from app.services.vcenter_connection_pool import connection_pool

        await session_manager.invalidate_session(vcenter_id)
        await asyncio.to_thread(connection_pool.invalidate_connection, vcenter_id)
        logger.info(f"Invalidated session and connection for deleted vCenter ID: {vcenter_id}")
    except Exception as e:
        logger.warning(f"Failed to invalidate session/connection for deleted vCenter ID {vcenter_id}: {e}")
    
    # vCenter certificate dosyasını sil
    try:
        cert_path = f"/app/certs/vcenter-{vcenter_id}-ca.pem"
        if os.path.exists(cert_path):
            os.remove(cert_path)
            logger.info(f"vCenter certificate file deleted: {cert_path}")
    except Exception as e:
        logger.warning(f"Failed to delete vCenter certificate file for vCenter ID {vcenter_id}: {e}")
    
    # Dashboard cache'lerini temizle (vCenter silindi, eski veriler cache'de kalmasın)
    try:
        from app.services.cache_service import delete_json_cache
        
        # Tüm dashboard cache key'lerini temizle
        cache_keys_to_delete = [
            "dashboard:top_talkers",  # Top talkers cache
            "dashboard:critical_alarms",  # Critical alarms cache
            "dashboard:performance:1h",  # 1 hour performance metrics
            "dashboard:performance:24h",  # 24 hour performance metrics
            "dashboard:performance:168h",  # 168 hour (1 week) performance metrics
            "dashboard:summaries:db",  # vCenter summaries cache
            "dashboard:alarms:db",  # Alarm counts cache
            "dashboard:connection_statuses:db",  # Connection statuses cache
        ]
        
        # Top talkers DB cache'leri (limit parametreli)
        for limit in [10, 20, 50]:
            cache_keys_to_delete.append(f"dashboard:top_talkers:db:{limit}")
        
        # Performance metrics DB cache'leri (hours ve limit kombinasyonları)
        for hours in [1, 24, 168]:
            for limit in [10, 20, 50]:
                cache_keys_to_delete.append(f"dashboard:performance:db:{hours}h:{limit}")
        
        # Cache'leri temizle
        for cache_key in cache_keys_to_delete:
            delete_json_cache(cache_key)
        
        logger.info(f"Dashboard caches cleared after vCenter deletion ID: {vcenter_id}")
    except Exception as e:
        logger.warning(f"Failed to clear dashboard caches after vCenter deletion ID {vcenter_id}: {e}")
    
    # VM listesi cache'i: vCenter'ın VM'leri CASCADE ile silindi, /api/v1/vms cache'i eski kalmasın
    try:
        from app.services.cache_service import invalidate_vm_list_cache

        invalidate_vm_list_cache()
    except Exception as e:
        logger.warning(f"Failed to invalidate VM list cache after vCenter deletion ID {vcenter_id}: {e}")
    
    # Prometheus VMware config'i güncelle (vCenter silindi, exception handling ile)
    async def update_prometheus_config_task():
        """Background task for Prometheus config update with error handling"""
        # Background task'ta yeni DB session oluştur (thread-safe)
        from app.core.database import SessionLocal
        task_db = SessionLocal()
        try:
            config_service = PrometheusVMwareConfigService(task_db)
            success = await asyncio.to_thread(config_service.update_and_reload)
            if success:
                logger.info(f"Prometheus VMware config updated successfully after vCenter deletion ID: {vcenter_id}")
            else:
                logger.error(f"Prometheus VMware config update failed after vCenter deletion ID: {vcenter_id}")
        except Exception as e:
            logger.error(f"Prometheus VMware config update exception after vCenter deletion ID {vcenter_id}: {e}", exc_info=True)
        finally:
            task_db.close()
    
    try:
        asyncio.create_task(update_prometheus_config_task())
        logger.info(f"Prometheus VMware config update initiated after vCenter deletion ID: {vcenter_id}")
    except Exception as e:
        logger.error(f"Failed to initiate Prometheus VMware config update after vCenter deletion ID {vcenter_id}: {e}", exc_info=True)
    
    # VMware Exporter config'i güncelle (vCenter silindi, ilk aktif vCenter'a geç, exception handling ile)
    async def update_exporter_config_task():
        """Background task for VMware Exporter config update with error handling"""
        # Background task'ta yeni DB session oluştur (thread-safe)
        from app.core.database import SessionLocal
        task_db = SessionLocal()
        try:
            exporter_service = VMwareExporterService(task_db)
            success = await asyncio.to_thread(exporter_service.update_exporter_config)
            if success:
                logger.info(f"VMware Exporter config updated successfully after vCenter deletion ID: {vcenter_id}")
            else:
                logger.error(f"VMware Exporter config update failed after vCenter deletion ID: {vcenter_id}")
        except Exception as e:
            logger.error(f"VMware Exporter config update exception after vCenter deletion ID {vcenter_id}: {e}", exc_info=True)
        finally:
            task_db.close()
    
    try:
        asyncio.create_task(update_exporter_config_task())
        logger.info(f"VMware Exporter update initiated after vCenter deletion ID: {vcenter_id}")
    except Exception as e:
        logger.error(f"Failed to initiate VMware Exporter update after vCenter deletion ID {vcenter_id}: {e}", exc_info=True)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="vcenter_deleted",
        resource_type="vcenter",
        resource_id=str(vcenter_id),
        details={"environment_name": vcenter.environment_name},
    )
    
    return None


@router.post("/cleanup-duplicates", status_code=status.HTTP_200_OK)
async def cleanup_duplicate_vcenters(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Duplicate vCenter kayıtlarını temizle (Admin only)"""
    from app.repositories.vcenter_repository import VCenterRepository
    from sqlalchemy import text
    from datetime import datetime
    
    vcenter_repo = VCenterRepository(db)
    duplicates = vcenter_repo.find_duplicate_vcenters()
    cleaned_count = 0
    cleaned_details = []
    
    if not duplicates:
        return {
            "status": "success",
            "message": "Duplicate vCenter kaydı bulunamadı",
            "cleaned_count": 0,
        }
    
    logger.info(f"Duplicate vCenter kayıtları bulundu: {len(duplicates)} çift")
    for old_vc, new_vc in duplicates:
        # En son sync edilmiş olanı tut, diğerini sil
        old_sync = old_vc.last_sync or datetime.min.replace(tzinfo=old_vc.last_sync.tzinfo if old_vc.last_sync else None)
        new_sync = new_vc.last_sync or datetime.min.replace(tzinfo=new_vc.last_sync.tzinfo if new_vc.last_sync else None)
        
        if old_sync < new_sync:
            # new_vc daha yeni, old_vc'yi sil
            db.execute(
                text("UPDATE vms SET vcenter_id = :new_id WHERE vcenter_id = :old_id"),
                {"new_id": new_vc.id, "old_id": old_vc.id}
            )
            vcenter_repo.delete(old_vc.id)
            cleaned_count += 1
            cleaned_details.append({
                "deleted": {"id": old_vc.id, "hostname": old_vc.hostname, "environment_name": old_vc.environment_name},
                "kept": {"id": new_vc.id, "hostname": new_vc.hostname, "environment_name": new_vc.environment_name}
            })
            logger.info(f"Duplicate vCenter silindi: {old_vc.id} ({old_vc.hostname}) -> {new_vc.id} ({new_vc.hostname})")
        else:
            # old_vc daha yeni, new_vc'yi sil
            db.execute(
                text("UPDATE vms SET vcenter_id = :old_id WHERE vcenter_id = :new_id"),
                {"old_id": old_vc.id, "new_id": new_vc.id}
            )
            vcenter_repo.delete(new_vc.id)
            cleaned_count += 1
            cleaned_details.append({
                "deleted": {"id": new_vc.id, "hostname": new_vc.hostname, "environment_name": new_vc.environment_name},
                "kept": {"id": old_vc.id, "hostname": old_vc.hostname, "environment_name": old_vc.environment_name}
            })
            logger.info(f"Duplicate vCenter silindi: {new_vc.id} ({new_vc.hostname}) -> {old_vc.id} ({old_vc.hostname})")
    
    db.commit()
    logger.info(f"Duplicate temizlik tamamlandı: {cleaned_count} kayıt silindi")
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id if current_user.id <= 1000000 else None,
        action="vcenter_duplicates_cleaned",
        resource_type="vcenter",
        details={
            "cleaned_count": cleaned_count,
            "cleaned_details": cleaned_details,
            "username": current_user.username,
        },
    )
    
    return {
        "status": "success",
        "message": f"{cleaned_count} duplicate vCenter kaydı temizlendi",
        "cleaned_count": cleaned_count,
        "cleaned_details": cleaned_details,
    }


@router.post("/{vcenter_id}/sync")
async def sync_single_vcenter(
    vcenter_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Tek bir vCenter'dan VM'leri senkronize et (Admin only)"""
    from app.services.vm_service import VMService
    
    vcenter_service = VCenterService(db)
    vcenter = vcenter_service.get_vcenter_by_id(vcenter_id)
    
    if not vcenter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="vCenter bulunamadı",
        )
    
    try:
        vm_service = VMService(db)
        count = vm_service.sync_vms_from_vcenter(vcenter_id)
        # Sync sonrası dashboard cache'lerini hedefli temizle ve async refresh tetikle.
        # Böylece bir sonraki dashboard isteği güncel DB verisini okur.
        try:
            cache_service = DashboardCacheService(db)
            cache_service.invalidate_dashboard_read_caches(
                include_connection_statuses=True,
                include_materialized_variants=True,
            )
            cache_service.trigger_summaries_refresh()
            cache_service.trigger_alarm_counts_refresh()
            logger.info(f"Dashboard cache invalidation completed after VM sync for vCenter ID: {vcenter_id}")
        except Exception as cache_error:
            logger.warning(f"Failed dashboard cache invalidation after VM sync: {cache_error}")
        
        # Audit log
        audit_service = AuditService()
        audit_service.log_action(
            db=db,
            user_id=current_user.id if current_user.id <= 1000000 else None,
            action="vcenter_vm_sync",
            resource_type="vcenter",
            resource_id=str(vcenter_id),
            details={
                "environment_name": vcenter.environment_name,
                "vms_synced": count,
                "username": current_user.username,
            },
        )
        from datetime import datetime
        set_json_cache("vm_list_cache_buster", {"updated_at": datetime.utcnow().isoformat()})
        
        return {
            "status": "success",
            "message": f"{count} VM senkronize edildi",
            "vms_synced": count,
        }
    except Exception as e:
        logger.error(f"vCenter sync error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"VM senkronizasyonu başarısız: {str(e)}",
        )


@router.post("/{vcenter_id}/test-connection")
async def test_vcenter_connection(
    vcenter_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """vCenter bağlantı testi (Admin only)"""
    vcenter_service = VCenterService(db)
    try:
        result = vcenter_service.test_connection(vcenter_id)
        
        if not result:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="vCenter bağlantısı başarısız. Lütfen hostname, port, kullanıcı adı ve şifrenin doğru olduğundan emin olun.",
            )
        
        # Test başarılı - connection status cache'ini güncelle (non-blocking)
        try:
            vcenter = vcenter_service.get_vcenter_by_id(vcenter_id)
            if vcenter:
                # Adapter'dan connection status'ü al
                adapter = vcenter_service.get_adapter(vcenter, use_cache=False)
                try:
                    adapter.connect()
                    status_info = adapter.get_connection_status()
                    adapter.disconnect()
                    
                    # Cache'den mevcut statuses'i al
                    cache_key = "dashboard:connection_statuses:db"
                    cached = get_json_cache(cache_key)
                    statuses = cached.get("data", []) if cached and isinstance(cached, dict) else []
                    
                    # Bu vCenter'ın status'ünü güncelle
                    updated = False
                    for i, status_item in enumerate(statuses):
                        if status_item.get("vcenter_id") == vcenter_id:
                            statuses[i] = {
                                "vcenter_id": vcenter_id,
                                "vcenter_name": vcenter.environment_name or vcenter.hostname,
                                "hostname": vcenter.hostname,
                                "connected": status_info.get("connected", True),
                                "status": status_info.get("status", "Bağlı"),
                                "version": status_info.get("version"),
                            }
                            updated = True
                            break
                    
                    # Eğer statuses'te yoksa ekle
                    if not updated:
                        statuses.append({
                            "vcenter_id": vcenter_id,
                            "vcenter_name": vcenter.environment_name or vcenter.hostname,
                            "hostname": vcenter.hostname,
                            "connected": status_info.get("connected", True),
                            "status": status_info.get("status", "Bağlı"),
                            "version": status_info.get("version"),
                        })
                    
                    # Cache'e yaz
                    from datetime import datetime, timezone
                    payload = {
                        "generated_at": datetime.now(timezone.utc).isoformat(),
                        "data": statuses
                    }
                    set_json_cache(cache_key, payload, ttl_seconds=600)
                except Exception as status_error:
                    logger.warning(f"Failed to update connection status cache after test: {status_error}")
        except Exception as cache_error:
            # Cache güncelleme hatası - kritik değil, sadece log'la
            logger.warning(f"Failed to update connection status cache after test connection: {cache_error}")
        
        return {"status": "success", "message": "Bağlantı başarılı"}
    except ValueError as e:
        # Şifre çözme hatası veya bağlantı hatası gibi kullanıcı dostu hatalar
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        # HTTPException'ı tekrar fırlat
        raise
    except Exception as e:
        # Diğer hatalar
        error_msg = str(e)
        logger.error(f"vCenter test connection unexpected error: {error_msg}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"vCenter bağlantı testi sırasında hata oluştu: {error_msg}",
        )


@router.get("/connection-statuses", response_model=List[dict])
async def get_connection_statuses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tüm vCenter'lar için bağlantı durumlarını getir (Admin/Customer) - SADECE Cache'ten okur
    
    CRITICAL: Bu endpoint her 1 dakikada bir çağrılıyor (frontend health check).
    ASLA canlı vCenter bağlantı denemesi yapılmaz - sadece cache/DB okunur.
    vCenter bağlantı testi sadece Celery periodic task'ları ile yapılır.
    Exception durumunda bile boş liste döndürmeli, HTTPException fırlatmamalı.
    """
    try:
        cache_service = DashboardCacheService(db)
        statuses = cache_service.get_connection_statuses_from_db()
        return statuses if statuses else []
    except Exception as e:
        logger.error(f"get_connection_statuses_from_db failed: {e}", exc_info=True)
        # Fallback: DB'den vCenter kayıtlarını al ve disconnected olarak döndür
        # ASLA canlı bağlantı denemesi yapılmaz
        try:
            from app.repositories.vcenter_repository import VCenterRepository
            vcenter_repo = VCenterRepository(db)
            vcenters = vcenter_repo.get_all(include_inactive=False)
            return [
                {
                    "vcenter_id": vc.id,
                    "vcenter_name": vc.environment_name or vc.hostname or "Unknown",
                    "hostname": vc.hostname or "Unknown",
                    "connected": False,
                    "status": "Durum bilinmiyor",
                    "version": None,
                }
                for vc in vcenters
            ]
        except Exception as e2:
            logger.error(f"Fallback vCenter list from DB failed: {e2}", exc_info=True)
            return []


@router.get("/alarms", response_model=List[dict])
async def get_alarms(
    force_refresh: bool = Query(False, description="Force refresh cache"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tüm vCenter'lar için alarm sayılarını getir (Admin/Customer) - DB'den okur (cache ile)"""
    cache_service = DashboardCacheService(db)
    try:
        if force_refresh:
            # Force refresh: blocking request yerine async refresh job tetikle
            cache_service.trigger_alarm_counts_refresh()
        
        alarms = cache_service.get_alarm_counts_from_db()
        return alarms
    except Exception as e:
        logger.error(f"get_alarm_counts_from_db failed: {e}", exc_info=True)
        # ASLA canlı vCenter bağlantısı yapılmaz - boş liste döndür
        return []


@router.get("/critical-alarms", response_model=List[dict])
async def get_critical_alarms(
    response: Response,
    limit: int = 5,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """En kritik alarm'ları getir (Admin/Customer) - DB/cache'den okur, ASLA canlı vCenter bağlantısı yapmaz
    
    Çoklu vCenter desteği: Tüm vCenter'lardan gelen alarm'lar severity'ye göre sıralanır ve limit uygulanır.
    Her alarm'da vcenter_id ve vcenter_name bilgisi bulunur.
    """
    cache_service = DashboardCacheService(db)
    try:
        # Alarm detaylarını cache'den oku (çoklu vCenter desteği ile)
        # get_critical_alarms_cached() tüm vCenter'lardan alarm'ları toplar, severity'ye göre sıralar ve limit uygular
        cached = cache_service.get_critical_alarms_cached(limit=limit)
        return cached.get("data", [])
    except Exception as e:
        logger.error(f"get_critical_alarms failed: {e}", exc_info=True)
        # ASLA canlı vCenter bağlantısı yapılmaz - boş liste döndür
        return []


@router.get("/alarms/{vcenter_id}/details", response_model=List[dict])
async def get_vcenter_alarm_details(
    vcenter_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Belirli bir vCenter için alarm detaylarını getir.
    Şu an için adapter yalnızca critical ve warning seviyelerini döndürüyor.
    """
    vcenter_service = VCenterService(db)
    try:
        return vcenter_service.get_vcenter_alarm_details(vcenter_id=vcenter_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"get_vcenter_alarm_details failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Alarm detayları alınırken hata oluştu: {str(e)}",
        )


@router.get("/vm-performance-metrics", response_model=List[dict])
async def get_vm_performance_metrics(
    response: Response,
    hours: int = 1,
    limit: int = 10,
    force_refresh: bool = Query(False, description="Force refresh cache"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Son N saat içinde en çok CPU, RAM veya Network kullanan VM'leri getir (Admin/Customer) - DB'den okur"""
    cache_service = DashboardCacheService(db)
    try:
        if force_refresh:
            # Force refresh: blocking request yerine async refresh job tetikle
            cache_service.trigger_performance_metrics_refresh(hours=hours, limit=limit)
        
        metrics = cache_service.get_performance_metrics_from_db(hours=hours, limit=limit)
        
        # X-Generated-At header ekle (cache'ten)
        cache_key = f"dashboard:performance:db:{hours}h:{limit}"
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("generated_at"):
            response.headers["X-Generated-At"] = cached.get("generated_at")
        
        return metrics
    except Exception as e:
        logger.error(f"get_vm_performance_metrics_from_db failed: {e}", exc_info=True)
        # ASLA canlı vCenter bağlantısı yapılmaz - boş liste döndür
        return []


@router.get("/top-talkers", response_model=List[dict])
async def get_top_talkers(
    response: Response,
    limit: int = 10,
    force_refresh: bool = Query(False, description="Force refresh cache"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """En çok kaynak kullanan VM'leri getir (Admin/Customer) - DB'den okur"""
    cache_service = DashboardCacheService(db)
    try:
        if force_refresh:
            # Force refresh: blocking request yerine async refresh job tetikle
            cache_service.trigger_top_talkers_refresh(limit=limit)
        
        talkers = cache_service.get_top_talkers_from_db(limit=limit)
        
        # X-Generated-At header ekle (cache'ten)
        cache_key = f"dashboard:top_talkers:db:{limit}"
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("generated_at"):
            response.headers["X-Generated-At"] = cached.get("generated_at")
        
        return talkers
    except Exception as e:
        logger.error(f"get_top_talkers_from_db failed: {e}", exc_info=True)
        # ASLA canlı vCenter bağlantısı yapılmaz - boş liste döndür
        return []

