"""LOG_LEVEL ayrıştırma ve API dokümantasyonu varsayılanı."""

import logging

from app.core.logging import _resolve_log_level


def test_log_level_defaults_to_info(monkeypatch):
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    assert _resolve_log_level() == logging.INFO


def test_log_level_parsing(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert _resolve_log_level() == logging.DEBUG
    monkeypatch.setenv("LOG_LEVEL", " warning ")
    assert _resolve_log_level() == logging.WARNING


def test_invalid_log_level_falls_back_to_info(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "verbose-please")
    assert _resolve_log_level() == logging.INFO
    monkeypatch.setenv("LOG_LEVEL", "")
    assert _resolve_log_level() == logging.INFO


def test_api_docs_disabled_by_default():
    from app.core.config import Settings

    assert Settings.model_fields["ENABLE_API_DOCS"].default is False
