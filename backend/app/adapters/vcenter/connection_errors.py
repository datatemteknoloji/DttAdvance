"""vCenter bağlantı hatalarını kullanıcıya anlamlı nedenlere ayıran yardımcılar.

`PyVmomiAdapter.connect()` tüm hataları yutup `False` döndürüyordu; bu yüzden kullanıcı
"port kapalı" ile "şifre yanlış" arasındaki farkı göremiyordu. Burada bir istisnayı
(zincirindeki neden dahil) sınıflandırıp sabit bir kod ve Türkçe mesaj üretiyoruz.
"""

from __future__ import annotations

import socket
import ssl
from typing import Iterator, Optional

# Hata kodları (API yanıtında ve loglarda kullanılır)
INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
DNS_ERROR = "DNS_ERROR"
CONNECTION_REFUSED = "CONNECTION_REFUSED"
TIMEOUT = "TIMEOUT"
SSL_ERROR = "SSL_ERROR"
NETWORK_ERROR = "NETWORK_ERROR"
NOT_VSPHERE = "NOT_VSPHERE"
UNKNOWN = "UNKNOWN"


class VCenterConnectionError(Exception):
    """Sınıflandırılmış vCenter bağlantı hatası."""

    def __init__(self, code: str, message: str, detail: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


def _iter_chain(exc: BaseException) -> Iterator[BaseException]:
    """İstisna zincirini (cause/context) döngüsüz dolaşır."""
    seen = set()
    stack = [exc]
    while stack:
        cur = stack.pop(0)
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        yield cur
        stack.append(getattr(cur, "__cause__", None))
        stack.append(getattr(cur, "__context__", None))


def classify_connection_error(exc: BaseException, hostname: str, port: int) -> VCenterConnectionError:
    """Ham istisnayı VCenterConnectionError'a çevirir."""
    if isinstance(exc, VCenterConnectionError):
        return exc

    target = f"{hostname}:{port}"
    chain = list(_iter_chain(exc))
    text = " | ".join(f"{type(e).__name__}: {e}" for e in chain).lower()

    try:
        from pyVmomi import vim

        invalid_login = vim.fault.InvalidLogin
    except Exception:  # pragma: no cover - pyVmomi yoksa yalnızca metinle eşleştir
        invalid_login = ()

    # 1) Kimlik doğrulama: bağlantı kuruldu ama hesap reddedildi
    if (invalid_login and any(isinstance(e, invalid_login) for e in chain)) or (
        "incorrect user name or password" in text
        or "invalidlogin" in text
        or "cannot complete login" in text
    ):
        return VCenterConnectionError(
            INVALID_CREDENTIALS,
            "Kullanıcı adı veya şifre hatalı. Hesap kilitli ya da bu vCenter'a girişe yetkisiz olabilir.",
            detail=str(exc),
        )

    # 2) DNS
    if any(isinstance(e, socket.gaierror) for e in chain) or "name or service not known" in text \
            or "temporary failure in name resolution" in text or "nodename nor servname" in text:
        return VCenterConnectionError(
            DNS_ERROR,
            f"Sunucu adı çözümlenemedi: {hostname}. DNS kaydını kontrol edin veya vCenter'ı IP adresiyle ekleyin.",
            detail=str(exc),
        )

    # 3) Bağlantı reddedildi (port kapalı / servis yok)
    if any(isinstance(e, ConnectionRefusedError) for e in chain) or "connection refused" in text:
        return VCenterConnectionError(
            CONNECTION_REFUSED,
            f"{target} bağlantıyı reddetti. Port kapalı veya servis çalışmıyor; port numarasını ve firewall kurallarını kontrol edin.",
            detail=str(exc),
        )

    # 4) Zaman aşımı (genelde firewall paketi düşürüyor)
    if any(isinstance(e, (socket.timeout, TimeoutError)) for e in chain) or "timed out" in text \
            or "timeout" in text:
        return VCenterConnectionError(
            TIMEOUT,
            f"{target} adresine zaman aşımı: sunucu yanıt vermiyor. Uygulama sunucusundan bu adrese erişimi (firewall/yönlendirme) kontrol edin.",
            detail=str(exc),
        )

    # 5) SSL/TLS
    if any(isinstance(e, ssl.SSLError) for e in chain) or "certificate" in text or "ssl" in text:
        return VCenterConnectionError(
            SSL_ERROR,
            f"{target} için TLS/sertifika hatası. Sertifika doğrulaması başarısız olabilir veya bu port HTTPS sunmuyor.",
            detail=str(exc),
        )

    # 6) Ağ yolu yok / ulaşılamıyor
    if any(isinstance(e, OSError) for e in chain) and (
        "no route to host" in text or "network is unreachable" in text or "host is unreachable" in text
    ):
        return VCenterConnectionError(
            NETWORK_ERROR,
            f"{target} adresine ağ yolu yok (route/firewall). Ağ erişimini kontrol edin.",
            detail=str(exc),
        )

    # 7) vSphere API cevap vermiyor (yanlış servis/port)
    if "404" in text or "not found" in text or "bad status line" in text or "invalid response" in text \
            or "remote end closed" in text:
        return VCenterConnectionError(
            NOT_VSPHERE,
            f"{target} bir vSphere (vCenter/ESXi) SDK servisi gibi yanıt vermiyor. Hostname ve port'u kontrol edin.",
            detail=str(exc),
        )

    return VCenterConnectionError(
        UNKNOWN,
        f"vCenter bağlantısı kurulamadı ({type(exc).__name__}): {str(exc)[:200]}",
        detail=str(exc),
    )
