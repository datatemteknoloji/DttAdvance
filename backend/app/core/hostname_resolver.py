"""Hostname çözümleme yardımcıları: önce DNS, olmazsa host /etc/hosts.

Neden ayrı bir yardımcı?
- Container içinde ``socket.gethostbyname`` glibc sırasını (files -> dns) kullanır;
  yani /etc/hosts mount edilmişse DNS hiç sorgulanmaz.
- ``vmware-exporter`` (Alpine/musl) kendi başına DNS-önce davranışı sağlayamaz.
- Bu modül DNS'i doğrudan sorgular (dnspython) ve yalnızca DNS çözemezse
  hosts dosyalarına bakar. Sonuç IP olarak döner.
"""
from __future__ import annotations

import ipaddress
import os
from typing import Iterable, Optional, Sequence

from app.core.logging import get_logger

logger = get_logger(__name__)

# Backend container'ında host /etc/hosts dosyası /etc/hosts olarak mount edilir;
# bazı kurulumlarda ayrıca /etc/hosts_host kullanılmış olabilir.
DEFAULT_HOSTS_FILES: Sequence[str] = ("/etc/hosts_host", "/etc/hosts")
DEFAULT_DNS_TIMEOUT_SECONDS = 3.0


def is_ip_address(value: str) -> bool:
    try:
        ipaddress.ip_address((value or "").strip())
        return True
    except ValueError:
        return False


def resolve_via_dns(hostname: str, timeout: float = DEFAULT_DNS_TIMEOUT_SECONDS) -> Optional[str]:
    """Yalnızca DNS ile A kaydı çöz (hosts dosyasına bakmaz). Çözülemezse None."""
    try:
        import dns.resolver  # dnspython
    except Exception as e:  # pragma: no cover - dnspython yoksa DNS adımı atlanır
        logger.warning(f"dnspython kullanılamıyor, DNS adımı atlanıyor: {e}")
        return None

    try:
        resolver = dns.resolver.Resolver()  # /etc/resolv.conf
        resolver.timeout = timeout
        resolver.lifetime = timeout
        answer = resolver.resolve(hostname, "A", search=True)
        for rdata in answer:
            return rdata.to_text()
    except Exception as e:
        logger.info(f"DNS çözümlemesi başarısız: {hostname} ({type(e).__name__})")
    return None


def resolve_via_hosts_files(
    hostname: str, hosts_files: Iterable[str] = DEFAULT_HOSTS_FILES
) -> Optional[str]:
    """Hosts dosyalarında hostname için IPv4/IPv6 kaydı ara (loopback hariç)."""
    wanted = (hostname or "").strip().lower()
    if not wanted:
        return None
    for path in hosts_files:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for raw in f:
                    line = raw.split("#", 1)[0].strip()
                    if not line:
                        continue
                    parts = line.split()
                    if len(parts) < 2:
                        continue
                    ip, names = parts[0], [n.lower() for n in parts[1:]]
                    if wanted in names and is_ip_address(ip):
                        if ipaddress.ip_address(ip).is_loopback:
                            continue
                        return ip
        except Exception as e:
            logger.warning(f"Hosts dosyası okunamadı: {path}: {e}")
    return None


def resolve_dns_first(
    hostname: str,
    hosts_files: Iterable[str] = DEFAULT_HOSTS_FILES,
    timeout: float = DEFAULT_DNS_TIMEOUT_SECONDS,
) -> Optional[str]:
    """Önce DNS, olmazsa hosts dosyası. Hiçbiri çözemezse None.

    Hostname zaten bir IP ise aynen döner.
    """
    host = (hostname or "").strip()
    if not host:
        return None
    if is_ip_address(host):
        return host

    ip = resolve_via_dns(host, timeout=timeout)
    if ip:
        return ip

    ip = resolve_via_hosts_files(host, hosts_files)
    if ip:
        logger.info(f"Hostname hosts dosyasından çözüldü: {host} -> {ip}")
        return ip
    return None
