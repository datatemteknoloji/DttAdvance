"""
Email Service
Handles SMTP configuration and email sending
"""
import smtplib
import ssl
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.models.iam_settings import IAMSettings
from app.models.email_notification_preferences import EmailNotificationPreferences
from app.core.security import encrypt_json, decrypt_json, encrypt_secret, decrypt_secret
from app.core.logging import get_logger

logger = get_logger(__name__)

# Template environment
template_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'templates', 'email')
env = Environment(
    loader=FileSystemLoader(template_dir),
    autoescape=select_autoescape(['html', 'xml'])
)


class EmailService:
    """Service for managing SMTP configuration and sending emails"""
    
    def __init__(self, db: Session):
        self.db = db
    
    # ==================== SMTP Configuration ====================
    
    def is_smtp_enabled(self) -> bool:
        """Check if SMTP is enabled"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "smtp_enabled"
        ).first()
        if setting:
            return setting.get_typed_value() or False
        return False
    
    def set_smtp_enabled(self, enabled: bool) -> None:
        """Enable or disable SMTP"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "smtp_enabled"
        ).first()
        
        if setting:
            setting.set_typed_value(enabled)
        else:
            setting = IAMSettings(
                key="smtp_enabled",
                value_type="boolean"
            )
            setting.set_typed_value(enabled)
            self.db.add(setting)
        
        self.db.commit()
        logger.info(f"SMTP enabled set to: {enabled}")
    
    def get_smtp_config(self) -> Optional[Dict[str, Any]]:
        """Get SMTP configuration (decrypted)"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "smtp_config"
        ).first()
        
        if not setting or not setting.value:
            return None
        
        try:
            # Decrypt JSON config
            encrypted_config = setting.value
            config = decrypt_json(encrypted_config)
            
            # Decrypt sensitive fields
            if config.get("username"):
                config["username"] = decrypt_secret(config["username"])
            if config.get("password"):
                config["password"] = decrypt_secret(config["password"])
            if config.get("to_email"):
                config["to_email"] = decrypt_secret(config["to_email"])
            
            return config
        except Exception as e:
            logger.error(f"Failed to decrypt SMTP config: {e}", exc_info=True)
            return None
    
    def save_smtp_config(self, config: Dict[str, Any]) -> None:
        """Save SMTP configuration (encrypted)"""
        # Encrypt sensitive fields
        config_copy = config.copy()
        if config_copy.get("username"):
            # Normalize username: trim whitespace and replace non-breaking spaces
            username = str(config_copy["username"]).strip()
            username = username.replace('\xa0', ' ').replace('\u00A0', ' ').strip()
            config_copy["username"] = encrypt_secret(username)
        if config_copy.get("password"):
            # Normalize password: remove all whitespace (including non-breaking spaces)
            # Gmail App Passwords are 16 characters without spaces
            password = str(config_copy["password"]).replace('\xa0', '').replace('\u00A0', '').replace(' ', '').replace('\t', '').replace('\n', '').replace('\r', '')
            config_copy["password"] = encrypt_secret(password)
        if config_copy.get("to_email"):
            # Normalize email: trim whitespace and replace non-breaking spaces
            to_email = str(config_copy["to_email"]).strip()
            to_email = to_email.replace('\xa0', ' ').replace('\u00A0', ' ').strip()
            config_copy["to_email"] = encrypt_secret(to_email)
        
        # Encrypt entire config as JSON
        encrypted_config = encrypt_json(config_copy)
        
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "smtp_config"
        ).first()
        
        if setting:
            setting.value = encrypted_config
            setting.value_type = "json"
        else:
            setting = IAMSettings(
                key="smtp_config",
                value=encrypted_config,
                value_type="json"
            )
            self.db.add(setting)
        
        self.db.commit()
        logger.info("SMTP config saved")
    
    def test_smtp_connection(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Test SMTP connection with given config or saved config and send test email"""
        if config is None:
            config = self.get_smtp_config()
        
        if not config:
            return {
                "success": False,
                "error": "SMTP configuration not found"
            }
        
        # Validate required fields before attempting connection
        if not config.get("smtp_server"):
            return {
                "success": False,
                "error": "SMTP Server adresi eksik. Lütfen 'SMTP Server' alanını doldurun."
            }
        
        if not config.get("username"):
            return {
                "success": False,
                "error": "SMTP kullanıcı adı eksik. Lütfen 'Username' alanını doldurun."
            }
        
        if not config.get("password"):
            return {
                "success": False,
                "error": "SMTP şifresi eksik. Lütfen 'Password' alanını doldurun."
            }
        
        try:
            # Create SMTP connection
            smtp = self._create_smtp_connection(config)
            
            # Test authentication (normalize credentials)
            username = config.get("username", "").strip()
            username = username.replace('\xa0', ' ').replace('\u00A0', ' ').strip()
            password = config.get("password", "").replace('\xa0', '').replace('\u00A0', '').replace(' ', '').replace('\t', '').replace('\n', '').replace('\r', '')
            if username and password:
                smtp.login(username, password)
            
            # Get to_email for test email
            to_email = config.get("to_email")
            # If to_email not in config, try to get from saved config
            if not to_email:
                saved_config = self.get_smtp_config()
                if saved_config and saved_config.get("to_email"):
                    to_email = saved_config.get("to_email")
            
            if not to_email:
                smtp.quit()
                return {
                    "success": False,
                    "error": "to_email not configured. Please configure 'To Email' in SMTP settings."
                }
            
            # Decrypt to_email if needed
            try:
                to_email = decrypt_secret(to_email)
            except:
                pass  # Already decrypted or not encrypted
            
            # Determine from_email using same logic as send_email
            from_addr = config.get("from_email")
            if not from_addr or (isinstance(from_addr, str) and from_addr.strip() == "") or (isinstance(from_addr, str) and from_addr.lower() == to_email.lower()):
                username = config.get("username", "")
                # Decrypt username if needed
                try:
                    username = decrypt_secret(username)
                except:
                    pass  # Already decrypted or not encrypted
                
                if username and '@' in username:
                    domain = username.split('@')[1]
                    from_addr = f"noreply@{domain}"
                elif '@' in to_email:
                    domain = to_email.split('@')[1]
                    from_addr = f"noreply@{domain}"
                else:
                    from_addr = "noreply@datacop.local"
            
            # Decrypt from_email if needed
            try:
                from_addr = decrypt_secret(from_addr)
            except:
                pass  # Already decrypted or not encrypted
            
            from_name = config.get("from_name", "DataCop Platform")
            
            # Create test email message
            msg = MIMEMultipart('alternative')
            msg['Subject'] = "DataCop SMTP Test Email"
            msg['To'] = to_email
            msg['From'] = f"{from_name} <{from_addr}>"
            
            # Mark email as non-replyable - Güçlendirilmiş header'lar (Hibrit yaklaşım)
            msg['Auto-Submitted'] = 'auto-generated'  # RFC 3834
            msg['X-Auto-Response-Suppress'] = 'DR, NDR, OOF, AutoReply'  # Microsoft Exchange/Outlook
            msg['Precedence'] = 'bulk'
            msg['List-Id'] = 'datacop.no-reply'
            msg['X-Mailer'] = 'DataCop-AutoMailer'
            
            # Test email content
            html_content = f"""
            <html>
              <body>
                <h2>SMTP Test Email</h2>
                <p>This is a test email from DataCop Platform.</p>
                <p><strong>SMTP Configuration:</strong></p>
                <ul>
                  <li>Server: {config.get('smtp_server', 'N/A')}</li>
                  <li>Port: {config.get('smtp_port', 'N/A')}</li>
                  <li>TLS: {config.get('use_tls', False)}</li>
                  <li>SSL: {config.get('use_ssl', False)}</li>
                  <li>From: {from_addr}</li>
                  <li>To: {to_email}</li>
                </ul>
                <p>If you received this email, your SMTP configuration is working correctly.</p>
                <p><em>This email is automatically generated and cannot be replied to.</em></p>
              </body>
            </html>
            """
            
            text_content = f"""
SMTP Test Email

This is a test email from DataCop Platform.

SMTP Configuration:
- Server: {config.get('smtp_server', 'N/A')}
- Port: {config.get('smtp_port', 'N/A')}
- TLS: {config.get('use_tls', False)}
- SSL: {config.get('use_ssl', False)}
- From: {from_addr}
- To: {to_email}

If you received this email, your SMTP configuration is working correctly.

This email is automatically generated and cannot be replied to.
            """
            
            text_part = MIMEText(text_content, 'plain', 'utf-8')
            msg.attach(text_part)
            html_part = MIMEText(html_content, 'html', 'utf-8')
            msg.attach(html_part)
            
            # Send test email
            smtp.send_message(msg)
            smtp.quit()
            
            logger.info(f"Test email sent to {to_email} from {from_addr}")
            
            return {
                "success": True,
                "message": f"SMTP connection successful and test email sent to {to_email}"
            }
        except smtplib.SMTPAuthenticationError as e:
            logger.error(f"SMTP authentication failed: {e}", exc_info=True)
            error_msg = str(e)
            # Gmail özel mesajı
            if "gmail.com" in error_msg.lower() or "5.7.0" in error_msg:
                return {
                    "success": False,
                    "error": "Gmail kimlik doğrulama hatası. Lütfen şunları kontrol edin:\n"
                              "- Gmail hesabınızda 'Daha az güvenli uygulama erişimi' açık mı?\n"
                              "- 2 adımlı doğrulama kullanıyorsanız, uygulama şifresi oluşturup kullanın.\n"
                              "- Kullanıcı adı ve şifrenin doğru olduğundan emin olun."
                }
            else:
                return {
                    "success": False,
                    "error": f"SMTP kimlik doğrulama hatası. Lütfen kullanıcı adı ve şifrenin doğru olduğundan emin olun.\n"
                             f"Detay: {error_msg[:200]}"
                }
        except smtplib.SMTPException as e:
            logger.error(f"SMTP error: {e}", exc_info=True)
            error_msg = str(e)
            # Authentication required hatası
            if "authentication required" in error_msg.lower() or "5.7.0" in error_msg:
                return {
                    "success": False,
                    "error": "SMTP sunucusu kimlik doğrulama gerektiriyor. Lütfen şunları kontrol edin:\n"
                              "- Kullanıcı adı ve şifre alanlarının doldurulduğundan emin olun.\n"
                              "- SMTP sunucu ayarlarınızın doğru olduğundan emin olun.\n"
                              "- Gmail kullanıyorsanız, uygulama şifresi kullanmanız gerekebilir."
                }
            else:
                return {
                    "success": False,
                    "error": f"SMTP bağlantı hatası. Lütfen SMTP sunucu ayarlarınızı kontrol edin.\n"
                             f"Detay: {error_msg[:200]}"
                }
        except (ConnectionRefusedError, OSError, TimeoutError) as e:
            logger.error(f"SMTP connection error: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"SMTP sunucusuna bağlanılamıyor. Lütfen şunları kontrol edin:\n"
                         f"- SMTP Server adresi ve port numarasının doğru olduğundan emin olun.\n"
                         f"- Firewall veya ağ ayarlarınızın SMTP bağlantısına izin verdiğinden emin olun.\n"
                         f"- Detay: {str(e)[:200]}"
            }
        except Exception as e:
            logger.error(f"SMTP connection test failed: {e}", exc_info=True)
            error_msg = str(e)
            # Genel hata mesajı
            if "authentication" in error_msg.lower() or "badcredentials" in error_msg.lower() or "username and password not accepted" in error_msg.lower():
                return {
                    "success": False,
                    "error": "Kimlik doğrulama hatası. Lütfen şunları kontrol edin:\n"
                             "- Gmail hesabınızda 2FA (2-Step Verification) açık olmalı\n"
                             "- App Password kullanıyorsanız, 16 karakterlik şifreyi boşluksuz girmelisiniz\n"
                             "- Username olarak tam email adresinizi girmelisiniz (örn: user@gmail.com)\n"
                             "- App Password'ü Google Account > Security > App passwords'dan yeniden oluşturmayı deneyin\n"
                             f"Detay: {error_msg[:200]}"
                }
            elif "connection" in error_msg.lower() or "connect" in error_msg.lower():
                return {
                    "success": False,
                    "error": f"SMTP sunucusuna bağlanılamıyor. Lütfen SMTP Server adresi ve port numarasını kontrol edin.\n"
                             f"Detay: {error_msg[:200]}"
                }
            else:
                return {
                    "success": False,
                    "error": f"SMTP test hatası: {error_msg[:300]}"
                }
    
    def _create_smtp_connection(self, config: Dict[str, Any]) -> smtplib.SMTP:
        """Create SMTP connection with TLS/SSL support"""
        smtp_server = config.get("smtp_server")
        smtp_port = config.get("smtp_port", 587)
        use_tls = config.get("use_tls", True)
        use_ssl = config.get("use_ssl", False)
        
        # Create SSL context
        context = self._get_ssl_context()
        
        if use_ssl:
            # SSL connection (port 465)
            smtp = smtplib.SMTP_SSL(smtp_server, smtp_port, context=context)
        else:
            # Start with regular connection
            smtp = smtplib.SMTP(smtp_server, smtp_port)
            if use_tls:
                # Upgrade to TLS
                smtp.starttls(context=context)
        
        return smtp
    
    def _get_ssl_context(self) -> ssl.SSLContext:
        """Get SSL context with optional custom CA certificate"""
        context = ssl.create_default_context()
        
        # Check if SMTP CA certificate exists
        smtp_ca_path = "/app/certs/smtp-ca.pem"
        if os.path.exists(smtp_ca_path):
            context = ssl.create_default_context(cafile=smtp_ca_path)
            logger.debug("Using custom SMTP CA certificate")
        
        return context
    
    # ==================== Email Sending ====================
    
    def send_email(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        text_content: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None
    ) -> bool:
        """Send email via SMTP (non-replyable)"""
        if not self.is_smtp_enabled():
            logger.warning("SMTP is disabled, email not sent")
            return False
        
        config = self.get_smtp_config()
        if not config:
            logger.error("SMTP configuration not found")
            return False
        
        try:
            # Create message
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['To'] = to_email
            
            # From email - Hibrit yaklaşım: from_email girilmezse veya to_email ile aynıysa otomatik noreply@ oluştur
            from_addr = from_email or config.get("from_email")
            
            # Eğer from_email girilmemişse, config'de yoksa, boş string ise veya to_email ile aynıysa, otomatik noreply@ oluştur
            if not from_addr or (isinstance(from_addr, str) and from_addr.strip() == "") or (isinstance(from_addr, str) and from_addr.lower() == to_email.lower()):
                username = config.get("username", "")
                if username and '@' in username:
                    # username'den domain'i çıkar: support@datacop.datatem.local -> noreply@datacop.datatem.local
                    domain = username.split('@')[1]
                    from_addr = f"noreply@{domain}"
                    logger.debug(f"Auto-generated from_email: {from_addr} from username: {username} (reason: from_email was empty or same as to_email)")
                else:
                    # Username'de @ yoksa, to_email'den domain'i çıkar
                    if '@' in to_email:
                        domain = to_email.split('@')[1]
                        from_addr = f"noreply@{domain}"
                        logger.debug(f"Auto-generated from_email: {from_addr} from to_email: {to_email} (reason: from_email was empty or same as to_email)")
                    else:
                        # Son çare: varsayılan
                        from_addr = "noreply@datacop.local"
                        logger.warning(f"Could not determine domain, using default from_email: {from_addr}")
            # from_email girilmişse ve to_email'den farklıysa, olduğu gibi kullan (kullanıcının tercihi)
            
            from_display = from_name or config.get("from_name", "DataCop Platform")
            msg['From'] = f"{from_display} <{from_addr}>"
            
            # Mark email as non-replyable - Güçlendirilmiş header'lar (Hibrit yaklaşım)
            msg['Auto-Submitted'] = 'auto-generated'  # RFC 3834
            msg['X-Auto-Response-Suppress'] = 'DR, NDR, OOF, AutoReply'  # Microsoft Exchange/Outlook (daha spesifik)
            msg['Precedence'] = 'bulk'  # Eski ama hala kullanılıyor
            msg['List-Id'] = 'datacop.no-reply'  # List-ID ekle
            msg['X-Mailer'] = 'DataCop-AutoMailer'  # Otomatik gönderim işaretçisi
            
            # Add text and HTML parts
            if text_content:
                text_part = MIMEText(text_content, 'plain', 'utf-8')
                msg.attach(text_part)
            
            html_part = MIMEText(html_content, 'html', 'utf-8')
            msg.attach(html_part)
            
            # Send email (normalize credentials)
            smtp = self._create_smtp_connection(config)
            
            username = config.get("username", "").strip()
            username = username.replace('\xa0', ' ').replace('\u00A0', ' ').strip()
            password = config.get("password", "").replace('\xa0', '').replace('\u00A0', '').replace(' ', '').replace('\t', '').replace('\n', '').replace('\r', '')
            if username and password:
                smtp.login(username, password)
            
            smtp.send_message(msg)
            smtp.quit()
            
            logger.info(f"Email sent to {to_email}: {subject}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send email to {to_email}: {e}", exc_info=True)
            return False
    
    def send_notification_email(
        self,
        notification_type: str,
        context: Dict[str, Any]
    ) -> bool:
        """Send notification email to configured email address if notification type is enabled"""
        if not self.is_smtp_enabled():
            return False
        
        # Get system-wide notification preferences
        prefs = self._get_system_preferences()
        if not prefs:
            logger.debug(f"Notification preferences not configured, skipping {notification_type}")
            return False
        
        # Check if this notification type is enabled
        if not self._is_notification_enabled(prefs, notification_type):
            logger.debug(f"Notification type {notification_type} is disabled, skipping")
            return False
        
        # Get configured email address
        config = self.get_smtp_config()
        if not config or not config.get("to_email"):
            logger.warning("Email notification address (to_email) not configured")
            return False
        
        to_email = config.get("to_email")
        
        # Render template
        try:
            html_content, text_content = self._render_template(notification_type, context)
            subject = self._get_subject(notification_type, context)
            
            # Send email
            return self.send_email(
                to_email=to_email,
                subject=subject,
                html_content=html_content,
                text_content=text_content
            )
                    
        except Exception as e:
            logger.error(f"Failed to send notification email for {notification_type}: {e}", exc_info=True)
            return False
    
    def _get_system_preferences(self) -> Optional[EmailNotificationPreferences]:
        """Get system-wide email notification preferences (single record)"""
        return self.db.query(EmailNotificationPreferences).first()
    
    def _is_notification_enabled(self, prefs: EmailNotificationPreferences, notification_type: str) -> bool:
        """Check if notification type is enabled for user"""
        mapping = {
            "vm_power_state": prefs.vm_power_state,
            "problem_alerts": prefs.problem_alerts,
            "backup_completion": prefs.backup_completion,
            "security_events": prefs.security_events,
            "vcenter_sync_failures": prefs.vcenter_sync_failures,
            "announcement_created": prefs.announcement_created,
        }
        return mapping.get(notification_type, False)
    
    
    def _render_template(self, notification_type: str, context: Dict[str, Any]) -> tuple:
        """Render email template"""
        try:
            # Add APP_NAME to context for dynamic app name in templates
            from app.core.config import settings
            context['app_name'] = settings.APP_NAME
            
            template = env.get_template(f"{notification_type}.html")
            html_content = template.render(**context)
            
            # Try to get text template, fallback to HTML stripped
            try:
                text_template = env.get_template(f"{notification_type}.txt")
                text_content = text_template.render(**context)
            except:
                # Simple HTML to text conversion (basic)
                import re
                text_content = re.sub(r'<[^>]+>', '', html_content)
            
            return html_content, text_content
        except Exception as e:
            logger.error(f"Failed to render template {notification_type}: {e}", exc_info=True)
            raise
    
    def _get_subject(self, notification_type: str, context: Dict[str, Any]) -> str:
        """Get email subject based on notification type"""
        subjects = {
            "vm_power_state": f"VM Power State Changed: {context.get('vm_name', 'Unknown')}",
            "problem_alerts": f"Problem Alert: {context.get('problem_type', 'Unknown')}",
            "backup_completion": "Backup Completed",
            "security_events": f"Security Event: {context.get('event_type', 'Unknown')}",
            "vcenter_sync_failures": f"vCenter Sync Failure: {context.get('vcenter_name', 'Unknown')}",
            "announcement_created": f"New Announcement: {context.get('announcement_title', 'Unknown')}",
        }
        return subjects.get(notification_type, "DataCop Notification")

