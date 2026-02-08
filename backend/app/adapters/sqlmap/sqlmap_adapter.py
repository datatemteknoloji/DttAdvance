"""
SQLMap Adapter
SQL injection vulnerability scanning with read-only mode
"""
import subprocess
import json
import re
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class SQLMapAdapter:
    """SQLMap subprocess wrapper adapter"""
    
    def __init__(self):
        self.timeout = settings.SQLMAP_TIMEOUT
        self.whitelist_endpoints = self._parse_whitelist()
        self.container_name = "sqlmap"
    
    def _parse_whitelist(self) -> List[str]:
        """Whitelist endpoint'lerini parse et"""
        try:
            import json as json_lib
            whitelist_str = settings.SQLMAP_WHITELIST_ENDPOINTS
            if isinstance(whitelist_str, str):
                return json_lib.loads(whitelist_str)
            return whitelist_str if isinstance(whitelist_str, list) else []
        except Exception as e:
            logger.warning(f"Failed to parse SQLMap whitelist: {e}")
            return []
    
    def _is_whitelisted(self, url: str) -> bool:
        """URL whitelist'te mi kontrol et"""
        if not self.whitelist_endpoints:
            return True  # Whitelist yoksa tüm endpoint'ler izinli
        
        for endpoint in self.whitelist_endpoints:
            if endpoint in url:
                return True
        return False
    
    def _run_sqlmap_command(self, url: str, method: str = "GET", data: Optional[str] = None, 
                           cookie: Optional[str] = None) -> tuple[str, int]:
        """SQLMap komutunu Docker container içinde çalıştır"""
        if not self._is_whitelisted(url):
            logger.warning(f"URL not in whitelist, skipping: {url}")
            return "", 0
        
        # SQLMap'i backend container'ında çalıştır (pip install sqlmap ile kurulu olmalı)
        # Alternatif: SQLMap container'ına exec ile bağlan
        try:
            import docker
            client = docker.from_env()
            container = client.containers.get("fastapi-backend")
            
            # SQLMap komutu (read-only mode)
            cmd = [
                "sqlmap",
                "-u", url,
                "--batch",  # Non-interactive mode
                "--level=1",  # Minimal level
                "--risk=1",  # Minimal risk
                "--no-cast",  # No type casting
                "--timeout=30",  # Request timeout
                "--retries=1",  # Minimal retries
                "--threads=1",  # Single thread
                "--output-dir=/tmp/sqlmap_output"
            ]
            
            if method.upper() == "POST" and data:
                cmd.extend(["--data", data])
            
            if cookie:
                cmd.extend(["--cookie", cookie])
            
            logger.info(f"Running SQLMap scan: {url}")
            # Docker SDK exec_run timeout parametresi desteklemiyor
            # Bunun yerine subprocess ile timeout yöneteceğiz
            exec_result = container.exec_run(
                cmd,
                stdout=True,
                stderr=True
            )
            
            output = exec_result.output.decode('utf-8') if isinstance(exec_result.output, bytes) else exec_result.output
            returncode = exec_result.exit_code
            
            return output, returncode
        except docker.errors.NotFound:
            logger.warning("Backend container not found for SQLMap")
            return "Backend container not found", -1
        except Exception as e:
            logger.error(f"SQLMap scan failed: {e}")
            return str(e), -1
    
    def parse_sqlmap_output(self, output: str) -> Dict[str, Any]:
        """SQLMap output'unu parse et"""
        vulnerabilities = []
        summary = {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0
        }
        
        # SQLMap output pattern'leri
        # Injection point detection
        injection_patterns = [
            r"\[INFO\] testing '(.+?)'",
            r"\[CRITICAL\] (.+?) is vulnerable",
            r"\[PAYLOAD\] (.+?)",
            r"\[TECHNIQUE\] (.+?)"
        ]
        
        # Vulnerability detection
        vuln_patterns = [
            r"is vulnerable",
            r"injection found",
            r"SQL injection"
        ]
        
        found_vulnerabilities = False
        current_vuln = None
        
        for line in output.split("\n"):
            # Vulnerability tespit edildi mi?
            if any(re.search(pattern, line, re.IGNORECASE) for pattern in vuln_patterns):
                found_vulnerabilities = True
                current_vuln = {
                    "name": "SQL Injection",
                    "description": line.strip(),
                    "severity": "high",
                    "type": "SQL Injection",
                    "evidence": line.strip()
                }
            
            # Injection point bilgisi
            if current_vuln and "testing" in line.lower():
                match = re.search(r"testing '(.+?)'", line, re.IGNORECASE)
                if match:
                    current_vuln["parameter"] = match.group(1)
            
            # Payload bilgisi
            if current_vuln and "payload" in line.lower():
                match = re.search(r"\[PAYLOAD\] (.+?)", line, re.IGNORECASE)
                if match:
                    current_vuln["payload"] = match.group(1)
        
        if found_vulnerabilities and current_vuln:
            vulnerabilities.append(current_vuln)
            summary["total"] = 1
            summary["high"] = 1
        elif "no injection" in output.lower() or "not vulnerable" in output.lower():
            # No vulnerability found
            pass
        else:
            # Belirsiz durum - output'u kaydet
            if output.strip():
                vulnerabilities.append({
                    "name": "SQL Injection Check",
                    "description": "SQLMap scan completed, check output for details",
                    "severity": "low",
                    "type": "Information",
                    "raw_output": output[:500]  # İlk 500 karakter
                })
                summary["total"] = 1
                summary["low"] = 1
        
        return {
            "vulnerabilities": vulnerabilities,
            "summary": summary,
            "raw_output": output[:1000] if output else ""  # İlk 1000 karakter
        }
    
    def run_sqlmap_scan(self, url: str, method: str = "GET", data: Optional[str] = None,
                        cookie: Optional[str] = None) -> Dict[str, Any]:
        """SQL injection test çalıştır"""
        if not self._is_whitelisted(url):
            return {
                "error": f"URL not in whitelist: {url}",
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
            }
        
        # SQLMap komutunu çalıştır
        output, returncode = self._run_sqlmap_command(url, method, data, cookie)
        
        if returncode == -1:
            return {
                "error": "SQLMap scan failed or timeout",
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0},
                "raw_output": output[:500] if output else ""
            }
        
        # Output'u parse et
        result = self.parse_sqlmap_output(output)
        
        return result

