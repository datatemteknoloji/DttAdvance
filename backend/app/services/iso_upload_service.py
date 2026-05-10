"""ISO Upload Service - vCenter'a ISO dosyası upload işlemleri.

Progress state Redis'te tutulur. Dalga 1 öncesinde process-local bir
dict ile yapıldığı için ``--workers 4`` ile çalışan FastAPI'da progress
polling rastgele worker'a düşüp 200/404 alternation üretiyordu. Dalga 2
ile tüm worker'lar aynı Redis key namespace'ini paylaşır:
``iso_upload:progress:{upload_id}`` ve ``iso_upload:cancel:{upload_id}``.
"""
import os
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from app.models.vm import VM
from app.models.vcenter import VCenter
from app.services.vm_service import VMService
from app.services.vcenter_service import VCenterService
from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
from app.services.cache_service import (
    set_json_cache,
    get_json_cache,
    delete_json_cache,
)
from app.core.logging import get_logger

logger = get_logger(__name__)

# Redis namespace'leri. Progress finalize olduktan sonra UI'nın
# (3 sn'lik kısa görüntüleme penceresi) okuyabilmesi için kısa bir TTL
# tutuyoruz; cancel flag'ı sadece in-flight upload'ı durdurmak için var,
# ona daha kısa TTL veriyoruz.
PROGRESS_KEY_PREFIX = "iso_upload:progress:"
CANCEL_KEY_PREFIX = "iso_upload:cancel:"
PROGRESS_TTL_SECONDS = 3600  # 1 saat: tamamlanan/hatalı kayıtlar bu süre sonra kendiliğinden silinir
CANCEL_TTL_SECONDS = 600     # 10 dk: cancel flag'ı upload süresinden uzun yaşamasın


def _progress_key(upload_id: str) -> str:
    return f"{PROGRESS_KEY_PREFIX}{upload_id}"


def _cancel_key(upload_id: str) -> str:
    return f"{CANCEL_KEY_PREFIX}{upload_id}"


def _set_progress(upload_id: str, payload: Dict[str, Any]) -> None:
    """Worker'lar arası paylaşılabilen Redis state'e progress yaz.

    Final status'lar (completed/error/cancelled) da Redis'te yazılı
    kalsın diye TTL'i her yazımda yeniliyoruz; UI kullanıcıya snackbar
    gösterip kayıt context'ten düşene kadar 200 dönüş alabilsin.
    """
    set_json_cache(_progress_key(upload_id), payload, ttl_seconds=PROGRESS_TTL_SECONDS)


def _get_progress(upload_id: str) -> Optional[Dict[str, Any]]:
    return get_json_cache(_progress_key(upload_id))


def _clear_progress(upload_id: str) -> None:
    delete_json_cache(_progress_key(upload_id))


def _request_cancel(upload_id: str) -> None:
    set_json_cache(_cancel_key(upload_id), {"requested": True}, ttl_seconds=CANCEL_TTL_SECONDS)


def _is_cancel_requested(upload_id: str) -> bool:
    flag = get_json_cache(_cancel_key(upload_id))
    return bool(flag and flag.get("requested"))


def _clear_cancel(upload_id: str) -> None:
    delete_json_cache(_cancel_key(upload_id))


