"""Регрессионные тесты валидатора ALLOWED_IPS / TRUSTED_PROXIES (B-21)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from web.config_dir.config import Settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", set()),
        ("   ", set()),
        (" , , ", set()),
        ([], set()),
        ("127.0.0.1", {"127.0.0.1"}),
        ("127.0.0.1, , 10.0.0.1 ", {"127.0.0.1", "10.0.0.1"}),
        (["127.0.0.1", "", " ::1 "], {"127.0.0.1", "::1"}),
    ],
)
def test_allowed_ips_validator_accepts_empty_and_trims_valid_ips(raw: str | list[str], expected: set[str]):
    """Ловит поломку B-21: пустая строка ALLOWED_IPS='' падала в IPvAnyAddress вместо пустого множества."""
    assert Settings.allowed_ips_validator(raw) == expected


@pytest.mark.parametrize("bad_value", ["not-an-ip", "127.0.0.1, 999.999.999.999"])
def test_allowed_ips_validator_still_rejects_invalid_ip(bad_value: str):
    """Ловит регрессию: некорректный непустой IP по-прежнему обязан отклоняться."""
    with pytest.raises((ValueError, ValidationError)):
        Settings.allowed_ips_validator(bad_value)
