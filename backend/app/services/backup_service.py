"""
Backup Service - Enhanced Version
PostgreSQL veritabanları için geliştirilmiş backup/restore işlemleri
"""
import subprocess
import gzip
import io
import hashlib
import json
import os
import tempfile
import base64
from typing import List, Dict, Optional, Tuple
from datetime import datetime
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import get_encryption_key
from cryptography.fernet import Fernet

logger = get_logger(__name__)

# Veritabanı konfigürasyonları
DATABASES = {
    "datacop_db": {
        "host": settings.POSTGRES_HOST,
        "port": settings.POSTGRES_PORT,
        "user": settings.POSTGRES_USER,
        "password": settings.resolved_postgres_password,
        "password_fallbacks": [settings.POSTGRES_PASSWORD],
        "dbname": settings.POSTGRES_DB
    },
    "grafana_db": {
        "host": settings.GRAFANA_DB_HOST,
        "port": settings.GRAFANA_DB_PORT,
        "user": settings.GRAFANA_DB_USER,
        "password": settings.resolved_grafana_db_password,
        "password_fallbacks": [settings.GRAFANA_DB_PASSWORD],
        "dbname": settings.GRAFANA_DB_NAME
    },
    "grafana_vmware_db": {
        "host": settings.GRAFANA_VMWARE_DB_HOST,
        "port": settings.GRAFANA_VMWARE_DB_PORT,
        "user": settings.GRAFANA_VMWARE_DB_USER,
        "password": settings.resolved_grafana_vmware_db_password,
        "password_fallbacks": [settings.GRAFANA_VMWARE_DB_PASSWORD],
        "dbname": settings.POSTGRES_GRAFANA_VMWARE_DB_NAME
    }
}


