import base64
import json
from configparser import ConfigParser
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import pytest

from template_runner import create_vpn_like_user
from template_runner.runtime.execution import execute
from web.sub.api.handlers.prepare_func import normalize_url
from web.sub.tests.utils.prepare_sub_helpers import render_config_link_for_test

SUB_PERMITTED = frozenset({"base64", "urllib", "cryptography", "hashlib", "uuid", "ipaddress", "ast", "random"})

TEST_UUID = "550e8400-e29b-41d4-a716-446655440000"


def test_saved_constants_cannot_override_subscription_identity():
    success, user = create_vpn_like_user(
        TEST_UUID,
        14,
        {"user_uuid": "{USER_UUID}", "user_sub_id": "{USER_SUB_ID}"},
        {"user_uuid": "old-template-uuid", "level": 0},
        {"user_sub_id": "99", "level": 1},
    )

    assert success
    assert user == {"user_uuid": TEST_UUID, "user_sub_id": "14", "level": 1}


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


async def prepare_location(template, inbound):
    ok, user_obj = create_vpn_like_user(
        user_uuid=TEST_UUID,
        user_sub_id=14,
        required_user_data_obj=template["required_user_data_obj"],
        constant_user_data_obj=template["constant_user_data_obj"],
        constant_node_data_obj={"sub_link_grpc_mode": "gun", "sub_link_fp": "chrome"},
    )
    assert ok, user_obj
    [variants] = await execute(
        template["sub_prepare_script"],
        "prepare_sub",
        [
            [
                {
                    "user_obj": user_obj,
                    "config_link": render_config_link_for_test(template["url_tmp"], {"inbounds": [inbound]}),
                    "n_address": "vpn.example",
                    "n_title": quote("Тестовая нода"),
                }
            ]
        ],
        libraries=template["sub_required_libs"],
        permitted=SUB_PERMITTED,
        batch=True,
    )
    assert variants is not None
    return variants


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
    links = (await prepare_location(template, inbound))["config_link"]
    karing = normalize_url(links["karing"])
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
    happ = normalize_url(links["default"])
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
    links = (await prepare_location(template, inbound))["config_link"]
    karing = normalize_url(links["karing"])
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
    happ = normalize_url(links["default"])
    uri = urlsplit(happ)
    assert uri.scheme == "trojan"
    assert uri.username == TEST_UUID
    assert parse_qs(uri.query)["path"] == ["/trojan-check"]


@pytest.mark.parametrize(
    ("title", "network", "address", "allowed_ips", "has_link"),
    [
        ("singbox-awg-ipv4", "10.0.0.0/24", "10.0.0.15/32", "0.0.0.0/0", True),
        ("amneziawg-awg-ipv6", "fd42::/64", "fd42::e/128", "::/0", False),
    ],
)
@pytest.mark.asyncio
async def test_awg_template_builds_native_profile(seed_templates, title, network, address, allowed_ips, has_link):
    template = seed_templates[title]
    awg = {"Jc": 4, "Jmin": 40, "Jmax": 700, "S1": 20, "S2": 21, "H1": 101, "H2": 102, "H3": 103, "H4": 104}
    node = {
        "Interface": {"ListenPort": 51820} | awg,
        "endpoints": [{"listen_port": 51820} | {key.lower(): value for key, value in awg.items()}],
    }
    public_key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAE="
    family = "ipv4" if has_link else "ipv6"
    [variants] = await execute(
        template["sub_prepare_script"],
        "prepare_sub",
        [
            [
                {
                    "user_obj": {
                        **template["constant_user_data_obj"],
                        "user_uuid": TEST_UUID,
                        "user_sub_id": 14,
                        "node_public_key": public_key,
                        f"node_{family}_subnet": network,
                    },
                    "config_link": render_config_link_for_test(template["url_tmp"], node),
                    "n_address": "2001:db8::1",
                    "n_title": "test",
                }
            ]
        ],
        libraries=template["sub_required_libs"],
        permitted=SUB_PERMITTED,
        batch=True,
    )
    assert variants is not None
    conf = ConfigParser(interpolation=None)
    conf.read_string(variants["conf"])
    assert conf["Interface"]["Address"] == address
    assert {key: conf["Interface"][key] for key in awg} == {key: str(value) for key, value in awg.items()}
    assert conf["Peer"]["PublicKey"] == public_key
    assert conf["Peer"]["Endpoint"] == "[2001:db8::1]:51820"
    assert conf["Peer"]["AllowedIPs"] == allowed_ips
    assert len(base64.b64decode(conf["Interface"]["PrivateKey"], validate=True)) == 32
    assert len(base64.b64decode(conf["Peer"]["PresharedKey"], validate=True)) == 32
    assert set(variants["config_link"]) == ({"hiddify"} if has_link else set())
    if has_link:
        uri = urlsplit(variants["config_link"]["hiddify"])
        assert uri.username is not None
        assert unquote(uri.username) == conf["Interface"]["PrivateKey"]
        assert parse_qs(uri.query)["preshared_key"] == [conf["Peer"]["PresharedKey"]]


@pytest.mark.parametrize("suffix", ["", "-warp", "-hopping", "-hopping-warp"])
@pytest.mark.asyncio
async def test_singbox_ipv6_wg_provides_native_profile(seed_templates, suffix):
    template = seed_templates[f"singbox-wg-ipv6{suffix}"]
    public_key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAE="
    [variants] = await execute(
        template["sub_prepare_script"],
        "prepare_sub",
        [
            [
                {
                    "user_obj": {
                        **template["constant_user_data_obj"],
                        "user_uuid": TEST_UUID,
                        "user_sub_id": 14,
                        "node_public_key": public_key,
                        "node_ipv6_subnet": "fd42::/64",
                        "node_hop_start": 20142,
                        "node_hop_end": 20142,
                    },
                    "config_link": render_config_link_for_test(
                        template["url_tmp"], {"endpoints": [{"listen_port": 51820}]}
                    ),
                    "n_address": "2001:db8::1",
                    "n_title": "test",
                }
            ]
        ],
        libraries=template["sub_required_libs"],
        permitted=SUB_PERMITTED,
        batch=True,
    )
    assert variants is not None
    assert "conf" in variants
    assert not variants.get("config_link")
    conf = ConfigParser(interpolation=None)
    conf.read_string(variants["conf"])
    endpoint = "[2001:db8::1]:20142" if "hopping" in suffix else "[2001:db8::1]:51820"
    assert dict(conf["Interface"]) == {
        "privatekey": "zugjB+atVNkO70NcrQgcz1kPXMOiK7XvOUEJHXgfzRQ=",
        "address": "fd42::e/128",
        "dns": "2606:4700:4700::1111",
    }
    assert dict(conf["Peer"]) == {
        "publickey": public_key,
        "presharedkey": {
            "": "LazP2QEDajVRJEvdivJ0G9UMnrKM+jrESF1FBDpi/IA=",
            "-warp": "SDjIAhbcmlUQRKNYMXzWqb31uYZmI5fOyPs0/Puk6Qs=",
            "-hopping": "3p95GBvQ5DqMhAufOoQqQAFvoy/ed6CAQABzxeqvm4Q=",
            "-hopping-warp": "Fqsn3rec03n1HrPxvjZ2iTorriXaKBUTStenwwvp3bw=",
        }[suffix],
        "endpoint": endpoint,
        "allowedips": "::/0",
        "persistentkeepalive": "25",
    }
