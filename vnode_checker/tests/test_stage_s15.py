import base64
import json
from types import SimpleNamespace
from unittest.mock import Mock

from vnode_checker.stage_s15 import link_title, run_s15, structural_checks


def test_vmess_title_and_optional_tcp_fields():
    payload = {
        "ps": "Узел%20TCP",
        "add": "example.org",
        "port": "443",
        "id": "test",
        "net": "tcp",
        "tls": "tls",
        "host": "",
        "path": "",
    }
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    link = f"vmess://{encoded}"
    assert link_title(link) == "Узел TCP"
    assert all(item["status"] == "pass" for item in structural_checks(link, 443))


def test_hopping_link_matches_registered_range():
    link = "hysteria2://user@example.org:20000-20099?sni=example.org#test"
    assert all(item["status"] == "pass" for item in structural_checks(link, 8443, (20000, 20099)))
    assert structural_checks(link, 8443, (20001, 20100))[-1]["status"] == "fail"


def test_s15_checks_hysteria_userpass_tls_and_salamander(tmp_path):
    path = tmp_path / "config.json"
    config = {
        "auth": {"type": "userpass", "users": [{"username": "14", "password": "test-user"}]},
        "obfs": {"type": "salamander", "salamander": {"password": "a+b"}},
    }
    path.write_text(json.dumps(config))
    subscription = {"id": 14, "uuid": "test-user", "b64_id": "test-subscription"}
    link = "hysteria2://14:test-user@example.org:20000-20099?sni=example.org&obfs=salamander&obfs-password=a%2Bb#test"
    node = {
        "id": 12,
        "service_name": "reinar-hy2-12",
        "config_path": str(path),
        "config_link": link,
        "title": "test",
        "proto_port": 8443,
        "constant_node_data_obj": {"node_hop_start": 20000, "node_hop_end": 20099, "node_sni": "example.org"},
    }
    stand = SimpleNamespace(
        cfg=SimpleNamespace(test_sub_plan_id=2, timeouts=SimpleNamespace(bind_wait_s=30)),
        os=Mock(),
        panel=Mock(),
        db=Mock(),
    )
    stand.db.vnode.return_value = node
    service = Mock()
    template = {"title": "hysteria-hy2-tls-salamander-hopping", "config2json_script": None, "url_tmp": link}
    service.links.return_value = [link]
    assert run_s15(stand, service, node, template, subscription)["status"] == "ok"
    for invalid, failed_check in (
        (link.replace("14:", ""), "hysteria_auth"),
        (link.replace("sni=example.org", "sni=wrong.org"), "hysteria_tls"),
        (link.replace("#test", "&insecure=1#test"), "hysteria_tls"),
        (link.replace("a%2Bb", "wrong"), "hysteria_obfs"),
    ):
        service.links.return_value = [invalid]
        result = run_s15(stand, service, node, template, subscription)
        assert [item["name"] for item in result["checks"] if item["status"] == "fail"] == [failed_check]


def test_wireguard_hopping_uses_port_from_registered_range():
    for scheme in ("wireguard", "awg"):
        link = f"{scheme}://key@example.org:20050?public_key=server#test"
        assert structural_checks(link, 51820, (20000, 20099))[-1]["status"] == "pass"
        assert structural_checks(link, 51820, (20100, 20199))[-1]["status"] == "fail"
        assert structural_checks(link, 51820)[-1]["status"] == "fail"


def test_percent_encoded_placeholder_is_invalid():
    link = "ss://%7Bmethod%7D:example@example.org:8388#test"
    assert structural_checks(link, 8388)[0]["status"] == "fail"
