import base64
import json

from vnode_checker.stage_s15 import link_title, structural_checks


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


def test_wireguard_hopping_uses_port_from_registered_range():
    for scheme in ("wireguard", "awg"):
        link = f"{scheme}://key@example.org:20050?public_key=server#test"
        assert structural_checks(link, 51820, (20000, 20099))[-1]["status"] == "pass"
        assert structural_checks(link, 51820, (20100, 20199))[-1]["status"] == "fail"
        assert structural_checks(link, 51820)[-1]["status"] == "fail"


def test_percent_encoded_placeholder_is_invalid():
    link = "ss://%7Bmethod%7D:example@example.org:8388#test"
    assert structural_checks(link, 8388)[0]["status"] == "fail"
