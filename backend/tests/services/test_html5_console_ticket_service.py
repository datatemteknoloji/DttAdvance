import pytest

from app.services import html5_console_ticket_service as ticket_service
from app.services.html5_console_ticket_service import (
    Html5ConsoleTicketError,
    consume_html5_console_ticket,
    create_html5_console_ticket,
)


class FakeRedis:
    def __init__(self):
        self.store = {}

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    def eval(self, script, numkeys, key):
        return self.store.pop(key, None)


@pytest.mark.unit
def test_html5_console_ticket_is_short_lived_opaque_and_single_use(monkeypatch):
    fake_redis = FakeRedis()
    monkeypatch.setattr(ticket_service, "redis_client", fake_redis)
    monkeypatch.setattr(ticket_service.secrets, "token_urlsafe", lambda size: "opaque-ticket")

    ticket = create_html5_console_ticket(username="alice", vm_id=42, ttl_seconds=30)

    assert ticket == "opaque-ticket"
    assert "alice" not in ticket
    assert "42" not in ticket

    consumed = consume_html5_console_ticket(ticket, vm_id=42)
    assert consumed is not None
    assert consumed.username == "alice"
    assert consumed.vm_id == 42

    assert consume_html5_console_ticket(ticket, vm_id=42) is None


@pytest.mark.unit
def test_html5_console_ticket_is_bound_to_vm_id(monkeypatch):
    fake_redis = FakeRedis()
    monkeypatch.setattr(ticket_service, "redis_client", fake_redis)
    monkeypatch.setattr(ticket_service.secrets, "token_urlsafe", lambda size: "vm-bound-ticket")

    ticket = create_html5_console_ticket(username="alice", vm_id=42)

    assert consume_html5_console_ticket(ticket, vm_id=43) is None
    assert consume_html5_console_ticket(ticket, vm_id=42) is None


@pytest.mark.unit
def test_html5_console_ticket_fails_closed_when_cache_unavailable(monkeypatch):
    class BrokenRedis:
        def set(self, *args, **kwargs):
            raise RuntimeError("redis down")

    monkeypatch.setattr(ticket_service, "redis_client", BrokenRedis())

    with pytest.raises(Html5ConsoleTicketError):
        create_html5_console_ticket(username="alice", vm_id=42)
