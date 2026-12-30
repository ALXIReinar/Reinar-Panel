"""Полная IPC-проверка всех 63 шаблонов из web/db/seed_data.json без БД."""

import base64
import json
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path
from uuid import UUID

import pytest
from flatten_json import flatten
from jinja2 import Template

from template_runner import create_vpn_like_user
from template_runner.client import TemplateClient
from template_runner.server import TemplateServer
from web.sub.tests.utils.prepare_sub_helpers import extract_jinja_placeholders, generate_mock_node_config

SEED_PATH = Path(__file__).resolve().parents[2] / "web" / "db" / "seed_data.json"
ALL_PERMITTED = frozenset(
    {
        "yaml",
        "secrets",
        "base64",
        "urllib",
        "cryptography",
        "hashlib",
        "uuid",
        "ipaddress",
        "ast",
        "random",
        "grpc",
        "xtlsapi",
        "google",
        "time",
    }
)
USERS = [(str(UUID(int=1)), 41), (str(UUID(int=2)), 42)]


@asynccontextmanager
async def _runner(path: Path):
    server = TemplateServer(workers=2, queue_limit=8, permitted=ALL_PERMITTED, max_deadline=10)
    client = TemplateClient(path)
    listener = None
    try:
        listener = await server.start(path)
        yield client
    finally:
        if listener is not None:
            listener.close()
        await client.aclose()
        await server.aclose()
        if listener is not None:
            await listener.wait_closed()


def _cursor_set(config: dict, cursor: str, value) -> None:
    keys = cursor.split("___")
    current = config
    for key, successor in zip(keys, keys[1:], strict=False):
        empty = [] if successor.isdecimal() else {}
        if isinstance(current, list):
            index = int(key)
            while len(current) <= index:
                current.append(deepcopy(empty))
            current = current[index]
        else:
            current = current.setdefault(key, empty)
    current[keys[-1]] = value


def _build_fixture_config(template: dict) -> dict:
    title = template["title"]
    placeholders = extract_jinja_placeholders(template["url_tmp"])
    config = generate_mock_node_config(placeholders)
    transport = title.rsplit("-", 1)[-1]
    awg_options = {
        "jc": 4,
        "jmin": 40,
        "jmax": 90,
        "s1": 25,
        "s2": 55,
        "h1": "101",
        "h2": "202",
        "h3": "303",
        "h4": "404",
    }
    for cursor in placeholders:
        field = cursor.split("___")[-1]
        if field.lower() in awg_options:
            value = awg_options[field.lower()]
            _cursor_set(config, cursor, str(value) if cursor.startswith("Interface___") else value)
        elif field == "network" or cursor.endswith("transport___type"):
            _cursor_set(config, cursor, transport)
        elif field == "security":
            _cursor_set(config, cursor, "reality" if "reality" in title else "tls")
        elif field in {"service_name", "serviceName"}:
            _cursor_set(config, cursor, "fixture-grpc")
        elif field == "congestion_control":
            _cursor_set(config, cursor, "bbr")
        elif cursor.endswith(("settings___password", "0___password")) and "shadowsocks" in title:
            _cursor_set(config, cursor, base64.b64encode(bytes(range(32))).decode())
    for injector in template["templates_users_extractors"]:
        _cursor_set(config, injector["flatten_array_cursor"], [])
    if title.startswith("hysteria-"):
        config.update(listen=":443", tls={"cert": "/fixture/tls.crt", "key": "/fixture/tls.key"})
        config["auth"]["type"] = "userpass"
        if "salamander" in title:
            config["obfs"]["type"] = "salamander"
    if title.startswith("amneziawg-"):
        config.setdefault("Interface", {}).update(Address="172.31.0.1/16", ListenPort="443")
    return config


