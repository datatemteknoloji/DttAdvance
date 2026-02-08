"""
vCenter Session Manager - vCenter session'larını cache'leyip yönetir
Not: Backend'den vCenter'a direkt erişim yoksa (VPN/network sorunu) session oluşturulamaz
"""
import asyncio
import time
from typing import Dict, Optional
from datetime import datetime, timedelta
import httpx
import base64
from app.core.logging import get_logger

logger = get_logger(__name__)


class VCenterSession:
    """vCenter session bilgileri"""
    def __init__(self, session_token: str = "", cookies: Dict[str, str] = None, expires_at: datetime = None):
        self.session_token = session_token
        self.cookies = cookies or {}
        self.expires_at = expires_at
        self.last_used = datetime.now()
    
    def is_valid(self) -> bool:
        """Session geçerli mi kontrol et"""
        if not self.session_token and not self.cookies:
            return False
        if self.expires_at and datetime.now() >= self.expires_at:
            return False
        return True
    
    def needs_refresh(self, refresh_before_minutes: int = 5) -> bool:
        """Session yenilenmeli mi? (expire olmadan önce yenile)"""
        if not self.expires_at:
            return False
        refresh_time = self.expires_at - timedelta(minutes=refresh_before_minutes)
        return datetime.now() >= refresh_time


class VCenterSessionManager:
    """
    vCenter session'larını yönetir ve cache'ler
    Thread-safe singleton pattern
    """
    _instance = None
    _lock = asyncio.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(VCenterSessionManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._sessions: Dict[int, VCenterSession] = {}  # {vcenter_id: VCenterSession}
        self._refresh_task = None
        self._start_background_refresh()
    
    def _start_background_refresh(self):
        """Background task başlat - expired session'ları temizle ve refresh et"""
        # Background task FastAPI startup event'inde başlatılacak
        # Burada sadece flag set ediyoruz
        pass
    
    async def _cleanup_and_refresh(self):
        """Expired session'ları temizle ve refresh gerekenleri yenile"""
        async with self._lock:
            expired_vcenters = []
            for vcenter_id, session in self._sessions.items():
                if not session.is_valid():
                    expired_vcenters.append(vcenter_id)
                elif session.needs_refresh():
                    # Refresh gereken session'ları işaretle (lazy refresh - get_session'da yapılacak)
                    pass
            
            # Expired session'ları temizle
            for vcenter_id in expired_vcenters:
                del self._sessions[vcenter_id]
                logger.info(f"Expired session removed for vCenter ID: {vcenter_id}")
    
    async def get_session(
        self,
        vcenter_id: int,
        vcenter_hostname: str,
        vcenter_username: str,
        vcenter_password: str,
        vcenter_port: int = 443
    ) -> Optional[VCenterSession]:
        """
        vCenter için geçerli bir session al veya oluştur
        """
        async with self._lock:
            # Mevcut session var mı kontrol et
            if vcenter_id in self._sessions:
                session = self._sessions[vcenter_id]
                if session.is_valid():
                    session.last_used = datetime.now()
                    # Refresh gerekiyorsa background'da refresh et
                    if session.needs_refresh():
                        asyncio.create_task(self._refresh_session(
                            vcenter_id, vcenter_hostname, vcenter_username, vcenter_password, vcenter_port
                        ))
                    return session
                else:
                    # Expired session'ı sil
                    del self._sessions[vcenter_id]
            
            # Yeni session oluştur
            return await self._create_session(
                vcenter_id, vcenter_hostname, vcenter_username, vcenter_password, vcenter_port
            )
    
    async def _create_session(
        self,
        vcenter_id: int,
        vcenter_hostname: str,
        vcenter_username: str,
        vcenter_password: str,
        vcenter_port: int = 443
    ) -> Optional[VCenterSession]:
        """Yeni vCenter session oluştur"""
        try:
            vcenter_base_url = f"https://{vcenter_hostname}:{vcenter_port}"
            
            async with httpx.AsyncClient(verify=False, timeout=10.0, follow_redirects=True) as client:
                # Önce REST API session dene
                session_url = f"{vcenter_base_url}/rest/com/vmware/cis/session"
                auth_string = f"{vcenter_username}:{vcenter_password}"
                auth_b64 = base64.b64encode(auth_string.encode('utf-8')).decode('utf-8')
                
                session_response = await client.post(
                    session_url,
                    headers={
                        "Authorization": f"Basic {auth_b64}",
                        "Content-Type": "application/json",
                        "User-Agent": "Mozilla/5.0",
                    },
                )
                
                session_token = ""
                cookies = {}
                
                if session_response.status_code == 200:
                    session_data = session_response.json()
                    session_token = session_data.get("value", "")
                    logger.info(f"vCenter REST API session created for vCenter ID: {vcenter_id}")
                else:
                    # REST API başarısız, UI login dene
                    login_url = f"{vcenter_base_url}/ui/login"
                    login_data = {
                        "username": vcenter_username,
                        "password": vcenter_password,
                    }
                    login_response = await client.post(
                        login_url,
                        data=login_data,
                        headers={
                            "Content-Type": "application/x-www-form-urlencoded",
                            "User-Agent": "Mozilla/5.0",
                        },
                    )
                    
                    if login_response.cookies:
                        cookies = dict(login_response.cookies)
                        logger.info(f"vCenter UI login successful for vCenter ID: {vcenter_id}")
                
                if not session_token and not cookies:
                    logger.warning(f"Failed to create session for vCenter ID: {vcenter_id} - vCenter'a erişilemiyor olabilir (VPN/network sorunu)")
                    return None
                
                # Session expire time (vCenter genelde 30-60 dakika, güvenli tarafta 30 dakika kabul edelim)
                expires_at = datetime.now() + timedelta(minutes=30)
                
                session = VCenterSession(
                    session_token=session_token,
                    cookies=cookies,
                    expires_at=expires_at
                )
                
                self._sessions[vcenter_id] = session
                logger.info(f"Session cached for vCenter ID: {vcenter_id}, expires at: {expires_at}")
                return session
                
        except httpx.ConnectError as e:
            logger.warning(f"vCenter'a bağlanılamadı (VPN/network sorunu olabilir) - vCenter ID: {vcenter_id}, Hostname: {vcenter_hostname}")
            logger.debug(f"Connection error details: {e}")
            return None
        except Exception as e:
            logger.warning(f"Error creating session for vCenter ID {vcenter_id}: {e}")
            import traceback
            logger.debug(traceback.format_exc())
            return None
    
    async def _refresh_session(
        self,
        vcenter_id: int,
        vcenter_hostname: str,
        vcenter_username: str,
        vcenter_password: str,
        vcenter_port: int = 443
    ):
        """Session'ı refresh et (background task)"""
        try:
            new_session = await self._create_session(
                vcenter_id, vcenter_hostname, vcenter_username, vcenter_password, vcenter_port
            )
            if new_session:
                async with self._lock:
                    self._sessions[vcenter_id] = new_session
                logger.info(f"Session refreshed for vCenter ID: {vcenter_id}")
        except Exception as e:
            logger.error(f"Error refreshing session for vCenter ID {vcenter_id}: {e}")
    
    async def invalidate_session(self, vcenter_id: int):
        """Session'ı geçersiz kıl (logout)"""
        async with self._lock:
            if vcenter_id in self._sessions:
                del self._sessions[vcenter_id]
                logger.info(f"Session invalidated for vCenter ID: {vcenter_id}")
    
    def get_session_count(self) -> int:
        """Cache'deki session sayısını döndür"""
        return len(self._sessions)


# Singleton instance
session_manager = VCenterSessionManager()

