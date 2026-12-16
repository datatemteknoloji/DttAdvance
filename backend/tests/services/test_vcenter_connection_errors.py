"""vCenter bağlantı hatası sınıflandırması ve connect_or_raise davranışı."""

import socket
import ssl
from unittest.mock import patch

import pytest
from pyVmomi import vim

from app.adapters.vcenter import connection_errors as ce
from app.adapters.vcenter.connection_errors import (
    VCenterConnectionError,
    classify_connection_error,
)
from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter


def _classify(exc, host="vc.example.local", port=443):
    return classify_connection_error(exc, host, port)


def test_invalid_login_is_credentials_error():
    result = _classify(vim.fault.InvalidLogin())
    assert result.code == ce.INVALID_CREDENTIALS
    assert "şifre" in result.message.lower()


def test_invalid_login_wrapped_in_cause_chain():
    try:
        try:
            raise vim.fault.InvalidLogin()
        except vim.fault.InvalidLogin as inner:
            raise RuntimeError("login failed") from inner
    except RuntimeError as outer:
        assert _classify(outer).code == ce.INVALID_CREDENTIALS


def test_connection_refused_mentions_target():
    result = _classify(ConnectionRefusedError(111, "Connection refused"), "10.0.0.5", 443)
    assert result.code == ce.CONNECTION_REFUSED
    assert "10.0.0.5:443" in result.message


def test_timeout_classified():
    assert _classify(socket.timeout("timed out")).code == ce.TIMEOUT
    assert _classify(TimeoutError("timed out")).code == ce.TIMEOUT


def test_dns_failure_classified():
    result = _classify(socket.gaierror(-2, "Name or service not known"), "nope.invalid", 443)
    assert result.code == ce.DNS_ERROR
    assert "nope.invalid" in result.message


def test_ssl_error_classified():
    assert _classify(ssl.SSLError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")).code == ce.SSL_ERROR


def test_no_route_is_network_error():
    assert _classify(OSError(113, "No route to host")).code == ce.NETWORK_ERROR


def test_unknown_error_keeps_type_in_message():
    result = _classify(ValueError("boom"))
    assert result.code == ce.UNKNOWN
    assert "ValueError" in result.message


def test_already_classified_error_passes_through():
    original = VCenterConnectionError(ce.TIMEOUT, "x")
    assert classify_connection_error(original, "h", 1) is original


def test_connect_or_raise_raises_classified_error_and_connect_returns_false():
    adapter = PyVmomiAdapter("vc.example.local", 443, "user", "pw")
    with patch("app.adapters.vcenter.pyvmomi_adapter.SmartConnect", side_effect=ConnectionRefusedError(111, "refused")):
        with pytest.raises(VCenterConnectionError) as exc:
            adapter.connect_or_raise()
        assert exc.value.code == ce.CONNECTION_REFUSED
        assert adapter.connect() is False


def test_connect_or_raise_passes_timeout_only_when_given():
    adapter = PyVmomiAdapter("vc.example.local", 443, "user", "pw")

    class _SI:
        def RetrieveContent(self):
            return object()

    with patch("socket.create_connection") as cc, patch(
        "app.adapters.vcenter.pyvmomi_adapter.SmartConnect", return_value=_SI()
    ) as sc:
        adapter.connect_or_raise(timeout=7)
        assert sc.call_args.kwargs["httpConnectionTimeout"] == 7
        # TCP ön kontrolü de aynı zaman aşımıyla yapılmalı (SmartConnect TCP connect'i sınırlamaz)
        assert cc.call_args.kwargs["timeout"] == 7
    with patch("app.adapters.vcenter.pyvmomi_adapter.SmartConnect", return_value=_SI()) as sc:
        assert adapter.connect() is True
        assert "httpConnectionTimeout" not in sc.call_args.kwargs


def test_vmrc_userpass_url_is_never_built():
    """Güvenlik: servis hesabı şifresi içeren VMRC URL'i kodda bulunmamalı."""
    import inspect

    from app.adapters.vcenter import pyvmomi_adapter

    source = inspect.getsource(pyvmomi_adapter)
    assert "vmrc_url_username_password" not in source
    assert "password_encoded" not in source
