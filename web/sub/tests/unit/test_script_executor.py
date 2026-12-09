"""Unit тесты скриптов подготовки подписки (prepare_sub) из seed через template_runner."""

import base64
import json
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from web.sub.tests.utils.prepare_sub_helpers import render_config_link_for_test


@pytest.fixture
def seed_protocol_templates():
    seed_path = Path(__file__).resolve().parents[3] / "db" / "seed_data.json"
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    return seed["proto_templates"]


@pytest.fixture
def xray_vmess_tls_ws_template(seed_protocol_templates):
    return next(item for item in seed_protocol_templates if item["title"] == "xray-vmess-tls-ws")


@pytest.mark.asyncio
async def test_xray_vmess_tls_ws_link_negotiates_http11(xray_vmess_tls_ws_template, template_runtime):
    """VMess поверх WebSocket не должен предлагать HTTP/2 в ALPN."""
    template = xray_vmess_tls_ws_template
    node_config = {
        "inbounds": [
            {
                "port": 443,
                "streamSettings": {
                    "network": "ws",
                    "security": "tls",
                    "tlsSettings": {"serverName": "example.com"},
                    "wsSettings": {"path": "/ws"},
                },
            }
        ],
    }
    _, client = template_runtime
    rows = [
        {
            "user_obj": {"user_uuid": "550e8400-e29b-41d4-a716-446655440000"},
            "config_link": render_config_link_for_test(template["url_tmp"], node_config),
            "n_address": "example.com",
            "n_title": "Test Node",
        }
    ]
    [variants] = await client.run(
        template["sub_prepare_script"],
        "prepare_sub",
        [rows],
        libraries=template["sub_required_libs"],
        deadline_seconds=2,
        batch=True,
    )
    link = variants["config_link"]["default"]
    assert link.startswith("vmess://")
    config = json.loads(base64.b64decode(link.removeprefix("vmess://"), validate=True))
    assert (config["net"], config["tls"], config["alpn"]) == ("ws", "tls", "http/1.1")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("suffix", "port", "salamander"),
    [
        ("", "443", False),
        ("-hopping", "20000-20099", False),
        ("-salamander", "443", True),
        ("-salamander-hopping", "20000-20099", True),
    ],
)
async def test_hysteria_seed_subscription_matches_userpass(
    seed_protocol_templates,
    suffix,
    port,
    salamander,
    template_runtime,
):
    """Все варианты Hysteria2 передают имя пользователя и пароль в URI."""
    template = next(item for item in seed_protocol_templates if item["title"] == f"hysteria-hy2-tls{suffix}")
    node_config = {"obfs": {"salamander": {"password": "test-obfs-password"}}} if salamander else {}
    _, client = template_runtime
    rows = [
        {
            "user_obj": {
                "user_sub_id": "14",
                "user_uuid": "550e8400-e29b-41d4-a716-446655440000",
                "node_proto_port": 443,
                "node_hop_start": 20000,
                "node_hop_end": 20099,
                "node_sni": "example.com",
            },
            "config_link": render_config_link_for_test(template["url_tmp"], node_config),
            "n_address": "example.com",
            "n_title": "Test%20Node",
        }
    ]
    [variants] = await client.run(
        template["sub_prepare_script"],
        "prepare_sub",
        [rows],
        libraries=template["sub_required_libs"],
        deadline_seconds=2,
        batch=True,
    )
    link = urlsplit(variants["config_link"]["default"])
    userpass, address = link.netloc.rsplit("@", 1)
    assert link.scheme == "hysteria2"
    assert unquote(userpass) == "14:550e8400-e29b-41d4-a716-446655440000"
    assert address == f"example.com:{port}"
    query = parse_qs(link.query)
    assert query["sni"] == ["example.com"]
    if salamander:
        assert query["obfs"] == ["salamander"]
        assert query["obfs-password"] == ["test-obfs-password"]