def _sample_users(template: dict) -> list[dict]:
    title = template["title"]
    constants = {
        "node_public_key": base64.b64encode(bytes(range(32))).decode(),
        "node_hash_salt": "seed-ipc-fixture",
        "node_ipv4_subnet" if "ipv6" not in title else "node_ipv6_subnet": (
            "172.31.0.0/16" if "ipv6" not in title else "fd42:7265:696e::/64"
        ),
        "node_hop_start": 10000,
        "node_hop_end": 10002,
        "node_proto_port": 443,
        "node_sni": "example.com",
        "node_method": "2022-blake3-aes-256-gcm",
        "node_ss_method": "2022-blake3-aes-256-gcm",
        "sub_link_fp": "chrome",
        "sub_link_grpc_mode": "multi",
    }
    users = []
    for user_uuid, sub_id in USERS:
        ok, user = create_vpn_like_user(
            user_uuid, sub_id, template["required_user_data_obj"], template["constant_user_data_obj"], constants
        )
        assert ok, user
        users.append(user)
    return users


@pytest.mark.asyncio
async def test_all_63_seed_templates_work_end_to_end_over_ipc(tmp_path):
    """Все 63 шаблона из seed_data.json проходят convert + transform + prepare_sub + parse_metrics через UDS."""
    templates = json.loads(SEED_PATH.read_text(encoding="utf-8"))["proto_templates"]
    assert len(templates) == 63

    mib = 1024 * 1024
    async with _runner(tmp_path / "seed.sock") as client:
        for template in templates:
            title = template["title"]
            users = _sample_users(template)
            config = _build_fixture_config(template)

            # 1. Конвертеры json2config / config2json (12 шаблонов: AWG + Hysteria)
            if template["json2config_script"] is not None:
                raw_cfg = await client.run(
                    template["json2config_script"],
                    "json2config",
                    [config],
                    libraries=template["conf_converter_libs"],
                    deadline_seconds=3,
                )
                raw_text = raw_cfg.decode() if isinstance(raw_cfg, bytes) else raw_cfg
                parsed_cfg = await client.run(
                    template["config2json_script"],
                    "config2json",
                    [raw_text],
                    libraries=template["conf_converter_libs"],
                    deadline_seconds=3,
                )
                assert isinstance(parsed_cfg, dict), title
                config = parsed_cfg

            # 2. Все 97 экстракторов в пакетном режиме transform(users)
            for ext in template["templates_users_extractors"]:
                transformed = await client.run(
                    ext["extractor_script"],
                    "transform",
                    [users],
                    libraries=ext.get("libs"),
                    batch=True,
                    deadline_seconds=3,
                )
                assert isinstance(transformed, list) and len(transformed) == len(users), title

            # 3. Все 63 prepare_sub(rows) в пакетном режиме (2 пользователя за 1 вызов)
            config_link = Template(template["url_tmp"]).render(flatten(config, separator="___"))
            rows = [
                {
                    "user_obj": user,
                    "config_link": config_link,
                    "n_address": "vpn.example.test",
                    "n_title": "IPC%20Test",
                }
                for user in users
            ]
            prepared = await client.run(
                template["sub_prepare_script"],
                "prepare_sub",
                [rows],
                libraries=template["sub_required_libs"],
                batch=True,
                deadline_seconds=3,
            )
            assert isinstance(prepared, list) and len(prepared) == len(users), title
            assert all(item is not None for item in prepared), title

            # 4. Все 63 parse_metrics с round-trip состояния и дробным остатком
            user_map = {user["user_uuid"]: user for user in users}
            state: dict = {}
            if title.startswith("amneziawg-"):
                iface = "priv\tpub\t443\toff\n"
                ip_addr = "fd42:7265:696e::29/128" if "ipv6" in title else "172.31.0.42/32"
                sample_0 = iface
                sample_1 = f"{iface}peerKey==\tpsk\t1.2.3.4:1\t{ip_addr}\t0\t{mib + 1}\t0\t25\n"
            elif title.startswith("hysteria-"):
                sample_0 = "{}"
                sample_1 = json.dumps({"41": {"tx": mib + 1, "rx": 0}})
            else:
                sample_0 = []
                sample_1 = [{"name": "user>>>41>>>traffic>>>uplink", "value": mib + 1}]

            for step, sample, expected in [
                ("empty", sample_0, []),
                ("delta_1mb", sample_1, [{"user_sub_id": 41, "total_mb_used": 1}]),
                ("repeat", sample_1, []),
            ]:
                outcome = await client.run(
                    template["metrics_parser_code"],
                    "parse_metrics",
                    [sample, user_map, state],
                    libraries=template["proto_python_lib"],
                    return_state=True,
                    deadline_seconds=3,
                )
                state = outcome["state"]
                traffic = outcome["value"][0] if outcome["tuple"] else outcome["value"]
                assert traffic == expected, f"{title} ({step}): {traffic}"


