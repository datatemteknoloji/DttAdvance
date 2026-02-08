"""ISO Upload Service - vCenter'a ISO dosyası upload işlemleri"""
import os
import tempfile
import shutil
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from app.models.vm import VM
from app.models.vcenter import VCenter
from app.services.vm_service import VMService
from app.services.vcenter_service import VCenterService
from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
from app.core.logging import get_logger
import threading

logger = get_logger(__name__)

# In-memory progress tracking (production'da Redis kullanılabilir)
upload_progress: Dict[str, Dict[str, Any]] = {}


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
            # Path formatını kontrol et: datastore1/ISOS formatında olmalı
            normalized = self._normalize_iso_path(iso_path)
            if not normalized:
                return False
            
            # Datastore adı ve path'i parse et
            parts = normalized.split('/', 1)
            if len(parts) < 1:
                return False
            
            # Datastore adı geçerli olmalı (boş olmamalı)
            datastore_name = parts[0]
            if not datastore_name:
                return False
            
            # HTTP upload için format kontrolü yeterli
            # Gerçek datastore kontrolü upload sırasında yapılacak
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
        """ISO dosyasını vCenter'a upload et (background thread)"""
        logger.info(f"Upload thread başladı: upload_id={upload_id}, vm_id={vm_id}, file={iso_file_path}")
        try:
            vm = self.vm_service.vm_repo.get_by_id(vm_id)
            if not vm:
                upload_progress[upload_id] = {
                    "status": "error",
                    "progress": 0,
                    "message": "VM bulunamadı",
                }
                return
            
            # vm.vcenter relationship'i üzerinden doğru vCenter'ı al
            # Çoklu vCenter desteği için her VM kendi vCenter'ının iso_path'ini kullanır
            vcenter = vm.vcenter
            if not vcenter:
                upload_progress[upload_id] = {
                    "status": "error",
                    "progress": 0,
                    "message": "VM'nin vCenter'ı bulunamadı",
                }
                return
            
            # VM ve vCenter bilgilerini thread başlamadan önce al (session kapanmadan önce)
            # SQLAlchemy objelerini thread içinde kullanmak session hatasına neden olur
            vm_name = vm.name
            vm_vm_id = vm.vm_id  # VMware VM ID
            vcenter_id = vcenter.id
            vcenter_name = vcenter.environment_name
            vcenter_iso_path = vcenter.iso_path  # Bu VM'nin vCenter'ının ISO path'i
            vcenter_hostname = vcenter.hostname
            vcenter_port = vcenter.port
            vcenter_username = vcenter.username
            vcenter_encrypted_password = vcenter.encrypted_password
            
            if not vcenter_iso_path:
                upload_progress[upload_id] = {
                    "status": "error",
                    "progress": 0,
                    "message": "vCenter'da ISO path tanımlı değil",
                }
                return
            
            # ISO path kontrolü
            if not self.check_iso_path_exists(vcenter, vcenter_iso_path):
                upload_progress[upload_id] = {
                    "status": "error",
                    "progress": 0,
                    "message": "Target vCenter üzerinde ISO Path bulunamadı, admin ile iletişime geçin",
                }
                return

            # Kullanıcı tarafından girilen path'i normalleştir
            normalized_iso_dir = self._normalize_iso_path(vcenter_iso_path)
            if not normalized_iso_dir:
                upload_progress[upload_id] = {
                    "status": "error",
                    "progress": 0,
                    "message": "Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName formatını kullanın.",
                }
                return
            
            # Upload işlemini başlat
            # upload_progress'e vm_id ve user_id ekle (cancel ve audit log için)
            upload_progress[upload_id] = {
                "status": "uploading",
                "progress": 0,
                "message": "Upload başlatıldı...",
                "vm_id": vm_id,
                "user_id": user_id,
                "vm_name": vm_name,
                "iso_filename": iso_filename,
            }
            
            # vCenter HTTP API kullanarak upload et (SSH gerektirmez)
            # vCenter bilgilerini kullanarak adapter oluştur (vCenter objesi kullanmadan)
            from app.core.security import decrypt_secret
            from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
            vcenter_password = decrypt_secret(vcenter_encrypted_password)
            adapter = PyVmomiAdapter(
                hostname=vcenter_hostname,
                port=vcenter_port,
                username=vcenter_username,
                password=vcenter_password,
            )
            
            # vCenter'a bağlan
            if not adapter.connect():
                upload_progress[upload_id] = {
                    "status": "error",
                    "progress": 0,
                    "message": "vCenter'a bağlanılamadı",
                }
                return
            
            try:
                # Datastore adı ve path'i parse et
                # Format 1: datastore1/ISOS -> datastore_name="datastore1", file_path="ISOS/filename.iso"
                # Format 2: ISOS (sadece klasör adı) -> VM'den datastore adını al
                parts = normalized_iso_dir.split('/', 1)
                if len(parts) < 1:
                    upload_progress[upload_id] = {
                        "status": "error",
                        "progress": 0,
                        "message": "Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName veya ISODirectoryName formatını kullanın.",
                    }
                    return
                
                # Eğer path'te "/" yoksa (sadece klasör adı), VM'den datastore adını al
                if len(parts) == 1:
                    # Sadece klasör adı var, VM'den datastore adını al
                    directory_path = parts[0]
                    # VM'den datastore adını al
                    vm_obj = adapter._get_vm_by_id(vm_vm_id)
                    if not vm_obj:
                        upload_progress[upload_id] = {
                            "status": "error",
                            "progress": 0,
                            "message": "VM bulunamadı, datastore adı alınamadı",
                        }
                        return
                    
                    # VM'nin datastore'unu bul
                    datastores = vm_obj.datastore
                    if not datastores or len(datastores) == 0:
                        upload_progress[upload_id] = {
                            "status": "error",
                            "progress": 0,
                            "message": "VM'nin datastore'u bulunamadı",
                        }
                        return
                    
                    # İlk datastore'u kullan
                    datastore_name = datastores[0].name
                    logger.info(f"VM'den datastore adı alındı: {datastore_name}")
                else:
                    # datastore1/ISOS formatı
                    datastore_name = parts[0]
                    directory_path = parts[1] if len(parts) > 1 else ""
                
                # Hedef dosya path'ini oluştur
                if directory_path:
                    target_file_path = f"{directory_path}/{iso_filename}"
                else:
                    target_file_path = iso_filename
                
                # Progress callback
                def progress_callback(sent: int, total: int):
                    if total > 0:
                        progress = int((sent / total) * 100)
                        upload_progress[upload_id] = {
                            "status": "uploading",
                            "progress": progress,
                            "message": f"Upload ediliyor... {progress}%",
                        }
                
                # Cancel kontrolü - upload başlamadan önce kontrol et
                if upload_id in upload_progress and upload_progress[upload_id]["status"] == "cancelled":
                    logger.info(f"Upload iptal edildi (başlamadan önce): {upload_id}")
                    return
                
                # HTTP üzerinden upload et
                upload_success = adapter.upload_file_to_datastore(
                    datastore_name=datastore_name,
                    file_path=target_file_path,
                    local_file_path=iso_file_path,
                    progress_callback=progress_callback,
                )
                
                # Cancel kontrolü - upload sırasında kontrol et
                if upload_id in upload_progress and upload_progress[upload_id]["status"] == "cancelled":
                    logger.info(f"Upload iptal edildi (upload sırasında): {upload_id}")
                    return
                
                if not upload_success:
                    raise Exception("Upload başarısız oldu")
                
                upload_progress[upload_id] = {
                    "status": "completed",
                    "progress": 100,
                    "message": f"ISO dosyası başarıyla upload edildi: {iso_filename}",
                    "vm_id": vm_id,
                    "user_id": user_id,
                    "vm_name": vm_name,  # Saklanan değer
                    "iso_filename": iso_filename,
                }
                
                # Audit log - başarılı upload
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
                                "vm_name": vm_name,  # Saklanan değer
                                "vcenter_id": vcenter_id,  # Saklanan değer
                                "vcenter_name": vcenter_name,  # Saklanan değer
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
            
        except Exception as e:
            error_msg = str(e)
            logger.error(f"ISO upload hatası: {e}", exc_info=True)
            
            # Hata mesajını daha açıklayıcı hale getir
            if "Unable to connect" in error_msg or "port 22" in error_msg or "Connection refused" in error_msg:
                user_friendly_msg = "vCenter'a bağlanılamadı. Lütfen vCenter hostname ve port bilgilerini kontrol edin."
            elif "Authentication failed" in error_msg or "password" in error_msg.lower() or "401" in error_msg or "403" in error_msg:
                user_friendly_msg = "vCenter'a kimlik doğrulama başarısız. Lütfen vCenter kullanıcı adı ve şifresini kontrol edin."
            elif "No such file or directory" in error_msg or "404" in error_msg or "not found" in error_msg.lower():
                user_friendly_msg = "ISO path veya datastore bulunamadı. Lütfen vCenter'da belirtilen ISO path'in mevcut olduğundan emin olun."
            elif "Datastore" in error_msg and "bulunamadı" in error_msg.lower():
                user_friendly_msg = f"Datastore bulunamadı. Lütfen ISO path'inde belirtilen datastore adının doğru olduğundan emin olun."
            else:
                user_friendly_msg = f"Upload hatası: {error_msg}"
            
            upload_progress[upload_id] = {
                "status": "error",
                "progress": 0,
                "message": user_friendly_msg,
            }
            
            # Audit log - hata durumu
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
        finally:
            # Geçici dosyayı temizle
            try:
                if os.path.exists(iso_file_path):
                    os.remove(iso_file_path)
            except Exception as e:
                logger.warning(f"Geçici dosya temizlenemedi: {e}")
    
    def _upload_progress_callback(self, upload_id: str):
        """SCP upload progress callback"""
        def callback(filename, size, sent):
            if size > 0:
                progress = int((sent / size) * 100)
                if upload_id in upload_progress:
                    upload_progress[upload_id]["progress"] = progress
                    upload_progress[upload_id]["message"] = f"Upload ediliyor... {progress}%"
        return callback
    
    def get_upload_progress(self, upload_id: str) -> Optional[Dict[str, Any]]:
        """Upload progress bilgisini getir"""
        return upload_progress.get(upload_id)
    
    def cancel_upload(self, upload_id: str) -> bool:
        """Upload işlemini iptal et"""
        if upload_id in upload_progress:
            current_status = upload_progress[upload_id]["status"]
            if current_status in ["uploading", "started"]:
                # Mevcut bilgileri koru
                progress_info = upload_progress[upload_id].copy()
                upload_progress[upload_id] = {
                    "status": "cancelled",
                    "progress": progress_info.get("progress", 0),
                    "message": "Upload işlemi iptal edildi",
                    "vm_id": progress_info.get("vm_id"),
                    "user_id": progress_info.get("user_id"),
                    "vm_name": progress_info.get("vm_name"),
                    "iso_filename": progress_info.get("iso_filename"),
                }
                logger.info(f"Upload iptal edildi: {upload_id}")
                return True
        return False

    def list_available_isos_for_vm(self, vm_id: int) -> List[Dict[str, Any]]:
        """
        Belirli bir VM için vCenter ISO path altındaki mevcut ISO dosyalarını listele.
        """
        vm = self.vm_service.vm_repo.get_by_id(vm_id)
        if not vm:
            raise ValueError("VM bulunamadı")

        # vm.vcenter relationship'i üzerinden doğru vCenter'ı al
        # Çoklu vCenter desteği için her VM kendi vCenter'ının iso_path'ini kullanır
        vcenter = vm.vcenter
        if not vcenter:
            raise ValueError("VM'nin vCenter'ı bulunamadı")

        vcenter_iso_path = vcenter.iso_path  # Bu VM'nin vCenter'ının ISO path'i
        if not vcenter_iso_path:
            raise ValueError("vCenter'da ISO path tanımlı değil")

        # ISO path formatını doğrula
        if not self.check_iso_path_exists(vcenter, vcenter_iso_path):
            raise ValueError("Target vCenter üzerinde ISO Path bulunamadı, admin ile iletişime geçin")

        # Path'i normalize et
        normalized_iso_dir = self._normalize_iso_path(vcenter_iso_path)
        if not normalized_iso_dir:
            raise ValueError("Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName formatını kullanın.")

        # vCenter bağlantısı için bilgiler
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
            # Datastore adı ve klasör yolunu parse et
            parts = normalized_iso_dir.split("/", 1)
            if len(parts) < 1:
                raise ValueError(
                    "Geçersiz ISO path formatı. Lütfen DataStoreName/ISODirectoryName veya ISODirectoryName formatını kullanın."
                )

            vm_vm_id = vm.vm_id  # VMware VM ID

            if len(parts) == 1:
                # Sadece klasör adı var, VM'den datastore adını al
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
                # datastore1/ISOS formatı
                datastore_name = parts[0]
                directory_path = parts[1] if len(parts) > 1 else ""

            iso_files = adapter.list_iso_files(datastore_name=datastore_name, directory_path=directory_path)
            return iso_files
        finally:
            adapter.disconnect()