class ISOUploadService:
    def __init__(self, db: Session):
        self.db = db
        self.vm_service = VMService(db)
        self.vcenter_service = VCenterService(db)

    def _normalize_iso_path(self, iso_path: str) -> str:
        """
        Kullanıcının girdiği ISO path'ini ESXi üzerinde kullanılabilir forma çevir.

        Desteklenen formatlar:
        - Tam VMFS path: /vmfs/volumes/datastore1/ISOS
        - Kısa format: datastore1/ISOS  (DataStoreName/ISODirectoryName)
        - Sadece datastore adı: datastore1  -> /vmfs/volumes/datastore1
        """
        if not iso_path:
            return ""

        iso_path = iso_path.strip()

        # Zaten tam VMFS path ise aynen kullan
        if iso_path.startswith("/vmfs/volumes/"):
            return iso_path.rstrip("/")

        # vSphere'in [datastore] folder formatı verilmişse, şimdilik aynen bırak
        # (Bu format doğrudan ESXi dosya sistemi path'i olmadığı için ileride
        #  ekstra bir çeviri gerekebilir. Şimdilik sadece validation için kullanıyoruz.)
        if iso_path.startswith("["):
            return iso_path.rstrip("/")

        # Kısa format: datastore1/ISOS veya sadece datastore1
        # HTTP upload için datastore adı ve path'i ayır
        cleaned = iso_path.lstrip("/").rstrip("/")
        if not cleaned:
            return ""

        # HTTP upload için path'i olduğu gibi döndür (datastore1/ISOS formatında)
        # SCP için VMFS path'e çevirmeye gerek yok
        return cleaned

    def check_iso_path_exists(self, vcenter: VCenter, iso_path: str) -> bool:
        """vCenter'da ISO path'in mevcut olup olmadığını kontrol et"""
        if not iso_path:
            return False

        try:
            normalized = self._normalize_iso_path(iso_path)
            if not normalized:
                return False

            parts = normalized.split('/', 1)
            if len(parts) < 1:
                return False

            datastore_name = parts[0]
            if not datastore_name:
                return False

            # HTTP upload için format kontrolü yeterli;
            # gerçek datastore varlığı upload sırasında doğrulanır.
            return True
        except Exception as e:
            logger.error(f"ISO path kontrolü başarısız: {e}")
            return False

    def upload_iso_to_vcenter(
        self,
        vm_id: int,
        iso_file_path: str,
        iso_filename: str,
        upload_id: str,
        user_id: int | None = None,
    ) -> None:
        """ISO dosyasını vCenter'a upload et (background thread)."""
        logger.info(f"Upload thread başladı: upload_id={upload_id}, vm_id={vm_id}, file={iso_file_path}")
        try:
            vm = self.vm_service.vm_repo.get_by_id(vm_id)
            if not vm:
                _set_progress(upload_id, {
                    "status": "error",
                    "progress": 0,
                    "message": "VM bulunamadı",
                })
                return

            vcenter = vm.vcenter
            if not vcenter:
                _set_progress(upload_id, {
                    "status": "error",
                    "progress": 0,
                    "message": "VM'nin vCenter'ı bulunamadı",
                })
                return

            # SQLAlchemy objelerini thread içinde kullanmak session hatasına neden olur,
            # gerekli alanları lokal değişkenlere kopyala.
            vm_name = vm.name
            vm_vm_id = vm.vm_id
            vcenter_id = vcenter.id
            vcenter_name = vcenter.environment_name
            vcenter_iso_path = vcenter.iso_path
            vcenter_hostname = vcenter.hostname
            vcenter_port = vcenter.port
            vcenter_username = vcenter.username
            vcenter_encrypted_password = vcenter.encrypted_password

            if not vcenter_iso_path:
                _set_progress(upload_id, {
                    "status": "error",
                    "progress": 0,
                    "message": "vCenter'da ISO path tanımlı değil",
                })
                return

            if not self.check_iso_path_exists(vcenter, vcenter_iso_path):
                _set_progress(upload_id, {
                    "status": "error",
                    "progress": 0,
                    "message": "Target vCenter üzerinde ISO Path bulunamadı, admin ile iletişime geçin",
                })
                return

            normalized_iso_dir = self._normalize_iso_path(vcenter_iso_path)
            if not normalized_iso_dir:
                _set_progress(upload_id, {
                    "status": "error",
                    "progress": 0,
                    "message": "Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName formatını kullanın.",
                })
                return

            # Initial upload state. vm_id/user_id audit/cancel akışları için saklanır.
            _set_progress(upload_id, {
                "status": "uploading",
                "progress": 0,
                "message": "Upload başlatıldı...",
                "vm_id": vm_id,
                "user_id": user_id,
                "vm_name": vm_name,
                "iso_filename": iso_filename,
            })

            from app.core.security import decrypt_secret
            vcenter_password = decrypt_secret(vcenter_encrypted_password)
            adapter = PyVmomiAdapter(
                hostname=vcenter_hostname,
                port=vcenter_port,
                username=vcenter_username,
                password=vcenter_password,
            )

            if not adapter.connect():
                _set_progress(upload_id, {
                    "status": "error",
                    "progress": 0,
                    "message": "vCenter'a bağlanılamadı",
                    "vm_id": vm_id,
                    "user_id": user_id,
                    "vm_name": vm_name,
                    "iso_filename": iso_filename,
                })
                return

            try:
                parts = normalized_iso_dir.split('/', 1)
                if len(parts) < 1:
                    _set_progress(upload_id, {
                        "status": "error",
                        "progress": 0,
                        "message": "Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName veya ISODirectoryName formatını kullanın.",
                    })
                    return

                if len(parts) == 1:
                    # Sadece klasör adı verilmiş; datastore'u VM'in ilk datastore'undan al.
                    directory_path = parts[0]
                    vm_obj = adapter._get_vm_by_id(vm_vm_id)
                    if not vm_obj:
                        _set_progress(upload_id, {
                            "status": "error",
                            "progress": 0,
                            "message": "VM bulunamadı, datastore adı alınamadı",
                        })
                        return

                    datastores = vm_obj.datastore
                    if not datastores or len(datastores) == 0:
                        _set_progress(upload_id, {
                            "status": "error",
                            "progress": 0,
                            "message": "VM'nin datastore'u bulunamadı",
                        })
                        return

                    datastore_name = datastores[0].name
                    logger.info(f"VM'den datastore adı alındı: {datastore_name}")
                else:
                    # datastore1/ISOS formatı
                    datastore_name = parts[0]
                    directory_path = parts[1] if len(parts) > 1 else ""

                if directory_path:
                    target_file_path = f"{directory_path}/{iso_filename}"
                else:
                    target_file_path = iso_filename

                # Gerçek progress callback. Adapter her chunk'ta çağırır.
                def progress_callback(sent: int, total: int):
                    if total > 0:
                        progress = int((sent / total) * 100)
                        # Tamam görünmesin diye 99'da capla; final 100'ü PUT
                        # tamamen başarılı dönünce aşağıda yazıyoruz.
                        if progress >= 100 and sent < total:
                            progress = 99
                        _set_progress(upload_id, {
                            "status": "uploading",
                            "progress": progress,
                            "message": f"Upload ediliyor... {progress}%",
                            "vm_id": vm_id,
                            "user_id": user_id,
                            "vm_name": vm_name,
                            "iso_filename": iso_filename,
                        })

                # Cancel kontrolü adapter içinde her N chunk'ta bir çağrılır;
                # in-flight PUT bile durdurulabilir.
                def cancel_check() -> bool:
                    return _is_cancel_requested(upload_id)

                # Upload başlamadan önce cancel kontrolü.
                if cancel_check():
                    logger.info(f"Upload iptal edildi (başlamadan önce): {upload_id}")
                    _set_progress(upload_id, {
                        "status": "cancelled",
                        "progress": 0,
                        "message": "Upload işlemi iptal edildi",
                        "vm_id": vm_id,
                        "user_id": user_id,
                        "vm_name": vm_name,
                        "iso_filename": iso_filename,
                    })
                    return

                upload_success = adapter.upload_file_to_datastore(
                    datastore_name=datastore_name,
                    file_path=target_file_path,
                    local_file_path=iso_file_path,
                    progress_callback=progress_callback,
                    cancel_check=cancel_check,
                )

                # PUT yarıda iken cancel'a basıldıysa adapter UploadCancelledError fırlatır;
                # buraya geldiyse upload bitti demektir.

                if not upload_success:
                    raise Exception("Upload başarısız oldu")

                _set_progress(upload_id, {
                    "status": "completed",
                    "progress": 100,
                    "message": f"ISO dosyası başarıyla upload edildi: {iso_filename}",
                    "vm_id": vm_id,
                    "user_id": user_id,
                    "vm_name": vm_name,
                    "iso_filename": iso_filename,
                })

                if user_id:
                    try:
                        from app.core.audit import AuditService
                        audit_service = AuditService()
                        audit_service.log_action(
                            db=self.db,
                            user_id=user_id,
                            action="iso_upload_completed",
                            resource_type="vm",
                            resource_id=str(vm_id),
                            details={
                                "vm_name": vm_name,
                                "vcenter_id": vcenter_id,
                                "vcenter_name": vcenter_name,
                                "iso_filename": iso_filename,
                                "datastore_name": datastore_name,
                                "iso_path": target_file_path,
                                "upload_id": upload_id,
                            },
                        )
                        logger.info(f"Audit log yazıldı: iso_upload_completed, user_id={user_id}, vm_id={vm_id}")
                    except Exception as audit_error:
                        logger.error(f"Audit log yazılamadı: {audit_error}", exc_info=True)
                else:
                    logger.warning(f"Audit log yazılamadı: user_id None")

            finally:
                adapter.disconnect()
                _clear_cancel(upload_id)

        except Exception as e:
            error_msg = str(e)
            # Adapter cancel ile fırlatırsa özel mesajla yakala; diğer her şey "error".
            if error_msg.startswith("UPLOAD_CANCELLED"):
                logger.info(f"Upload iptal edildi (adapter): {upload_id}")
                progress_info = _get_progress(upload_id) or {}
                _set_progress(upload_id, {
                    "status": "cancelled",
                    "progress": progress_info.get("progress", 0),
                    "message": "Upload işlemi iptal edildi",
                    "vm_id": progress_info.get("vm_id", vm_id),
                    "user_id": progress_info.get("user_id", user_id),
                    "vm_name": progress_info.get("vm_name", iso_filename),
                    "iso_filename": progress_info.get("iso_filename", iso_filename),
                })
                _clear_cancel(upload_id)
                return

            logger.error(f"ISO upload hatası: {e}", exc_info=True)

            if "Unable to connect" in error_msg or "port 22" in error_msg or "Connection refused" in error_msg:
                user_friendly_msg = "vCenter'a bağlanılamadı. Lütfen vCenter hostname ve port bilgilerini kontrol edin."
            elif "Authentication failed" in error_msg or "password" in error_msg.lower() or "401" in error_msg or "403" in error_msg:
                user_friendly_msg = "vCenter'a kimlik doğrulama başarısız. Lütfen vCenter kullanıcı adı ve şifresini kontrol edin."
            elif "No such file or directory" in error_msg or "404" in error_msg or "not found" in error_msg.lower():
                user_friendly_msg = "ISO path veya datastore bulunamadı. Lütfen vCenter'da belirtilen ISO path'in mevcut olduğundan emin olun."
            elif "Datastore" in error_msg and "bulunamadı" in error_msg.lower():
                user_friendly_msg = "Datastore bulunamadı. Lütfen ISO path'inde belirtilen datastore adının doğru olduğundan emin olun."
            else:
                user_friendly_msg = f"Upload hatası: {error_msg}"

            _set_progress(upload_id, {
                "status": "error",
                "progress": 0,
                "message": user_friendly_msg,
                "vm_id": vm_id,
                "user_id": user_id,
                "vm_name": iso_filename,
                "iso_filename": iso_filename,
            })

            if user_id:
                try:
                    from app.core.audit import AuditService
                    audit_service = AuditService()
                    audit_service.log_action(
                        db=self.db,
                        user_id=user_id,
                        action="iso_upload_failed",
                        resource_type="vm",
                        resource_id=str(vm_id),
                        details={
                            "vm_id": vm_id,
                            "iso_filename": iso_filename,
                            "error": error_msg,
                            "upload_id": upload_id,
                        },
                    )
                except Exception as audit_error:
                    logger.error(f"Audit log yazılamadı: {audit_error}")
            _clear_cancel(upload_id)
        finally:
            try:
                if os.path.exists(iso_file_path):
                    os.remove(iso_file_path)
            except Exception as e:
                logger.warning(f"Geçici dosya temizlenemedi: {e}")

    def get_upload_progress(self, upload_id: str) -> Optional[Dict[str, Any]]:
        """Upload progress bilgisini Redis'ten getir."""
        return _get_progress(upload_id)

    def cancel_upload(self, upload_id: str) -> bool:
        """Upload işlemini iptal et.

        Cancel flag'ı Redis'e yazılır; arka plandaki upload thread bunu
        bir sonraki chunk kontrolünde görüp PUT'u keser.
        """
        progress = _get_progress(upload_id)
        if not progress:
            return False

        current_status = progress.get("status")
        if current_status not in ["uploading", "started"]:
            return False

        _request_cancel(upload_id)
        # UI hemen geri bildirim alabilsin diye optimistic state yaz;
        # kesin "cancelled" durumu thread bittiğinde set ediliyor.
        _set_progress(upload_id, {
            "status": "cancelled",
            "progress": progress.get("progress", 0),
            "message": "Upload işlemi iptal ediliyor...",
            "vm_id": progress.get("vm_id"),
            "user_id": progress.get("user_id"),
            "vm_name": progress.get("vm_name"),
            "iso_filename": progress.get("iso_filename"),
        })
        logger.info(f"Upload iptal isteği kaydedildi: {upload_id}")
        return True

    def list_available_isos_for_vm(self, vm_id: int) -> List[Dict[str, Any]]:
        """Belirli bir VM için vCenter ISO path altındaki mevcut ISO dosyalarını listele."""
        vm = self.vm_service.vm_repo.get_by_id(vm_id)
        if not vm:
            raise ValueError("VM bulunamadı")

        vcenter = vm.vcenter
        if not vcenter:
            raise ValueError("VM'nin vCenter'ı bulunamadı")

        vcenter_iso_path = vcenter.iso_path
        if not vcenter_iso_path:
            raise ValueError("vCenter'da ISO path tanımlı değil")

        if not self.check_iso_path_exists(vcenter, vcenter_iso_path):
            raise ValueError("Target vCenter üzerinde ISO Path bulunamadı, admin ile iletişime geçin")

        normalized_iso_dir = self._normalize_iso_path(vcenter_iso_path)
        if not normalized_iso_dir:
            raise ValueError("Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName formatını kullanın.")

        from app.core.security import decrypt_secret

        vcenter_hostname = vcenter.hostname
        vcenter_port = vcenter.port
        vcenter_username = vcenter.username
        vcenter_encrypted_password = vcenter.encrypted_password
        vcenter_password = decrypt_secret(vcenter_encrypted_password)

        adapter = PyVmomiAdapter(
            hostname=vcenter_hostname,
            port=vcenter_port,
            username=vcenter_username,
            password=vcenter_password,
        )

        if not adapter.connect():
            raise ValueError("vCenter'a bağlanılamadı")

        try:
            parts = normalized_iso_dir.split("/", 1)
            if len(parts) < 1:
                raise ValueError(
                    "Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName veya ISODirectoryName formatını kullanın."
                )

            vm_vm_id = vm.vm_id

            if len(parts) == 1:
                directory_path = parts[0]
                vm_obj = adapter._get_vm_by_id(vm_vm_id)
                if not vm_obj:
                    raise ValueError("VM bulunamadı, datastore adı alınamadı")

                datastores = vm_obj.datastore
                if not datastores or len(datastores) == 0:
                    raise ValueError("VM'nin datastore'u bulunamadı")

                datastore_name = datastores[0].name
                logger.info(f"[ISO List] VM'den datastore adı alındı: {datastore_name}")
            else:
                datastore_name = parts[0]
                directory_path = parts[1] if len(parts) > 1 else ""

            iso_files = adapter.list_iso_files(datastore_name=datastore_name, directory_path=directory_path)
            return iso_files
        finally:
            adapter.disconnect()
