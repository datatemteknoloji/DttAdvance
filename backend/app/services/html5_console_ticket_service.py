import hashlib
import json
import secrets
from dataclasses import dataclass
from typing import Optional

from app.core.logging import get_logger
from app.services.cache_service import redis_client

logger = get_logger(__name__)

HTML5_CONSOLE_TICKET_TTL_SECONDS = 60
_TICKET_KEY_PREFIX = "html5_console_ticket:"
_CONSUME_TICKET_SCRIPT = """
local value = redis.call('GET', KEYS[1])
if value then
    redis.call('DEL', KEYS[1])
end
return value
"""


class Html5ConsoleTicketError(RuntimeError):
    """Raised when a console ticket cannot be issued or consumed."""


@dataclass(frozen=True)
class Html5ConsoleTicket:
    username: str
    vm_id: int


def _ticket_key(ticket: str) -> str:
    ticket_hash = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
    return f"{_TICKET_KEY_PREFIX}{ticket_hash}"


def create_html5_console_ticket(
    *,
    username: str,
    vm_id: int,
    ttl_seconds: int = HTML5_CONSOLE_TICKET_TTL_SECONDS,
) -> str:
    """Create a short-lived opaque ticket for one HTML5 console WebSocket handshake."""
    if not username or vm_id <= 0:
        raise ValueError("username and vm_id are required")

    payload = json.dumps({"username": username, "vm_id": vm_id}, separators=(",", ":"))

    try:
        for _ in range(3):
            ticket = secrets.token_urlsafe(32)
            created = redis_client.set(_ticket_key(ticket), payload, ex=ttl_seconds, nx=True)
            if created:
                return ticket
    except Exception as exc:
        logger.warning("Failed to create HTML5 console ticket: %s", exc)
        raise Html5ConsoleTicketError("Console ticket could not be created") from exc

    raise Html5ConsoleTicketError("Console ticket collision retry limit reached")


def consume_html5_console_ticket(ticket: str, *, vm_id: int) -> Optional[Html5ConsoleTicket]:
    """Atomically consume a ticket and ensure it belongs to the requested VM."""
    if not ticket or vm_id <= 0:
        return None

    try:
        raw_payload = redis_client.eval(_CONSUME_TICKET_SCRIPT, 1, _ticket_key(ticket))
    except Exception as exc:
        logger.warning("Failed to consume HTML5 console ticket: %s", exc)
        raise Html5ConsoleTicketError("Console ticket could not be consumed") from exc

    if not raw_payload:
        return None

    if isinstance(raw_payload, bytes):
        raw_payload = raw_payload.decode("utf-8")

    try:
        payload = json.loads(raw_payload)
        ticket_vm_id = int(payload.get("vm_id"))
        username = str(payload.get("username") or "")
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("Invalid HTML5 console ticket payload: %s", exc)
        return None

    if ticket_vm_id != vm_id or not username:
        logger.warning("HTML5 console ticket rejected for vm_id=%s", vm_id)
        return None

    return Html5ConsoleTicket(username=username, vm_id=ticket_vm_id)
