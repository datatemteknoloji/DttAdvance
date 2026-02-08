"""
Nuclei Adapter
OS/Network active vulnerability scanning with template-based exploit testing
"""
import subprocess
import json
import socket
import os
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def get_server_ip_or_hostname() -> str:
    """
    Server'ın IP veya hostname'ini dinamik olarak al
    Priority:
    1. Environment variable (NUCLEI_TARGET veya DATACOP_IP)
    2. Hostname environment variable + IP resolve
    3. socket.gethostname() ile hostname + IP resolve
    4. Primary network interface IP (Linux ip command)
    5. Localhost fallback (127.0.0.1)
    """
    # 1. Environment variable kontrolü
    target = os.getenv("NUCLEI_TARGET") or os.getenv("DATACOP_IP") or settings.NUCLEI_TARGET
    if target:
        logger.info(f"Using target from environment/config: {target}")
        return target
    
    # 2. Hostname environment variable
    hostname = os.getenv("HOSTNAME") or os.getenv("HOST")
    if hostname:
        try:
            ip = socket.gethostbyname(hostname)
            logger.info(f"Resolved hostname '{hostname}' to IP: {ip}")
            return ip
        except Exception as e:
            logger.warning(f"Could not resolve hostname '{hostname}': {e}, using hostname as-is")
            return hostname
    
    # 3. socket.gethostname()
    try:
        hostname = socket.gethostname()
        ip = socket.gethostbyname(hostname)
        logger.info(f"Using hostname '{hostname}' resolved to IP: {ip}")
        return ip
    except Exception as e:
        logger.warning(f"Could not resolve hostname: {e}")
    
    # 4. Primary network interface IP (Linux)
    try:
        result = subprocess.run(
            ["ip", "route", "get", "8.8.8.8"],
            capture_output=True,
            text=True,
            timeout=2
        )
        if result.returncode == 0:
            parts = result.stdout.strip().split()
            src_index = parts.index("src") if "src" in parts else -1
            if src_index != -1 and src_index + 1 < len(parts):
                ip = parts[src_index + 1]
                logger.info(f"Using primary network interface IP: {ip}")
                return ip
    except Exception as e:
        logger.warning(f"Could not get primary network interface IP: {e}")
    
    # 5. Fallback: localhost
    logger.warning("Could not determine server IP, using localhost (127.0.0.1)")
    return "127.0.0.1"


