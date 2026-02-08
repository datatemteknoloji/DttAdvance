"""
OWASP ZAP Adapter
REST API kullanarak OWASP ZAP ile web application security scanning
"""
import requests
import time
import json
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class OWASPZAPAdapter:
    """OWASP ZAP REST API adapter"""
    
    def __init__(self):
        self.base_url = settings.OWASP_ZAP_URL
        self.api_key = settings.OWASP_ZAP_API_KEY
        self.scan_mode = settings.OWASP_ZAP_SCAN_MODE
        self.timeout = settings.OWASP_ZAP_TIMEOUT
        self.api_format = "JSON"
    
    def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> Optional[Dict]:
        """ZAP API'ye request at"""
        url = f"{self.base_url}/{endpoint}"
        request_params = {
            "format": self.api_format
        }
        # API key sadece tanımlıysa ekle
        if self.api_key:
            request_params["apikey"] = self.api_key
        if params:
            request_params.update(params)
        
        try:
            response = requests.get(url, params=request_params, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error(f"OWASP ZAP API request failed: {e}")
            return None
    
    def _make_post_request(self, endpoint: str, params: Optional[Dict] = None) -> Optional[Dict]:
        """ZAP API'ye POST request at"""
        url = f"{self.base_url}/{endpoint}"
        request_params = {
            "format": self.api_format
        }
        # API key sadece tanımlıysa ekle
        if self.api_key:
            request_params["apikey"] = self.api_key
        if params:
            request_params.update(params)
        
        try:
            # OWASP ZAP API POST request'ler için application/x-www-form-urlencoded content type kullan
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            response = requests.post(url, params=request_params, headers=headers, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error(f"OWASP ZAP API POST request failed: {e}")
            return None
    
    def check_connection(self) -> bool:
        """ZAP container'ına bağlantı kontrolü"""
        try:
            result = self._make_request("JSON/core/view/version/")
            if result and "version" in result:
                logger.info(f"OWASP ZAP connected, version: {result.get('version')}")
                return True
            return False
        except Exception as e:
            logger.error(f"OWASP ZAP connection check failed: {e}")
            return False
    
    def start_zap_session(self, session_name: Optional[str] = None) -> bool:
        """ZAP session başlat"""
        if not session_name:
            session_name = f"scan_{int(time.time())}"
        
        params = {"name": session_name}
        result = self._make_post_request("JSON/core/action/newSession/", params)
        
        if result and result.get("Result") == "OK":
            logger.info(f"OWASP ZAP session started: {session_name}")
            return True
        return False
    
    def spider_scan(self, url: str, max_children: int = 10, recurse: bool = True) -> Optional[str]:
        """Passive spider scan başlat"""
        params = {
            "url": url,
            "maxChildren": max_children,
            "recurse": "true" if recurse else "false"
        }
        
        # OWASP ZAP API spider scan endpoint'i GET request kabul ediyor
        result = self._make_request("JSON/spider/action/scan/", params)
        
        if result and "scan" in result:
            scan_id = result["scan"]
            logger.info(f"OWASP ZAP spider scan started: {scan_id} for {url}")
            return scan_id
        return None
    
    def wait_for_spider_scan(self, scan_id: str, timeout: int = 600) -> bool:
        """Spider scan'in tamamlanmasını bekle"""
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            result = self._make_request(f"JSON/spider/view/status/?scanId={scan_id}")
            
            if result and "status" in result:
                status = int(result["status"])
                if status >= 100:  # 100 = completed
                    logger.info(f"OWASP ZAP spider scan completed: {scan_id}")
                    return True
                elif status < 0:  # Negative = error
                    logger.error(f"OWASP ZAP spider scan failed: {scan_id}")
                    return False
            
            time.sleep(2)
        
        logger.warning(f"OWASP ZAP spider scan timeout: {scan_id}")
        return False
    
    def active_scan(self, url: str, policy: str = "Low") -> Optional[str]:
        """Active scan başlat"""
        params = {
            "url": url,
            "recurse": "true",
            "inScopeOnly": "true",
            "scanPolicyName": policy
        }
        
        # OWASP ZAP API'de ascan/action/scan endpoint'i GET request kabul eder (spider scan gibi)
        result = self._make_request("JSON/ascan/action/scan/", params)
        
        if result and "scan" in result:
            scan_id = result["scan"]
            logger.info(f"OWASP ZAP active scan started: {scan_id} for {url}")
            return scan_id
        return None
    
    def wait_for_active_scan(self, scan_id: str, timeout: int = 600) -> bool:
        """Active scan'in tamamlanmasını bekle"""
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            result = self._make_request(f"JSON/ascan/view/status/?scanId={scan_id}")
            
            if result and "status" in result:
                status = int(result["status"])
                if status >= 100:  # 100 = completed
                    logger.info(f"OWASP ZAP active scan completed: {scan_id}")
                    return True
                elif status < 0:  # Negative = error
                    logger.error(f"OWASP ZAP active scan failed: {scan_id}")
                    return False
            
            time.sleep(2)
        
        logger.warning(f"OWASP ZAP active scan timeout: {scan_id}")
        return False
    
    def get_spider_results(self, scan_id: Optional[str] = None) -> List[str]:
        """Spider scan sonuçlarından keşfedilen URL'leri al"""
        params = {}
        if scan_id:
            params["scanId"] = scan_id
        
        result = self._make_request("JSON/spider/view/results/", params)
        
        if result and "results" in result:
            urls = []
            for url_data in result["results"]:
                if isinstance(url_data, dict) and "url" in url_data:
                    urls.append(url_data["url"])
                elif isinstance(url_data, str):
                    urls.append(url_data)
            logger.info(f"OWASP ZAP spider scan discovered {len(urls)} URLs")
            return urls
        return []
    
    def get_alerts(self, base_url: Optional[str] = None) -> List[Dict[str, Any]]:
        """Vulnerability alerts'leri al"""
        params = {}
        if base_url:
            params["baseurl"] = base_url
        
        result = self._make_request("JSON/core/view/alerts/", params)
        
        if result and "alerts" in result:
            return result["alerts"]
        return []
    
    def parse_alerts_to_vulnerabilities(self, alerts: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Alerts'i vulnerability formatına çevir"""
        vulnerabilities = []
        summary = {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "informational": 0
        }
        
        for alert in alerts:
            risk = alert.get("risk", "").lower()
            risk_mapping = {
                "high": "high",
                "medium": "medium",
                "low": "low",
                "informational": "low"
            }
            
            severity = risk_mapping.get(risk, "low")
            
            vulnerability = {
                "name": alert.get("name", "Unknown"),
                "description": alert.get("description", ""),
                "severity": severity,
                "risk": risk,
                "confidence": alert.get("confidence", ""),
                "url": alert.get("url", ""),
                "parameter": alert.get("param", ""),
                "attack": alert.get("attack", ""),
                "evidence": alert.get("evidence", ""),
                "cwe_id": alert.get("cweid", ""),
                "wasc_id": alert.get("wascid", ""),
                "solution": alert.get("solution", ""),
                "reference": alert.get("reference", "")
            }
            
            vulnerabilities.append(vulnerability)
            summary["total"] += 1
            
            if severity == "critical":
                summary["critical"] += 1
            elif severity == "high":
                summary["high"] += 1
            elif severity == "medium":
                summary["medium"] += 1
            else:
                summary["low"] += 1
        
        return {
            "vulnerabilities": vulnerabilities,
            "summary": summary
        }
    
    def scan_url(self, url: str, scan_mode: str = "passive", run_spider: bool = True, cached_urls: Optional[List[str]] = None) -> Dict[str, Any]:
        """URL'i tarayıp sonuçları döndür
        
        Args:
            url: Tarama yapılacak URL
            scan_mode: "passive" (default) veya "active"
            run_spider: Spider scan yapılsın mı? (default: True)
            cached_urls: Cache'lenmiş URL listesi (spider yapılmadan kullanılacak URL'ler)
        """
        if not self.check_connection():
            return {
                "error": "OWASP ZAP container not accessible",
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
            }
        
        # Session başlat
        if not self.start_zap_session():
            logger.warning("Failed to start ZAP session, continuing anyway")
        
        discovered_urls = []
        spider_scan_id = None
        
        # Spider scan (eğer run_spider=True ise veya cache yoksa)
        if run_spider or not cached_urls:
            logger.info(f"Starting spider scan for: {url} (mode: {scan_mode})")
            spider_scan_id = self.spider_scan(url, max_children=10)
            if spider_scan_id:
                self.wait_for_spider_scan(spider_scan_id, timeout=self.timeout)
                # Keşfedilen URL'leri al
                discovered_urls = self.get_spider_results(spider_scan_id)
        else:
            logger.info(f"Using cached URLs ({len(cached_urls)} URLs) for scan")
            discovered_urls = cached_urls
        
        # Active scan (sadece active mode'da)
        active_scan_id = None
        if scan_mode == "active":
            logger.info("Starting active scan (this may take longer and can affect the application)")
            active_scan_id = self.active_scan(url, policy="Low")
            if active_scan_id:
                self.wait_for_active_scan(active_scan_id, timeout=self.timeout)
        
        # Alerts'leri al
        alerts = self.get_alerts(base_url=url)
        
        # Parse et
        result = self.parse_alerts_to_vulnerabilities(alerts)
        
        # Keşfedilen URL'leri result'a ekle (cache için)
        result["discovered_urls"] = discovered_urls
        
        return result