class BackupService:
    """PostgreSQL veritabanları için geliştirilmiş backup/restore servisi"""
    
    # Backup format seçenekleri
    FORMAT_PLAIN = "plain"  # SQL format (mevcut, geriye uyumlu)
    FORMAT_CUSTOM = "custom"  # Custom format (önerilen, daha hızlı)
    
    @staticmethod
    def list_databases() -> List[Dict[str, str]]:
        """Mevcut veritabanlarının listesini döndürür"""
        return [
            {
                "name": name,
                "host": config["host"],
                "port": config["port"],
                "dbname": config["dbname"],
                "description": BackupService._get_database_description(name)
            }
            for name, config in DATABASES.items()
        ]
    
    @staticmethod
    def _get_database_description(db_name: str) -> str:
        """Veritabanı açıklaması"""
        descriptions = {
            "datacop_db": "Ana uygulama veritabanı",
            "grafana_db": "Grafana Node Exporter veritabanı",
            "grafana_vmware_db": "Grafana VMware veritabanı"
        }
        return descriptions.get(db_name, "Veritabanı")
    
    @staticmethod
    def get_database_config(db_name: str) -> Optional[Dict]:
        """Veritabanı bağlantı bilgilerini döndürür"""
        return DATABASES.get(db_name)

    @staticmethod
    def _database_password_candidates(db_config: Dict) -> List[str]:
        candidates = [db_config.get("password"), *db_config.get("password_fallbacks", [])]
        unique_candidates = []
        for candidate in candidates:
            if candidate and candidate not in unique_candidates:
                unique_candidates.append(candidate)
        return unique_candidates

    @staticmethod
    def _select_working_database_password(db_config: Dict) -> str:
        """Pick the first configured password that can authenticate to PostgreSQL."""
        import psycopg2

        candidates = BackupService._database_password_candidates(db_config)
        if not candidates:
            return ""

        last_error = None
        for candidate in candidates:
            try:
                conn = psycopg2.connect(
                    host=db_config["host"],
                    port=db_config["port"],
                    user=db_config["user"],
                    password=candidate,
                    database=db_config["dbname"],
                    connect_timeout=5,
                )
                conn.close()
                return candidate
            except Exception as e:
                last_error = e

        if last_error:
            logger.warning(f"None of the configured database passwords worked: {last_error}")
        return candidates[0]

    @staticmethod
    def _should_clean_restore(db_name: str, metadata: Optional[Dict], clean_restore: Optional[bool]) -> bool:
        if clean_restore is not None:
            return clean_restore
        if metadata and "clean_restore" in metadata:
            return bool(metadata.get("clean_restore"))

        db_config = BackupService.get_database_config(db_name)
        return bool(db_config and db_config.get("dbname") == settings.POSTGRES_DB)

    @staticmethod
    def _safety_backup_dir() -> str:
        candidates = [
            os.path.join(settings.resolved_backup_dir, "safety-restores"),
            "/app/backup/safety-restores",
            tempfile.gettempdir(),
        ]

        for candidate in candidates:
            try:
                os.makedirs(candidate, exist_ok=True)
                test_file = os.path.join(candidate, ".write-test")
                with open(test_file, "w", encoding="utf-8") as handle:
                    handle.write("ok")
                os.unlink(test_file)
                return candidate
            except Exception as e:
                logger.warning(f"Safety backup directory not writable ({candidate}): {e}")

        raise RuntimeError("No writable directory found for safety backup")

    @staticmethod
    def _create_safety_backup(db_config: Dict) -> str:
        backup_dir = BackupService._safety_backup_dir()
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(
            backup_dir,
            f"{db_config['dbname']}_pre_restore_{timestamp}.dump",
        )
        cmd = [
            "pg_dump",
            "-h", db_config["host"],
            "-p", str(db_config["port"]),
            "-U", db_config["user"],
            "-d", db_config["dbname"],
            "--no-owner",
            "--no-acl",
            "-Fc",
            "-f", backup_path,
        ]
        env = {
            **subprocess.os.environ,
            "PGPASSWORD": db_config["password"],
        }

        logger.info(f"Creating safety backup before clean restore: {backup_path}")
        subprocess.run(cmd, capture_output=True, text=True, check=True, env=env, timeout=7200)
        return backup_path

    @staticmethod
    def _clean_database_schema(db_config: Dict) -> None:
        clean_sql = """
        DO $$
        DECLARE
            schema_name text;
        BEGIN
            FOR schema_name IN
                SELECT nspname
                FROM pg_namespace
                WHERE nspname NOT IN ('pg_catalog', 'information_schema')
                  AND nspname NOT LIKE 'pg_toast%'
            LOOP
                EXECUTE format('DROP SCHEMA IF EXISTS %I CASCADE', schema_name);
            END LOOP;
        END
        $$;
        CREATE SCHEMA IF NOT EXISTS public;
        """
        cmd = [
            "psql",
            "-h", db_config["host"],
            "-p", str(db_config["port"]),
            "-U", db_config["user"],
            "-d", db_config["dbname"],
            "-v", "ON_ERROR_STOP=1",
            "-c", clean_sql,
        ]
        env = {
            **subprocess.os.environ,
            "PGPASSWORD": db_config["password"],
        }

        logger.warning(f"Clean restore enabled: dropping schemas in database {db_config['dbname']}")
        subprocess.run(cmd, capture_output=True, text=True, check=True, env=env, timeout=7200)

    @staticmethod
    def _prepare_clean_restore(db_name: str, db_config: Dict, metadata: Optional[Dict], clean_restore: Optional[bool]) -> Dict[str, any]:
        enabled = BackupService._should_clean_restore(db_name, metadata, clean_restore)
        result = {
            "enabled": enabled,
            "safety_backup_path": None,
            "schema_cleaned": False,
        }
        if not enabled:
            return result

        if db_config.get("dbname") != settings.POSTGRES_DB:
            raise ValueError("Clean restore is only allowed for the main application database")

        result["safety_backup_path"] = BackupService._create_safety_backup(db_config)
        BackupService._clean_database_schema(db_config)
        result["schema_cleaned"] = True
        return result

    @staticmethod
    def _apply_post_import_checks(db_name: str, result: Dict[str, any]) -> Dict[str, any]:
        """Run application DB checks that must happen after restore/import."""
        if result.get("success") is False:
            return result

        db_config = BackupService.get_database_config(db_name)
        if not db_config or db_config.get("dbname") != settings.POSTGRES_DB:
            return result

        try:
            from app.services.migration_reconciliation_service import MigrationReconciliationService

            reconciliation = MigrationReconciliationService.reconcile_after_restore()
            stats = result.setdefault("stats", {})
            stats["migration_reconciliation"] = reconciliation

            if not reconciliation.get("success"):
                errors = result.setdefault("errors", [])
                errors.extend(reconciliation.get("errors", []))
                result["error_count"] = len(errors)
                result["success"] = False
                result["message"] = (
                    f"{result.get('message', 'Import tamamlandı')}; "
                    "post-restore migration doğrulaması başarısız oldu"
                )
            elif reconciliation.get("status") in {"upgraded", "reconciled"}:
                warnings = result.setdefault("warnings", [])
                warnings.append(
                    f"Post-restore migration reconciliation completed: {reconciliation.get('status')}"
                )
                result["message"] = (
                    f"{result.get('message', 'Import tamamlandı')}; "
                    "migration kontrolü tamamlandı"
                )

            return result
        except Exception as e:
            logger.error(f"Post-import migration reconciliation failed for {db_name}: {e}", exc_info=True)
            errors = result.setdefault("errors", [])
            errors.append(f"Post-import migration reconciliation failed: {str(e)}")
            result["error_count"] = len(errors)
            result["success"] = False
            result["message"] = (
                f"{result.get('message', 'Import tamamlandı')}; "
                "post-restore migration kontrolü çalıştırılamadı"
            )
            return result
    
    @staticmethod
    def detect_backup_format(backup_data: bytes) -> str:
        """
        Backup dosyasının formatını dosya içeriğinden tespit et
        
        Args:
            backup_data: Backup dosyası (bytes, decrypt edilmiş)
            
        Returns:
            Format tipi: "custom" veya "plain"
        """
        try:
            # Önce gzip kontrolü yap
            try:
                decompressed = gzip.decompress(backup_data)
                data_to_check = decompressed
            except:
                # Gzip değilse direkt kontrol et
                data_to_check = backup_data
            
            # Custom format kontrolü (PGDMP magic bytes)
            if data_to_check[:5] == b"PGDMP":
                return BackupService.FORMAT_CUSTOM
            
            # Plain format kontrolü (SQL keywords)
            # Genişletilmiş SQL keywords listesi
            sql_keywords = [
                'CREATE', 'INSERT', 'COPY', '--', 'SET', 'SELECT', 'ALTER', 
                'DROP', 'GRANT', 'REVOKE', 'COMMENT', 'BEGIN', 'COMMIT', 
                'ROLLBACK', 'pg_dump', 'PostgreSQL', 'COPY FROM', 'COPY TO',
                'CREATE TABLE', 'CREATE INDEX', 'CREATE SEQUENCE', 'CREATE VIEW',
                'CREATE FUNCTION', 'CREATE TRIGGER', 'CREATE TYPE', 'CREATE SCHEMA'
            ]
            
            # Decode et (hata toleranslı)
            try:
                sql_text = data_to_check.decode('utf-8', errors='ignore')
            except:
                # UTF-8 decode başarısız, latin-1 dene
                try:
                    sql_text = data_to_check.decode('latin-1', errors='ignore')
                except:
                    sql_text = ""
            
            # SQL keywords kontrolü
            sql_text_upper = sql_text.upper()
            has_sql_content = any(keyword.upper() in sql_text_upper for keyword in sql_keywords)
            
            if has_sql_content:
                return BackupService.FORMAT_PLAIN
            
            # Format tespit edilemedi, varsayılan olarak plain döndür
            return BackupService.FORMAT_PLAIN
            
        except Exception as e:
            logger.warning(f"Format detection error: {e}, defaulting to plain")
            return BackupService.FORMAT_PLAIN
    
    @staticmethod
    def export_database(
        db_name: str, 
        format_type: str = FORMAT_CUSTOM,
        compress: bool = True,
        parallel_jobs: int = 1
    ) -> Tuple[bytes, Dict]:
        """
        Veritabanını export et (pg_dump)
        
        Args:
            db_name: Veritabanı adı
            format_type: "plain" (SQL) veya "custom" (binary, önerilen)
            compress: Gzip ile sıkıştır (plain format için)
            parallel_jobs: Parallel backup jobs (custom format için, 1-8 arası)
            
        Returns:
            Tuple[backup_data, metadata]
            - backup_data: Backup dosyası (bytes)
            - metadata: Backup bilgileri (checksum, size, format, etc.)
            
        Raises:
            ValueError: Veritabanı bulunamadı
            subprocess.CalledProcessError: pg_dump hatası
        """
        db_config = BackupService.get_database_config(db_name)
        if not db_config:
            raise ValueError(f"Veritabanı bulunamadı: {db_name}")
        db_config = dict(db_config)
        db_config["password"] = BackupService._select_working_database_password(db_config)
        
        logger.info(f"Exporting database: {db_name} (format: {format_type})")
        
        # pg_dump komutu
        cmd = [
            "pg_dump",
            "-h", db_config["host"],
            "-p", str(db_config["port"]),
            "-U", db_config["user"],
            "-d", db_config["dbname"],
            "--no-owner",
            "--no-acl",
            "--clean",
            "--if-exists",
            "--verbose",  # Progress bilgisi
        ]
        
        # Format seçimi
        if format_type == BackupService.FORMAT_CUSTOM:
            cmd.extend(["-Fc"])  # Custom format (binary)
            if parallel_jobs > 1:
                # Parallel jobs sadece custom format için
                parallel_jobs = max(1, min(8, parallel_jobs))  # 1-8 arası
                cmd.extend(["-j", str(parallel_jobs)])
        else:
            cmd.extend(["-Fp"])  # Plain SQL format
        
        # PGPASSWORD environment variable
        env = {
            **subprocess.os.environ,
            "PGPASSWORD": db_config["password"]
        }
        
        try:
            # pg_dump çıktısını al
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=False,  # Binary output
                check=True,
                env=env,
                timeout=7200  # 2 saat timeout (artırıldı)
            )
            
            backup_data = result.stdout
            
            # Plain format için gzip sıkıştırma
            if format_type == BackupService.FORMAT_PLAIN and compress:
                backup_data = gzip.compress(backup_data, compresslevel=6)
            
            # Backup'ı şifrele (Fernet)
            try:
                key = get_encryption_key()
                f = Fernet(key)
                encrypted_backup = f.encrypt(backup_data)
                # Base64 encode (HTTP transfer için string'e çevir)
                backup_data = base64.b64encode(encrypted_backup)
                is_encrypted = True
                logger.info(f"Backup encrypted successfully for {db_name}")
            except Exception as e:
                logger.error(f"Failed to encrypt backup for {db_name}: {e}", exc_info=True)
                raise Exception(f"Backup encryption failed: {str(e)}")
            
            # Metadata oluştur
            checksum = hashlib.sha256(backup_data).hexdigest()
            metadata = {
                "database_name": db_name,
                "format": format_type,
                "compressed": format_type == BackupService.FORMAT_PLAIN and compress,
                "encrypted": True,  # YENİ
                "encryption_version": "1.0",  # YENİ
                "size": len(backup_data),
                "checksum": checksum,
                "timestamp": datetime.utcnow().isoformat(),
                "parallel_jobs": parallel_jobs if format_type == BackupService.FORMAT_CUSTOM else 1,
                "version": "2.1"  # Encryption eklendi, version artırıldı
            }
            
            logger.info(
                f"Database exported successfully: {db_name}, "
                f"format: {format_type}, size: {len(backup_data)} bytes, "
                f"checksum: {checksum[:16]}..."
            )
            
            return backup_data, metadata
            
        except subprocess.TimeoutExpired:
            logger.error(f"pg_dump timeout for database: {db_name}")
            raise Exception(f"Veritabanı export işlemi zaman aşımına uğradı: {db_name}")
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.decode('utf-8', errors='ignore') if e.stderr else str(e)
            logger.error(f"pg_dump error for database {db_name}: {error_msg}")
            raise Exception(f"Veritabanı export hatası: {error_msg}")
        except Exception as e:
            logger.error(f"Export error for database {db_name}: {str(e)}")
            raise
    
    @staticmethod
    def import_database(
        db_name: str, 
        backup_data: bytes,
        metadata: Optional[Dict] = None,
        parallel_jobs: int = 4,
        verbose: bool = True,
        clean_restore: Optional[bool] = None,
    ) -> Dict[str, any]:
        """
        Veritabanına backup'ı import et
        
        Args:
            db_name: Veritabanı adı
            backup_data: Backup dosyası (bytes)
            metadata: Backup metadata (checksum doğrulama için, opsiyonel)
            parallel_jobs: Parallel restore jobs (custom format için, 1-8 arası)
            verbose: Verbose output
            clean_restore: True ise datacop_db restore öncesi safety backup alıp schema temizler
            
        Returns:
            İşlem sonucu (success, message, errors, warnings, stats)
            
        Raises:
            ValueError: Veritabanı bulunamadı
        """
        db_config = BackupService.get_database_config(db_name)
        if not db_config:
            raise ValueError(f"Veritabanı bulunamadı: {db_name}")
        db_config = dict(db_config)
        db_config["password"] = BackupService._select_working_database_password(db_config)
        
        logger.info(f"Importing database: {db_name}")
        
        # Import başlamadan önce idle transaction'ları temizle (lock sorunlarını önlemek için)
        try:
            import psycopg2
            conn = None
            cur = None
            try:
                conn = psycopg2.connect(
                    host=db_config["host"],
                    port=db_config["port"],
                    user=db_config["user"],
                    password=db_config["password"],
                    database=db_config["dbname"],
                    connect_timeout=5  # 5 saniye timeout
                )
                cur = conn.cursor()
                
                # Import sırasında Lock sorunu yaşamamak için TÜM aktif bağlantıları kes
                # (import işlemi DROP/CREATE yapar, bu sırada diğer bağlantılar lock bekler)
                cur.execute("""
                    SELECT pid, usename, state, application_name, now() - query_start as duration
                    FROM pg_stat_activity
                    WHERE datname = %s
                    AND pid != pg_backend_pid()
                    AND state != 'idle'
                """, (db_config["dbname"],))
                
                active_pids = cur.fetchall()
                if active_pids:
                    logger.warning(f"Found {len(active_pids)} active connections, terminating to prevent lock issues during import...")
                    for pid, usename, state, app_name, duration in active_pids:
                        try:
                            cur.execute("SELECT pg_terminate_backend(%s)", (pid,))
                            result = cur.fetchone()
                            if result and result[0]:
                                logger.info(f"Terminated connection PID {pid} (user={usename}, state={state}, app={app_name})")
                        except Exception as e:
                            logger.warning(f"Failed to terminate PID {pid}: {e}")
                    conn.commit()
                
                # Ayrıca idle in transaction olanları da temizle
                cur.execute("""
                    SELECT pid, now() - query_start as duration
                    FROM pg_stat_activity
                    WHERE datname = %s
                    AND state = 'idle in transaction'
                    AND pid != pg_backend_pid()
                """, (db_config["dbname"],))
                
                idle_pids = cur.fetchall()
                if idle_pids:
                    logger.warning(f"Found {len(idle_pids)} idle in transaction connections, terminating...")
                    for pid, duration in idle_pids:
                        try:
                            cur.execute("SELECT pg_terminate_backend(%s)", (pid,))
                            result = cur.fetchone()
                            if result and result[0]:
                                logger.info(f"Terminated idle transaction PID {pid} (duration: {duration})")
                        except Exception as e:
                            logger.warning(f"Failed to terminate PID {pid}: {e}")
                    conn.commit()
                
                if not active_pids and not idle_pids:
                    logger.debug("No active connections found to clean")
            finally:
                # Connection'ı düzgün kapat
                if cur:
                    try:
                        cur.close()
                    except:
                        pass
                if conn:
                    try:
                        conn.close()
                    except:
                        pass
        except Exception as e:
            logger.warning(f"Failed to clean connections before import: {e}", exc_info=True)
            # Hata durumunda import işlemini devam ettir
        
        # Checksum doğrulama
        if metadata and "checksum" in metadata:
            current_checksum = hashlib.sha256(backup_data).hexdigest()
            if current_checksum != metadata["checksum"]:
                logger.warning(
                    f"Checksum mismatch for {db_name}. "
                    f"Expected: {metadata['checksum'][:16]}..., "
                    f"Got: {current_checksum[:16]}..."
                )
                # Yine de devam et, ama uyarı ver
        
        # Format belirleme
        format_type = metadata.get("format", BackupService.FORMAT_PLAIN) if metadata else BackupService.FORMAT_PLAIN
        
        # Encryption kontrolü ve decrypt
        # Önce metadata'dan kontrol et, yoksa backup dosyasının kendisini kontrol et
        is_encrypted = metadata.get("encrypted", False) if metadata else False
        
        # Eğer metadata'da encrypted bilgisi yoksa veya False ise, backup dosyasını kontrol et
        if not is_encrypted:
            try:
                # backup_data bytes olmalı, string ise decode et
                if isinstance(backup_data, str):
                    backup_data_bytes = backup_data.encode('utf-8')
                else:
                    backup_data_bytes = backup_data
                
                # Base64 decode dene
                decoded = base64.b64decode(backup_data_bytes)
                # Fernet decrypt dene (sadece kontrol için)
                key = get_encryption_key()
                f = Fernet(key)
                # Decrypt dene (sadece kontrol için, ttl=None ile expiration kontrolü yapmadan)
                f.decrypt(decoded, ttl=None)
                # Eğer buraya geldiyse, backup encrypted
                is_encrypted = True
                logger.info(f"Backup detected as encrypted (metadata was missing/incorrect) for {db_name}")
            except Exception:
                # Base64 decode veya Fernet decrypt başarısız, encrypted değil
                is_encrypted = False
        
        if is_encrypted:
            try:
                # backup_data bytes olmalı, string ise decode et
                if isinstance(backup_data, str):
                    backup_data_bytes = backup_data.encode('utf-8')
                else:
                    backup_data_bytes = backup_data
                
                # Base64 decode (export'da base64 encode edilmişti)
                encrypted_backup = base64.b64decode(backup_data_bytes)
                
                # Decrypt
                key = get_encryption_key()
                f = Fernet(key)
                backup_data = f.decrypt(encrypted_backup, ttl=None)  # ttl=None ile expiration kontrolü yapmadan
                logger.info(f"Backup decrypted successfully for {db_name}")
            except Exception as e:
                logger.error(f"Failed to decrypt backup for {db_name}: {e}", exc_info=True)
                raise Exception(f"Backup decryption failed: {str(e)}")
        
        # Plain format için gzip açma
        if format_type == BackupService.FORMAT_PLAIN:
            try:
                backup_data = gzip.decompress(backup_data)
            except Exception:
                # Gzip değilse olduğu gibi kullan
                pass
            
            # Lock timeout'u SQL'in başına ekle (takılmayı önlemek için)
            # Bu sayede lock timeout uygulanır ve takılma önlenir
            if isinstance(backup_data, bytes):
                lock_timeout_sql = b"SET lock_timeout = '30s';\n"
            else:
                lock_timeout_sql = "SET lock_timeout = '30s';\n"
            backup_data = lock_timeout_sql + backup_data

        clean_restore_result = BackupService._prepare_clean_restore(
            db_name,
            db_config,
            metadata,
            clean_restore,
        )
        
        # Restore komutu
        if format_type == BackupService.FORMAT_CUSTOM:
            # pg_restore kullan (custom format için)
            parallel_jobs = max(1, min(8, parallel_jobs))  # 1-8 arası
            cmd = [
                "pg_restore",
                "-h", db_config["host"],
                "-p", str(db_config["port"]),
                "-U", db_config["user"],
                "-d", db_config["dbname"],
                "--no-owner",
                "--no-acl",
                "--clean",
                "--if-exists",
                "-j", str(parallel_jobs),  # Parallel restore
            ]
            
            if verbose:
                cmd.append("--verbose")
            
            # pg_restore stdin'den okuyamaz, geçici dosya gerekir
            tmp_file = None
            tmp_file_path = None
            try:
                tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.dump')
                tmp_file.write(backup_data)
                tmp_file_path = tmp_file.name
                tmp_file.close()
                cmd.append(tmp_file_path)
            except Exception as e:
                if tmp_file:
                    tmp_file.close()
                raise Exception(f"Geçici dosya oluşturulamadı: {str(e)}")
            
            # Lock timeout için psql ile önce ayarla (pg_restore direkt desteklemiyor)
            # Bu durumda pg_restore kullanırken lock timeout uygulanamaz, ama idle transaction temizleme yeterli olmalı
            
            # pg_restore stdin'den okuyamaz, geçici dosya gerekir
            tmp_file = None
            tmp_file_path = None
            try:
                tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.dump')
                tmp_file.write(backup_data)
                tmp_file_path = tmp_file.name
                tmp_file.close()
                cmd.append(tmp_file_path)
            except Exception as e:
                if tmp_file:
                    tmp_file.close()
                raise Exception(f"Geçici dosya oluşturulamadı: {str(e)}")
        else:
            # psql kullan (plain format için)
            cmd = [
                "psql",
                "-h", db_config["host"],
                "-p", str(db_config["port"]),
                "-U", db_config["user"],
                "-d", db_config["dbname"],
                "-v", "ON_ERROR_STOP=off",
            ]
            
            if verbose:
                cmd.extend(["-v", "ECHO=all"])
        
        # PGPASSWORD environment variable
        env = {
            **subprocess.os.environ,
            "PGPASSWORD": db_config["password"]
        }
        
        try:
            if format_type == BackupService.FORMAT_CUSTOM:
                # pg_restore için
                process = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    text=False,
                    timeout=7200  # 2 saat timeout
                )
                
                stdout = process.stdout
                stderr = process.stderr
                return_code = process.returncode
                
                # Geçici dosyayı sil
                if tmp_file_path:
                    try:
                        os.unlink(tmp_file_path)
                    except:
                        pass
            else:
                # psql için
                logger.info(f"Starting psql import process for {db_name} (backup size: {len(backup_data)} bytes)")
                process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    text=False
                )
                
                logger.info(f"psql process started for {db_name}, waiting for completion (timeout: 7200s)")
                stdout, stderr = process.communicate(input=backup_data, timeout=7200)
                return_code = process.returncode
                logger.info(f"psql process completed for {db_name} with return code: {return_code}")
            
            # Hata analizi
            errors = []
            warnings = []
            non_critical_errors = []  # Kritik olmayan hatalar (PostgreSQL versiyon farkı vb.)
            
            if stderr:
                error_text = stderr.decode('utf-8', errors='ignore')
                for line in error_text.split('\n'):
                    line = line.strip()
                    if not line:
                        continue
                    if 'ERROR' in line.upper():
                        # Kritik olmayan hataları filtrele (güvenli, spesifik keyword'ler)
                        line_lower = line.lower()
                        is_non_critical = any(keyword in line_lower for keyword in [
                            'unrecognized configuration parameter',
                            'unrecognized setting',
                            'version',
                            'deprecated',
                            'already exists',  # CREATE IF NOT EXISTS kullanıldığında normal
                            'does not exist, skipping',  # DROP IF EXISTS kullanıldığında normal
                            'transaction_timeout',  # PostgreSQL versiyon farkı
                            'statement_timeout',  # PostgreSQL versiyon farkı
                        ])
                        
                        if is_non_critical:
                            non_critical_errors.append(line)
                        else:
                            errors.append(line)
                    elif 'WARNING' in line.upper():
                        warnings.append(line)
            
            # İstatistikler
            stats = {
                "format": format_type,
                "parallel_jobs": parallel_jobs if format_type == BackupService.FORMAT_CUSTOM else 1,
                "warnings_count": len(warnings),
                "non_critical_errors_count": len(non_critical_errors),
                "clean_restore": clean_restore_result,
            }
            
            # Mesaj oluşturma
            if non_critical_errors:
                non_critical_note = f" ({len(non_critical_errors)} kritik olmayan hata: PostgreSQL versiyon farkı nedeniyle bazı parametreler tanınmıyor, veri import edildi)"
            else:
                non_critical_note = ""
            
            # Return code kontrolü
            if return_code != 0 and errors:
                logger.warning(f"Import completed with errors for {db_name}: {len(errors)} errors, {len(non_critical_errors)} non-critical errors")
                result = {
                    "success": not clean_restore_result.get("enabled"),
                    "message": f"Import tamamlandı, {len(errors)} hata, {len(warnings)} uyarı oluştu{non_critical_note}",
                    "errors": errors,
                    "warnings": warnings,
                    "non_critical_errors": non_critical_errors,
                    "error_count": len(errors),
                    "stats": stats
                }
                return BackupService._apply_post_import_checks(db_name, result)
            elif errors:
                logger.warning(f"Import completed with errors for {db_name}: {len(errors)} errors, {len(non_critical_errors)} non-critical errors")
                result = {
                    "success": not clean_restore_result.get("enabled"),
                    "message": f"Import tamamlandı, {len(errors)} hata, {len(warnings)} uyarı oluştu{non_critical_note}",
                    "errors": errors,
                    "warnings": warnings,
                    "non_critical_errors": non_critical_errors,
                    "error_count": len(errors),
                    "stats": stats
                }
                return BackupService._apply_post_import_checks(db_name, result)
            elif non_critical_errors:
                # Sadece kritik olmayan hatalar varsa
                logger.info(f"Database imported successfully: {db_name} ({len(non_critical_errors)} non-critical errors)")
                result = {
                    "success": True,
                    "message": f"Import başarıyla tamamlandı{non_critical_note}",
                    "errors": [],
                    "warnings": warnings,
                    "non_critical_errors": non_critical_errors,
                    "error_count": 0,
                    "stats": stats
                }
                return BackupService._apply_post_import_checks(db_name, result)
            else:
                logger.info(f"Database imported successfully: {db_name}")
                result = {
                    "success": True,
                    "message": f"Import başarıyla tamamlandı ({len(warnings)} uyarı)" if warnings else "Import başarıyla tamamlandı",
                    "errors": [],
                    "warnings": warnings,
                    "non_critical_errors": [],
                    "error_count": 0,
                    "stats": stats
                }
                return BackupService._apply_post_import_checks(db_name, result)
                
        except subprocess.TimeoutExpired:
            # Geçici dosyayı temizle
            if tmp_file_path:
                try:
                    os.unlink(tmp_file_path)
                except:
                    pass
            logger.error(f"Import timeout for database: {db_name}")
            raise Exception(f"Veritabanı import işlemi zaman aşımına uğradı: {db_name}")
        except Exception as e:
            # Geçici dosyayı temizle
            if tmp_file_path:
                try:
                    os.unlink(tmp_file_path)
                except:
                    pass
            logger.error(f"Import error for database {db_name}: {str(e)}")
            raise Exception(f"Veritabanı import hatası: {str(e)}")
    
    @staticmethod
    def export_bulk_databases(
        db_names: List[str],
        format_type: str = FORMAT_CUSTOM,
        compress: bool = True
    ) -> Tuple[bytes, Dict]:
        """
        Birden fazla veritabanını export et ve ZIP arşivi oluştur
        
        Args:
            db_names: Veritabanı adları listesi
            format_type: Backup format ("plain" veya "custom")
            compress: Plain format için gzip
            
        Returns:
            Tuple[zip_data, metadata]
            - zip_data: ZIP arşivi (bytes)
            - metadata: Tüm backup'ların metadata'sı
        """
        import zipfile
        
        logger.info(f"Bulk export started for databases: {db_names} (format: {format_type})")
        
        # ZIP arşivi oluştur
        zip_buffer = io.BytesIO()
        all_metadata = {}
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for db_name in db_names:
                try:
                    # Her veritabanını export et
                    backup_data, metadata = BackupService.export_database(
                        db_name, 
                        format_type=format_type,
                        compress=compress
                    )
                    
                    # Dosya adı
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    extension = ".dump" if format_type == BackupService.FORMAT_CUSTOM else ".sql.gz"
                    filename = f"{db_name}_backup_{timestamp}{extension}"
                    
                    # ZIP'e ekle
                    zip_file.writestr(filename, backup_data)
                    
                    # Metadata ekle
                    all_metadata[db_name] = metadata
                    
                    logger.info(f"Added {db_name} to bulk export archive")
                    
                except Exception as e:
                    logger.error(f"Error exporting {db_name} in bulk operation: {str(e)}")
                    # Hata dosyası ekle
                    error_filename = f"{db_name}_export_error.txt"
                    error_content = f"Export failed: {str(e)}"
                    zip_file.writestr(error_filename, error_content)
                    all_metadata[db_name] = {"error": str(e)}
            
            # Metadata dosyası ekle (with bloğu içinde olmalı)
            metadata_json = json.dumps(all_metadata, indent=2)
            zip_file.writestr("backup_metadata.json", metadata_json)
        
        zip_buffer.seek(0)
        result = zip_buffer.read()
        
        logger.info(f"Bulk export completed, archive size: {len(result)} bytes")
        
        return result, {
            "total_databases": len(db_names),
            "successful": sum(1 for m in all_metadata.values() if "error" not in m),
            "failed": sum(1 for m in all_metadata.values() if "error" in m),
            "metadata": all_metadata
        }
    
    @staticmethod
    def validate_backup_file(backup_data: bytes, metadata: Optional[Dict] = None) -> Tuple[bool, str]:
        """
        Backup dosyasının geçerli olup olmadığını kontrol et
        
        Args:
            backup_data: Backup dosyası (bytes)
            metadata: Backup metadata (opsiyonel, checksum kontrolü için)
            
        Returns:
            Tuple[is_valid, message]
        """
        try:
            # Checksum kontrolü
            if metadata and "checksum" in metadata:
                current_checksum = hashlib.sha256(backup_data).hexdigest()
                if current_checksum != metadata["checksum"]:
                    return False, f"Checksum mismatch. Expected: {metadata['checksum'][:16]}..., Got: {current_checksum[:16]}..."
            
            # Encryption kontrolü ve decrypt (format kontrolü için)
            is_encrypted = metadata.get("encrypted", False) if metadata else False
            decrypted_data = backup_data  # Default: encrypted değilse direkt kullan
            
            if is_encrypted:
                # Encrypted backup'lar için base64 decode ve decrypt
                try:
                    # Base64 decode
                    encrypted_backup = base64.b64decode(backup_data)
                    
                    # Decrypt (format kontrolü için gerekli)
                    key = get_encryption_key()
                    f = Fernet(key)
                    decrypted_data = f.decrypt(encrypted_backup)
                except Exception as e:
                    return False, f"Invalid encrypted backup format: Decryption failed - {str(e)}"
            
            # Format tespiti: Önce metadata'dan, yoksa dosya içeriğinden
            format_type = None
            if metadata and "format" in metadata:
                format_type = metadata.get("format")
            else:
                # Metadata'da format yok, dosya içeriğinden tespit et
                format_type = BackupService.detect_backup_format(decrypted_data)
            
            # Format kontrolü (decrypt edilmiş data üzerinde)
            if format_type == BackupService.FORMAT_CUSTOM:
                # Custom format kontrolü (magic bytes: PGDMP)
                # Önce gzip kontrolü yap
                try:
                    decompressed = gzip.decompress(decrypted_data)
                    if decompressed[:5] != b"PGDMP":
                        return False, "Invalid custom format: Missing PGDMP header (after gzip decompression)"
                except:
                    # Gzip değilse direkt kontrol et
                    if decrypted_data[:5] != b"PGDMP":
                        return False, "Invalid custom format: Missing PGDMP header"
            else:
                # Plain format kontrolü
                try:
                    decompressed = gzip.decompress(decrypted_data)
                    sql_text = decompressed.decode('utf-8', errors='ignore')
                except:
                    # Gzip değilse direkt kontrol et
                    sql_text = decrypted_data.decode('utf-8', errors='ignore')
                
                # Genişletilmiş SQL keywords listesi
                sql_keywords = [
                    'CREATE', 'INSERT', 'COPY', '--', 'SET', 'SELECT', 'ALTER', 
                    'DROP', 'GRANT', 'REVOKE', 'COMMENT', 'BEGIN', 'COMMIT', 
                    'ROLLBACK', 'pg_dump', 'PostgreSQL', 'COPY FROM', 'COPY TO',
                    'CREATE TABLE', 'CREATE INDEX', 'CREATE SEQUENCE', 'CREATE VIEW',
                    'CREATE FUNCTION', 'CREATE TRIGGER', 'CREATE TYPE', 'CREATE SCHEMA'
                ]
                has_sql_content = any(keyword.upper() in sql_text.upper() for keyword in sql_keywords)
                
                if not has_sql_content:
                    return False, "Invalid SQL format: Missing SQL keywords"
            
            return True, "Backup file is valid"
            
        except Exception as e:
            return False, f"Validation error: {str(e)}"

