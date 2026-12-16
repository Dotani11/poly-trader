"""Unit tests for opt-in POLYMARKET_BUILDER_CODE support in polymarket_orders."""
import logging
import sys
from types import SimpleNamespace

import pytest

from config.settings import Settings
from execution import polymarket_orders


@pytest.fixture(autouse=True)
def _reset_client_cache():
    """Ensure cached CLOB client state never leaks across tests."""
    polymarket_orders._client_cache["client"] = None
    polymarket_orders._client_cache["ts"] = 0.0
    polymarket_orders._client_cache["deposit_wallet"] = ""
    yield
    polymarket_orders._client_cache["client"] = None
    polymarket_orders._client_cache["ts"] = 0.0
    polymarket_orders._client_cache["deposit_wallet"] = ""


def _install_fake_sdk(monkeypatch):
    """Register minimal py_clob_client_v2 stubs and capture ClobClient kwargs."""
    captured = {}

    class FakeBuilderConfig:
        def __init__(self, builder_code: str):
            self.builder_code = builder_code

    class FakeApiCreds:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeClobClient:
        def __init__(self, **kwargs):
            captured.clear()
            captured.update(kwargs)
            self.builder_config = kwargs.get("builder_config")

    fake_types = SimpleNamespace(BuilderConfig=FakeBuilderConfig)
    fake_root = SimpleNamespace(
        ClobClient=FakeClobClient,
        ApiCreds=FakeApiCreds,
        SignatureTypeV2=SimpleNamespace(POLY_1271=1),
        BuilderConfig=FakeBuilderConfig,
    )
    monkeypatch.setitem(sys.modules, "py_clob_client_v2", fake_root)
    monkeypatch.setitem(sys.modules, "py_clob_client_v2.clob_types", fake_types)
    return captured, FakeBuilderConfig


def _configure_dummy_creds(monkeypatch):
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_private_key", "0x" + "11" * 32)
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_api_key", "key")
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_api_secret", "secret")
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_api_passphrase", "pass")
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_deposit_wallet", "0x" + "22" * 20)


def test_unset_builder_code_is_silent_noop(monkeypatch, caplog):
    captured, _ = _install_fake_sdk(monkeypatch)
    _configure_dummy_creds(monkeypatch)
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_builder_code", "")
    monkeypatch.delenv("POLYMARKET_BUILDER_CODE", raising=False)

    with caplog.at_level(logging.WARNING):
        client = polymarket_orders._get_client()

    assert "builder_config" not in captured
    assert client.builder_config is None
    assert not any("BUILDER_CODE" in r.message for r in caplog.records)


@pytest.mark.parametrize(
    "raw",
    [
        "0x" + "AbCd1234" * 8,
        "0X" + "AbCd1234" * 8,
        "AbCd1234" * 8,
    ],
)
def test_valid_builder_code_variants_normalize_lowercase(monkeypatch, raw):
    captured, FakeBuilderConfig = _install_fake_sdk(monkeypatch)
    _configure_dummy_creds(monkeypatch)
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_builder_code", raw)
    monkeypatch.delenv("POLYMARKET_BUILDER_CODE", raising=False)

    client = polymarket_orders._get_client()

    assert "builder_config" in captured
    assert isinstance(captured["builder_config"], FakeBuilderConfig)
    assert client.builder_config.builder_code == "0x" + ("abcd1234" * 8)


@pytest.mark.parametrize(
    "bad",
    [
        "0x" + "0" * 64,
        "0" * 64,
        "0x1234",
        "0x" + "zz" * 32,
        "not-a-hex-code",
    ],
)
def test_invalid_or_zero_builder_code_warns_and_omits(monkeypatch, caplog, bad):
    captured, _ = _install_fake_sdk(monkeypatch)
    _configure_dummy_creds(monkeypatch)
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_builder_code", bad)
    monkeypatch.delenv("POLYMARKET_BUILDER_CODE", raising=False)

    with caplog.at_level(logging.WARNING):
        client = polymarket_orders._get_client()

    assert "builder_config" not in captured
    assert client.builder_config is None
    assert any("POLYMARKET_BUILDER_CODE" in r.message for r in caplog.records)


def test_env_var_fallback_when_setting_blank(monkeypatch):
    captured, FakeBuilderConfig = _install_fake_sdk(monkeypatch)
    _configure_dummy_creds(monkeypatch)
    monkeypatch.setattr(polymarket_orders.settings, "polymarket_builder_code", "")
    monkeypatch.setenv("POLYMARKET_BUILDER_CODE", "0x" + "9f" * 32)

    client = polymarket_orders._get_client()

    assert isinstance(captured.get("builder_config"), FakeBuilderConfig)
    assert client.builder_config.builder_code == "0x" + ("9f" * 32)


def test_settings_reads_polymarket_builder_code_from_env(monkeypatch):
    expected = "0x" + "ab" * 32
    monkeypatch.setenv("POLYMARKET_BUILDER_CODE", expected)
    cfg = Settings(_env_file=None)
    assert cfg.polymarket_builder_code == expected