class NucleiAdapter:
    """Nuclei CLI wrapper adapter for active vulnerability scanning"""
    
    def __init__(self, target: Optional[str] = None):
        self.nuclei_binary = settings.NUCLEI_BINARY
        self.timeout = settings.NUCLEI_TIMEOUT
        self.target = target or get_server_ip_or_hostname()
        self.rate_limit = settings.NUCLEI_RATE_LIMIT
        self.severity_filter = settings.NUCLEI_SEVERITY.split(",")
        self.templates_path = settings.NUCLEI_TEMPLATES_PATH
        
    def _run_nuclei_command(self, cmd: List[str], timeout: Optional[int] = None) -> tuple[str, int]:
        """Nuclei komutunu çalıştır"""
        timeout = timeout or self.timeout
        
        try:
            # Nuclei binary var mı kontrol et
            check_cmd = ["which", self.nuclei_binary]
            result = subprocess.run(check_cmd, capture_output=True, text=True, timeout=5)
            if result.returncode != 0:
                logger.error(f"Nuclei binary not found: {self.nuclei_binary}")
                return f"Nuclei binary not found: {self.nuclei_binary}", -1
            
            # Nuclei komutunu çalıştır
            logger.info(f"Running Nuclei command: {' '.join(cmd)}")
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            
            return result.stdout, result.returncode
            
        except subprocess.TimeoutExpired:
            logger.error(f"Nuclei command timeout: {' '.join(cmd)}")
            return "Command timeout", -1
        except Exception as e:
            logger.error(f"Nuclei command failed: {e}")
            return str(e), -1
    
    def _parse_nuclei_json(self, json_output: str) -> Dict[str, Any]:
        """Nuclei JSON output'unu parse et"""
        vulnerabilities = []
        summary = {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "info": 0
        }
        
        try:
            # Nuclei JSON output: Array of findings
            findings = json.loads(json_output) if isinstance(json_output, str) else json_output
            
            if not isinstance(findings, list):
                findings = [findings] if findings else []
            
            for finding in findings:
                severity = finding.get("info", {}).get("severity", "").lower()
                if not severity:
                    severity = finding.get("severity", "").lower()
                
                # Map severity
                severity_mapped = "low"
                if severity == "critical":
                    severity_mapped = "critical"
                elif severity == "high":
                    severity_mapped = "high"
                elif severity == "medium":
                    severity_mapped = "medium"
                elif severity == "low":
                    severity_mapped = "low"
                elif severity == "info":
                    severity_mapped = "info"
                
                vulnerability = {
                    "name": finding.get("info", {}).get("name", finding.get("template-id", "Unknown")),
                    "description": finding.get("info", {}).get("description", ""),
                    "severity": severity_mapped,
                    "original_severity": severity,
                    "template_id": finding.get("template-id", ""),
                    "matched_at": finding.get("matched-at", finding.get("host", "")),
                    "extracted_results": finding.get("extracted-results", []),
                    "metadata": finding.get("info", {}).get("metadata", {}),
                    "reference": finding.get("info", {}).get("reference", []),
                    "tags": finding.get("info", {}).get("tags", []),
                    "cve_id": finding.get("info", {}).get("classification", {}).get("cve-id", []) if finding.get("info", {}).get("classification") else [],
                    "cvss_score": finding.get("info", {}).get("classification", {}).get("cvss-score", 0.0) if finding.get("info", {}).get("classification") else 0.0
                }
                
                vulnerabilities.append(vulnerability)
                summary["total"] += 1
                
                if severity_mapped == "critical":
                    summary["critical"] += 1
                elif severity_mapped == "high":
                    summary["high"] += 1
                elif severity_mapped == "medium":
                    summary["medium"] += 1
                elif severity_mapped == "low":
                    summary["low"] += 1
                else:
                    summary["info"] += 1
            
            return {
                "vulnerabilities": vulnerabilities,
                "summary": summary
            }
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Nuclei JSON: {e}")
            return {
                "vulnerabilities": [],
                "summary": summary,
                "error": f"Failed to parse JSON: {str(e)}"
            }
        except Exception as e:
            logger.error(f"Error parsing Nuclei output: {e}")
            return {
                "vulnerabilities": [],
                "summary": summary,
                "error": str(e)
            }
    
    def scan_target(self, target: Optional[str] = None) -> Dict[str, Any]:
        """Hedef IP/hostname'i Nuclei ile tarayarak aktif exploit testleri yap"""
        scan_target = target or self.target
        
        # Nuclei komutu oluştur
        cmd = [
            self.nuclei_binary,
            "-target", scan_target,
            "-json",
            "-rate-limit", str(self.rate_limit),
            "-severity", ",".join(self.severity_filter),
            "-silent",
            "-no-color"
        ]
        
        # Template path varsa ekle
        if self.templates_path:
            cmd.extend(["-t", self.templates_path])
        
        output, returncode = self._run_nuclei_command(cmd)
        
        if returncode != 0 and not output:
            return {
                "error": f"Nuclei scan failed for {scan_target}",
                "target": scan_target,
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
            }
        
        # Parse output (JSON lines format - her satır bir finding)
        findings = []
        if output:
            for line in output.strip().split("\n"):
                if line.strip():
                    try:
                        finding = json.loads(line)
                        findings.append(finding)
                    except json.JSONDecodeError:
                        continue
        
        # Parse findings
        parsed = self._parse_nuclei_json(findings if findings else [])
        
        return {
            "status": "completed",
            "target": scan_target,
            **parsed
        }
    
    def scan_all_containers(self, container_info: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Tüm container'ların network servislerini tara
        Args:
            container_info: Container bilgileri listesi [{"name": "...", "ip": "...", "ports": [...]}, ...]
        """
        all_vulnerabilities = []
        all_summary = {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "info": 0
        }
        container_results = {}
        
        for container in container_info:
            container_name = container.get("name", "unknown")
            container_ip = container.get("ip")
            container_ports = container.get("ports", [])
            
            if not container_ip:
                logger.warning(f"Skipping container {container_name}: no IP address")
                continue
            
            # Her container için tarama yap
            logger.info(f"Scanning container {container_name} at {container_ip}")
            result = self.scan_target(container_ip)
            
            # Port'lar varsa, her port için ayrı tarama yap (http://ip:port formatında)
            port_vulnerabilities = []
            for port_info in container_ports:
                port = port_info.get("private_port") or port_info.get("port")
                if port:
                    target_url = f"http://{container_ip}:{port}"
                    logger.info(f"Scanning container {container_name} port {port}: {target_url}")
                    port_result = self.scan_target(target_url)
                    if port_result.get("vulnerabilities"):
                        port_vulnerabilities.extend(port_result["vulnerabilities"])
                        # Summary'yi ekle
                        port_summary = port_result.get("summary", {})
                        all_summary["total"] += port_summary.get("total", 0)
                        all_summary["critical"] += port_summary.get("critical", 0)
                        all_summary["high"] += port_summary.get("high", 0)
                        all_summary["medium"] += port_summary.get("medium", 0)
                        all_summary["low"] += port_summary.get("low", 0)
                        all_summary["info"] += port_summary.get("info", 0)
            
            # Container IP için bulunan zafiyetleri ekle
            if result.get("vulnerabilities"):
                all_vulnerabilities.extend(result["vulnerabilities"])
                # Summary'yi ekle
                summary = result.get("summary", {})
                all_summary["total"] += summary.get("total", 0)
                all_summary["critical"] += summary.get("critical", 0)
                all_summary["high"] += summary.get("high", 0)
                all_summary["medium"] += summary.get("medium", 0)
                all_summary["low"] += summary.get("low", 0)
                all_summary["info"] += summary.get("info", 0)
            
            # Port zafiyetlerini de ekle
            if port_vulnerabilities:
                all_vulnerabilities.extend(port_vulnerabilities)
            
            # Container sonuçlarını kaydet
            container_results[container_name] = {
                "ip": container_ip,
                "ports": container_ports,
                "vulnerabilities": (result.get("vulnerabilities", []) + port_vulnerabilities),
                "summary": result.get("summary", {})
            }
        
        return {
            "status": "completed",
            "containers": container_results,
            "vulnerabilities": all_vulnerabilities,
            "summary": all_summary
        }