@pytest.mark.asyncio
async def test_all_63_seed_templates_handle_ipv6_ipv4_and_domain_addresses(tmp_path):
    """Все 63 шаблона из seed_data.json корректно подставляют IPv6 (без [[...]]), IPv4 и домен."""
    from urllib.parse import urlsplit

    from web.sub.api.handlers.prepare_func import normalize_url

    templates = json.loads(SEED_PATH.read_text(encoding="utf-8"))["proto_templates"]
    assert len(templates) == 63

    async with _runner(tmp_path / "seed_ipv6.sock") as client:
        for template in templates:
            title = template["title"]
            user = _sample_users(template)[0]
            config = _build_fixture_config(template)
            config_link = Template(template["url_tmp"]).render(flatten(config, separator="___"))
            addresses = ["2001:db8::1", "[2001:db8::1]", "192.0.2.1", "vpn.example.test"]
            rows = [
                {
                    "user_obj": user,
                    "config_link": config_link,
                    "n_address": addr,
                    "n_title": "IPC%20Test",
                }
                for addr in addresses
            ]
            prepared = await client.run(
                template["sub_prepare_script"],
                "prepare_sub",
                [rows],
                libraries=template["sub_required_libs"],
                batch=True,
                deadline_seconds=3,
            )
            assert isinstance(prepared, list) and len(prepared) == len(addresses), title
            assert all(isinstance(item, dict) for item in prepared), title

            for addr, item in zip(addresses, prepared, strict=True):
                expected_host = addr.removeprefix("[").removesuffix("]")
                is_ipv6 = ":" in expected_host
                links_map = item.get("config_link") or {}
                for client_name, uri in links_map.items():
                    if uri is None:
                        continue
                    assert "[[" not in uri and "]]" not in uri, f"{title} ({client_name}, {addr}): {uri}"
                    normalized = normalize_url(uri)
                    parsed = urlsplit(normalized)
                    if parsed.scheme == "vmess":
                        payload = json.loads(base64.b64decode(parsed.netloc + "===").decode("utf-8"))
                        assert payload["add"].removeprefix("[").removesuffix("]") == expected_host, (
                            f"{title}: {payload}"
                        )
                    elif parsed.scheme == "ulink":
                        assert "content=" in parsed.query, f"{title}: {uri}"
                    else:
                        assert parsed.hostname == expected_host, f"{title} ({client_name}, {addr}): {uri}"
                        assert parsed.netloc.count("[") == parsed.netloc.count("]") == int(is_ipv6), (
                            f"{title} ({client_name}, {addr}): {uri}"
                        )

                conf_text = item.get("conf")
                if conf_text is not None:
                    assert "[[" not in conf_text and "]]" not in conf_text, f"{title} ({addr}): {conf_text}"
                    expected_endpoint = f"Endpoint = [{expected_host}]:" if is_ipv6 else f"Endpoint = {expected_host}:"
                    assert expected_endpoint in conf_text, f"{title} ({addr}): {conf_text}"
