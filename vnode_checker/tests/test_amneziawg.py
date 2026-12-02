from types import SimpleNamespace
from unittest.mock import Mock

from vnode_checker.amneziawg import profile_checks
from vnode_checker.isolation import unit_name
from vnode_checker.node_config import NodeConfig
from vnode_checker.osutil import Listener
from vnode_checker.stage_s1 import check_ports
from vnode_checker.stage_s15 import run_s15


def test_awg_unit_name_is_tied_to_config_interface():
    node = {"id": 12, "service_name": "awg-quick@awg3.service", "config_path": "/etc/amnezia/amneziawg/awg3.conf"}
    assert unit_name(node) == "awg-quick@awg3.service"


def test_awg_port_can_belong_to_kernel():
    os = Mock()
    os.run.return_value.stdout = "51820\n"
    os.listeners.return_value = [Listener("0.0.0.0", 51820, set(), "udp UNCONN")]
    node = {"config_path": "/etc/amnezia/amneziawg/awg3.conf", "proto_port": 51820, "metrics_port": 4}
    assert check_ports(SimpleNamespace(os=os), node, "awg-quick@awg3.service")[0]
    os.run.assert_called_once_with("awg", "show", "awg3", "listen-port")


def test_awg_peer_is_found_by_tunnel_address(tmp_path):
    path = tmp_path / "awg3.conf"
    path.write_text('{"Peers": [{"PublicKey": "key", "AllowedIPs": "172.31.0.15/32"}]}')
    node = {
        "service_name": "awg-quick@awg3.service",
        "config_path": str(path),
        "constant_node_data_obj": {"node_ipv4_subnet": "172.31.0.1/16"},
    }
    config = NodeConfig(node, {"config2json_script": None})
    assert config.wait_user({"id": 14, "uuid": "test-user"}, True, 0)[0] is not None
    assert config.wait_user({"id": 13, "uuid": "other-user"}, False, 0)[0] is not None


def test_s15_waits_for_awg_reload_after_config_write(tmp_path, monkeypatch):
    path = tmp_path / "awg3.conf"
    path.write_text('{"Peers": [{"PublicKey": "key", "AllowedIPs": "172.31.0.15/32"}]}')
    node = {
        "id": 12,
        "service_name": "awg-quick@awg3.service",
        "config_path": str(path),
        "constant_node_data_obj": {"node_ipv4_subnet": "172.31.0.1/16"},
    }
    monkeypatch.setattr("vnode_checker.stage_s15.unit_name", lambda _: node["service_name"])
    monkeypatch.setattr("time.sleep", lambda _: None)
    stand = SimpleNamespace(
        cfg=SimpleNamespace(test_sub_plan_id=2, timeouts=SimpleNamespace(bind_wait_s=30)),
        os=Mock(),
        panel=Mock(),
        db=Mock(),
    )
    stand.os.run.side_effect = [SimpleNamespace(stdout=""), SimpleNamespace(stdout="key\t172.31.0.15/32\n")]
    link = "awg://private@host:51820?public_key=public#test"
    stand.db.vnode.return_value = node | {"title": "test", "config_link": link, "proto_port": 51820}
    service = Mock()
    service.links.return_value = [link]
    key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    profile = f"""\
[Interface]
PrivateKey = {key}
Address = 172.31.0.15/32
Jc = 4
Jmin = 40
Jmax = 700
S1 = 20
S2 = 21
H1 = 101
H2 = 102
H3 = 103
H4 = 104

[Peer]
PublicKey = {key}
PresharedKey = {key}
Endpoint = host:51820
AllowedIPs = 0.0.0.0/0
"""
    service.profiles.return_value = [{"sub_node_id": 25, "title": "test", "config": profile}]

    result = run_s15(
        stand,
        service,
        node,
        {"title": "amneziawg-awg-ipv4", "config2json_script": None, "url_tmp": link},
        {"id": 14, "uuid": "test-user", "b64_id": "test-subscription"},
    )

    assert result["status"] == "ok"
    assert result["conf"] == profile
    service.links.assert_called_once_with("test-subscription", "hiddify")
    service.profiles.assert_called_once_with("test-subscription")
    assert stand.os.run.call_count == 2


def test_native_profile_validates_ipv6_endpoint_and_hopping_port():
    key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    profile = f"""\
[Interface]
PrivateKey = {key}
Address = fd42::2/128
DNS = 2606:4700:4700::1111
Jc = 4
Jmin = 40
Jmax = 700
S1 = 20
S2 = 21
H1 = 101
H2 = 102
H3 = 103
H4 = 104

[Peer]
PublicKey = {key}
PresharedKey = {key}
Endpoint = [2001:db8::1]:20142
AllowedIPs = ::/0
PersistentKeepalive = 25
"""
    assert all(item["status"] == "pass" for item in profile_checks(profile, 51820, (20100, 20199)))
    checks = {item["name"]: item["status"] for item in profile_checks(profile, 51820, (20200, 20299))}
    assert checks["conf_endpoint"] == "fail"

    wg_profile = "\n".join(line for line in profile.splitlines() if not line.startswith(("J", "S", "H")))
    assert all(
        item["status"] == "pass"
        for item in profile_checks(wg_profile, 51820, (20100, 20199), require_awg_options=False)
    )
