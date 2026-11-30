import base64
import json
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import pytest

from web.sub.api.handlers.prepare_func import create_vpn_like_user, normalize_url
from web.sub.sandbox.script_executor import ScriptExecutor
from web.sub.tests.utils.prepare_sub_helpers import render_config_link_for_test

TEST_UUID = "550e8400-e29b-41d4-a716-446655440000"

VMESS_INBOUND_CONFIGS = {
    "xray-vmess-tls-grpc": {
        "port": 443,
        "streamSettings": {
            "network": "grpc",
            "security": "tls",
            "grpcSettings": {"serviceName": "vmess-service"},
            "tlsSettings": {"serverName": "tls.example"},
        },
    },
    "singbox-vmess-tls-grpc": {
        "listen_port": 443,
        "tls": {"server_name": "tls.example"},
        "transport": {"type": "grpc", "service_name": "vmess-service"},
    },
}


@pytest.fixture(scope="module")
def seed_templates():
    path = Path(__file__).resolve().parents[3] / "db" / "seed_data.json"
    return {template["title"]: template for template in json.loads(path.read_bytes())["proto_templates"]}


async def prepare_link(template, inbound, subscription_client):
    ok, user_obj = create_vpn_like_user(
        user_uuid=TEST_UUID,
        user_sub_id=14,
        required_user_data_obj=template["required_user_data_obj"],
        constant_user_data_obj=template["constant_user_data_obj"],
        constant_node_data_obj={"sub_link_grpc_mode": "gun", "sub_link_fp": "chrome"},
    )
    assert ok, user_obj
    ok, link = await ScriptExecutor.executing_link_processing(
        sub_prepare_script=template["sub_prepare_script"],
        required_libs=template["sub_required_libs"],
        user_obj=user_obj,
        config_link={
            "conf_url": render_config_link_for_test(template["url_tmp"], {"inbounds": [inbound]}),
            "n_address": "vpn.example",
            "n_title": quote("Тестовая нода"),
        },
        subscription_client=subscription_client,
    )
    assert ok, link
    return normalize_url(link)


def karing_outbound(link):
    uri = urlsplit(link)
    assert (uri.scheme, uri.netloc, uri.path) == ("ulink", "install", "/")
    query = parse_qs(uri.query)
    assert query["format"] == ["json"]
    [outbound] = json.loads(base64.b64decode(query["content"][0], validate=True))
    return outbound


@pytest.mark.parametrize("title", VMESS_INBOUND_CONFIGS)
@pytest.mark.asyncio
async def test_vmess_grpc_template_builds_client_link(seed_templates, title):
    template = seed_templates[title]
    inbound = VMESS_INBOUND_CONFIGS[title]
    karing = await prepare_link(template, inbound, "karing")
    assert karing_outbound(karing) == {
        "type": "vmess",
        "tag": "Тестовая нода",
        "server": "vpn.example",
        "server_port": 443,
        "uuid": TEST_UUID,
        "security": "aes-128-gcm",
        "alter_id": 0,
        "tls": {"enabled": True, "server_name": "tls.example"},
        "transport": {"type": "grpc", "service_name": "vmess-service"},
    }
    happ = await prepare_link(template, inbound, "happ")
    assert happ.startswith("vmess://")
    config = json.loads(base64.b64decode(happ.removeprefix("vmess://"), validate=True))
    assert (config["net"], config["path"], config["type"], config["scy"]) == ("grpc", "vmess-service", "gun", "auto")


@pytest.mark.asyncio
async def test_trojan_httpupgrade_template_builds_client_link(seed_templates):
    template = seed_templates["singbox-trojan-tls-httpupgrade"]
    inbound = {
        "listen_port": 443,
        "tls": {"server_name": "tls.example"},
        "transport": {"type": "httpupgrade", "path": "/trojan-check"},
    }
    karing = await prepare_link(template, inbound, "karing")
    assert karing_outbound(karing) == {
        "type": "trojan",
        "tag": "Тестовая нода",
        "server": "vpn.example",
        "server_port": 443,
        "password": TEST_UUID,
        "tls": {
            "enabled": True,
            "server_name": "tls.example",
            "utls": {"enabled": True, "fingerprint": "chrome"},
        },
        "transport": {"type": "httpupgrade", "path": "/trojan-check", "host": "tls.example"},
    }
    happ = await prepare_link(template, inbound, "happ")
    uri = urlsplit(happ)
    assert uri.scheme == "trojan"
    assert uri.username == TEST_UUID
    assert parse_qs(uri.query)["path"] == ["/trojan-check"]
