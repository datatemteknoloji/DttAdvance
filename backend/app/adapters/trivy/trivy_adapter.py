"""
Trivy Adapter
Container ve OS package vulnerability scanning with CLI wrapper
"""
import subprocess
import json
import os
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class TrivyAdapter:
    """Trivy CLI wrapper adapter"""
    
    def __init__(self):
        self.trivy_binary = settings.TRIVY_BINARY
        self.timeout = settings.TRIVY_TIMEOUT
        self.scan_containers = settings.TRIVY_SCAN_CONTAINERS
        self.scan_images = settings.TRIVY_SCAN_IMAGES
        self.scan_host = settings.TRIVY_SCAN_HOST
    
    def _run_trivy_command(self, cmd: List[str], timeout: Optional[int] = None) -> tuple[str, int]:
        """Trivy komutunu çalıştır"""
        timeout = timeout or self.timeout
        
        try:
            # Trivy binary var mı kontrol et
            check_cmd = ["which", self.trivy_binary]
            result = subprocess.run(check_cmd, capture_output=True, text=True, timeout=5)
            if result.returncode != 0:
                logger.error(f"Trivy binary not found: {self.trivy_binary}")
                return f"Trivy binary not found: {self.trivy_binary}", -1
            
            # Trivy komutunu çalıştır
            logger.info(f"Running Trivy command: {' '.join(cmd)}")
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            
            return result.stdout, result.returncode
            
        except subprocess.TimeoutExpired:
            logger.error(f"Trivy command timeout: {' '.join(cmd)}")
            return "Command timeout", -1
        except Exception as e:
            logger.error(f"Trivy command failed: {e}")
            return str(e), -1
    
    def scan_image(self, image_name: str) -> Dict[str, Any]:
        """Docker image tarama: trivy image <image_name>"""
        cmd = [
            self.trivy_binary,
            "image",
            image_name,
            "--format", "json",
            "--quiet"
        ]
        
        output, returncode = self._run_trivy_command(cmd)
        
        if returncode != 0:
            return {
                "error": f"Trivy image scan failed for {image_name}",
                "image": image_name,
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
            }
        
        # Parse JSON output
        try:
            data = json.loads(output)
            return self._parse_trivy_json(data, image_name)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Trivy JSON output: {e}")
            return {
                "error": f"Failed to parse Trivy output for {image_name}",
                "image": image_name,
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0},
                "raw_output": output[:500]
            }
    
    def scan_container(self, container_name: str) -> Dict[str, Any]:
        """Container tarama: trivy container <container_name>"""
        cmd = [
            self.trivy_binary,
            "container",
            container_name,
            "--format", "json",
            "--quiet"
        ]
        
        output, returncode = self._run_trivy_command(cmd)
        
        if returncode != 0:
            return {
                "error": f"Trivy container scan failed for {container_name}",
                "container": container_name,
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
            }
        
        # Parse JSON output
        try:
            data = json.loads(output)
            return self._parse_trivy_json(data, container_name)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Trivy JSON output: {e}")
            return {
                "error": f"Failed to parse Trivy output for {container_name}",
                "container": container_name,
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0},
                "raw_output": output[:500]
            }
    
    def scan_host_fs(self, path: str = "/") -> Dict[str, Any]:
        """Host OS filesystem tarama: trivy fs /"""
        cmd = [
            self.trivy_binary,
            "fs",
            path,
            "--format", "json",
            "--quiet"
        ]
        
        output, returncode = self._run_trivy_command(cmd)
        
        if returncode != 0:
            return {
                "error": f"Trivy filesystem scan failed for {path}",
                "path": path,
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
            }
        
        # Parse JSON output
        try:
            data = json.loads(output)
            return self._parse_trivy_json(data, f"host-fs-{path}")
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Trivy JSON output: {e}")
            return {
                "error": f"Failed to parse Trivy output for {path}",
                "path": path,
                "vulnerabilities": [],
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0},
                "raw_output": output[:500]
            }
    
    def _parse_trivy_json(self, data: Dict[str, Any], target: str) -> Dict[str, Any]:
        """Trivy JSON output'unu vulnerability formatına çevir"""
        vulnerabilities = []
        summary = {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "informational": 0
        }
        
        # Trivy JSON structure
        # Results array içinde her bir target için vulnerabilities var
        results = data.get("Results", [])
        
        for result in results:
            target_name = result.get("Target", target)
            vulns = result.get("Vulnerabilities", [])
            
            for vuln in vulns:
                # Severity mapping
                severity = vuln.get("Severity", "").lower()
                severity_mapped = "low"
                
                if severity == "critical":
                    severity_mapped = "critical"
                elif severity == "high":
                    severity_mapped = "high"
                elif severity == "medium":
                    severity_mapped = "medium"
                elif severity == "low":
                    severity_mapped = "low"
                else:
                    severity_mapped = "informational"
                
                vulnerability = {
                    "name": vuln.get("VulnerabilityID", vuln.get("ID", "Unknown")),
                    "description": vuln.get("Description", ""),
                    "severity": severity_mapped,
                    "original_severity": severity,
                    "package": vuln.get("PkgName", ""),
                    "installed_version": vuln.get("InstalledVersion", ""),
                    "fixed_version": vuln.get("FixedVersion", ""),
                    "title": vuln.get("Title", ""),
                    "cwe_id": vuln.get("CweIDs", []),
                    "cve_id": vuln.get("VulnerabilityID", ""),
                    "cvss_score": vuln.get("CVSS", {}).get("nvd", {}).get("V3Score", 0.0) if isinstance(vuln.get("CVSS"), dict) else 0.0,
                    "references": vuln.get("References", []),
                    "target": target_name,
                    "class": result.get("Class", "")
                }
                
                vulnerabilities.append(vulnerability)
                
                if severity_mapped == "critical":
                    summary["critical"] += 1
                elif severity_mapped == "high":
                    summary["high"] += 1
                elif severity_mapped == "medium":
                    summary["medium"] += 1
                elif severity_mapped == "informational":
                    summary["informational"] += 1
                else:
                    summary["low"] += 1
        
        # Total'i kategorilerin toplamından hesapla (informational hariç)
        summary["total"] = summary["critical"] + summary["high"] + summary["medium"] + summary["low"]
        
        return {
            "vulnerabilities": vulnerabilities,
            "summary": summary,
            "target": target
        }
    
    def scan_all_images(self, image_names: List[str]) -> Dict[str, Any]:
        """Tüm Docker image'larını tara"""
        results = {}
        total_summary = {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0
        }
        
        for image_name in image_names:
            logger.info(f"Scanning Docker image: {image_name}")
            result = self.scan_image(image_name)
            results[image_name] = result
            
            # Summary'leri topla
            if "summary" in result:
                summary = result["summary"]
                total_summary["total"] += summary.get("total", 0)
                total_summary["critical"] += summary.get("critical", 0)
                total_summary["high"] += summary.get("high", 0)
                total_summary["medium"] += summary.get("medium", 0)
                total_summary["low"] += summary.get("low", 0)
        
        return {
            "images": results,
            "summary": total_summary
        }
    
    def scan_all_containers(self, container_names: List[str]) -> Dict[str, Any]:
        """Tüm container'ları tara (running ve stopped)"""
        if not self.scan_containers:
            return {
                "error": "Container scanning is disabled",
                "containers": {},
                "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
            }
        
        results = {}
        total_summary = {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0
        }
        
        for container_name in container_names:
            logger.info(f"Scanning container: {container_name}")
            result = self.scan_container(container_name)
            results[container_name] = result
            
            # Summary'leri topla
            if "summary" in result:
                summary = result["summary"]
                total_summary["total"] += summary.get("total", 0)
                total_summary["critical"] += summary.get("critical", 0)
                total_summary["high"] += summary.get("high", 0)
                total_summary["medium"] += summary.get("medium", 0)
                total_summary["low"] += summary.get("low", 0)
        
        return {
            "containers": results,
            "summary": total_summary
        }
    
    def scan_all(self, container_names: Optional[List[str]] = None, image_names: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Container ve Docker image taraması yap (host OS taraması yapılmaz)
        Args:
            container_names: Tarama yapılacak container isimleri listesi
            image_names: Tarama yapılacak Docker image isimleri listesi
        """
        result = {
            "containers": {},
            "images": {},
            "summary": {
                "total": 0,
                "critical": 0,
                "high": 0,
                "medium": 0,
                "low": 0
            }
        }
        
        # Container taraması
        if self.scan_containers and container_names:
            container_result = self.scan_all_containers(container_names)
            result["containers"] = container_result.get("containers", {})
            # Container summary'sini ana summary'ye ekle
            container_summary = container_result.get("summary", {})
            result["summary"]["total"] += container_summary.get("total", 0)
            result["summary"]["critical"] += container_summary.get("critical", 0)
            result["summary"]["high"] += container_summary.get("high", 0)
            result["summary"]["medium"] += container_summary.get("medium", 0)
            result["summary"]["low"] += container_summary.get("low", 0)
        
        # Docker image taraması
        if image_names:
            image_result = self.scan_all_images(image_names)
            result["images"] = image_result.get("images", {})
            # Image summary'sini ana summary'ye ekle
            image_summary = image_result.get("summary", {})
            result["summary"]["total"] += image_summary.get("total", 0)
            result["summary"]["critical"] += image_summary.get("critical", 0)
            result["summary"]["high"] += image_summary.get("high", 0)
            result["summary"]["medium"] += image_summary.get("medium", 0)
            result["summary"]["low"] += image_summary.get("low", 0)
        
        return result

