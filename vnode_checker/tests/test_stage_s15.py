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
        cfg=SimpleNamespace(test_sub_plan_id=2, timeouts=SimpleNamespace(bind_wait_s=30, stability_window_s=(1, 1))),
        os=Mock(),
        panel=Mock(),
        db=Mock(),
    )
    stand.os.stable.return_value = (True, {"after": {"MainPID": "13", "ActiveState": "active"}})
    stand.db.vnode.return_value = node
    service = Mock()
    template = {
        "title": "hysteria-hy2-tls-salamander-hopping",
        "config2json_script": None,
        "url_tmp": link,
        "user_cursors": ["auth___users"],
    }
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


def test_s15_fails_when_core_exits_after_writing_peer(tmp_path):
    path = tmp_path / "wg.json"
    path.write_text('{"endpoints": [{"peers": [{"name": "1"}]}]}')
    link = "wireguard://private@host:51820?public_key=public#test"
    node = {
        "id": 408,
        "service_name": "reinar-wg-408",
        "config_path": str(path),
        "title": "test",
        "proto_port": 51820,
        "config_link": link,
        "constant_node_data_obj": {},
    }
    template = {
        "title": "singbox-wg-ipv4",
        "config2json_script": None,
        "user_cursors": ["endpoints___0___peers"],
        "url_tmp": link,
    }
    stand = SimpleNamespace(
        cfg=SimpleNamespace(test_sub_plan_id=1, timeouts=SimpleNamespace(bind_wait_s=30, stability_window_s=(1, 1))),
        os=Mock(),
        panel=Mock(),
        db=Mock(),
    )
    stand.os.show.side_effect = [{"MainPID": "123"}, {"MainPID": "456"}]
    stand.os.stable.return_value = (False, {"after": {"MainPID": "0", "ActiveState": "failed"}})
    stand.db.vnode.return_value = node
    service = Mock()
    service.links.return_value = [link]

    result = run_s15(stand, service, node, template, {"id": 1, "uuid": "test-user", "b64_id": "test-subscription"})

    assert result["status"] == "failed"
    assert [item["name"] for item in result["checks"] if item["status"] == "fail"] == ["core_after_bind"]


def test_percent_encoded_placeholder_is_invalid():
    link = "ss://%7Bmethod%7D:example@example.org:8388#test"
    assert structural_checks(link, 8388)[0]["status"] == "fail"


def test_s15_waits_for_core_restart_before_stability_window(tmp_path):
    """Окно стабильности начинается только после завершения штатного рестарта ядра."""
    path = tmp_path / "hy2.json"
    state_path = tmp_path / "hy2.json.state.json"
    config = {"auth": {"type": "userpass", "users": [{"username": "14", "password": "test-user"}]}}
    path.write_text(json.dumps(config))
    state_path.write_text(json.dumps({"pending": True, "revisions": {"14": 1}, "users": [{"user_uuid": "test-user"}]}))
    subscription = {"id": 14, "uuid": "test-user", "b64_id": "test-subscription"}
    link = "hysteria2://14:test-user@example.org:8443?sni=example.org#test"
    node = {
        "id": 12,
        "service_name": "reinar-hy2-12",
        "reload_core_command": "systemctl restart reinar-hy2-12",
        "config_path": str(path),
        "config_link": link,
        "title": "test",
        "proto_port": 8443,
        "constant_node_data_obj": {"node_sni": "example.org"},
    }
    template = {
        "title": "hysteria-hy2-tls",
        "config2json_script": None,
        "url_tmp": link,
        "user_cursors": ["auth___users"],
    }
    events: list[str] = []
    poll_count = 0

    def fake_show(unit, *props):
        nonlocal poll_count
        if props == ("MainPID",):
            return {"MainPID": "100"}
        poll_count += 1
        if poll_count == 1:
            events.append("restarting")
            # Симулируем завершение systemctl restart и снятие pending к следующему опросу.
            state_path.write_text(
                json.dumps({"pending": False, "revisions": {"14": 1}, "users": [{"user_uuid": "test-user"}]})
            )
            return {"ActiveState": "activating", "MainPID": "100"}
        events.append("restarted")
        return {"ActiveState": "active", "MainPID": "200"}

    def fake_stable(unit, window):
        events.append("stable")
        return True, {"after": {"MainPID": "200", "ActiveState": "active"}}

    stand = SimpleNamespace(
        cfg=SimpleNamespace(test_sub_plan_id=2, timeouts=SimpleNamespace(bind_wait_s=5, stability_window_s=(1, 1))),
        os=Mock(show=Mock(side_effect=fake_show), stable=Mock(side_effect=fake_stable)),
        panel=Mock(),
        db=Mock(),
    )
    stand.db.vnode.return_value = node
    service = Mock()
    service.links.return_value = [link]

    result = run_s15(stand, service, node, template, subscription)

    assert result["status"] == "ok"
    assert events == ["restarting", "restarted", "stable"]
    assert result["main_pid_after"] == "200"


def test_s15_fails_when_config_apply_times_out_with_pending_state(tmp_path):
    """Если sidecar остаётся в pending=true до истечения bind_wait_s, S1.5 обязан вернуть failed."""
    path = tmp_path / "hy2.json"
    state_path = tmp_path / "hy2.json.state.json"
    config = {"auth": {"type": "userpass", "users": [{"username": "14", "password": "test-user"}]}}
    path.write_text(json.dumps(config))
    state_path.write_text(json.dumps({"pending": True, "revisions": {"14": 1}, "users": [{"user_uuid": "test-user"}]}))
    subscription = {"id": 14, "uuid": "test-user", "b64_id": "test-subscription"}
    link = "hysteria2://14:test-user@example.org:8443?sni=example.org#test"
    node = {
        "id": 12,
        "service_name": "reinar-hy2-12",
        "reload_core_command": "systemctl restart reinar-hy2-12",
        "config_path": str(path),
        "config_link": link,
        "title": "test",
        "proto_port": 8443,
        "constant_node_data_obj": {"node_sni": "example.org"},
    }
    template = {
        "title": "hysteria-hy2-tls",
        "config2json_script": None,
        "url_tmp": link,
        "user_cursors": ["auth___users"],
    }
    stand = SimpleNamespace(
        cfg=SimpleNamespace(test_sub_plan_id=2, timeouts=SimpleNamespace(bind_wait_s=0, stability_window_s=(1, 1))),
        os=Mock(
            show=Mock(return_value={"ActiveState": "active", "MainPID": "100"}),
            stable=Mock(return_value=(True, {"after": {"MainPID": "100", "ActiveState": "active"}})),
        ),
        panel=Mock(),
        db=Mock(),
    )
    stand.db.vnode.return_value = node
    service = Mock()
    service.links.return_value = [link]

    result = run_s15(stand, service, node, template, subscription)

    assert result["status"] == "failed"
    assert [item["name"] for item in result["checks"] if item["status"] == "fail"] == ["core_after_bind"]
    stand.os.stable.assert_not_called()


def test_s15_handles_legacy_state_sidecar_without_subscription_revision(tmp_path):
    """При verify уже привязанной ноды со старым .state.json (без ревизии подписки) S1.5 не ждёт versioned_addition_applied."""
    path = tmp_path / "hy2.json"
    state_path = tmp_path / "hy2.json.state.json"
    config = {"auth": {"type": "userpass", "users": [{"username": "14", "password": "test-user"}]}}
    path.write_text(json.dumps(config))
    # Старый формат sidecar: есть только users, без revisions и pending.
    state_path.write_text(json.dumps({"users": [{"user_uuid": "test-user"}]}))
    subscription = {"id": 14, "uuid": "test-user", "b64_id": "test-subscription"}
    link = "hysteria2://14:test-user@example.org:8443?sni=example.org#test"
    node = {
        "id": 12,
        "service_name": "reinar-hy2-12",
        "reload_core_command": "systemctl restart reinar-hy2-12",
        "config_path": str(path),
        "config_link": link,
        "title": "test",
        "proto_port": 8443,
        "constant_node_data_obj": {"node_sni": "example.org"},
    }
    template = {
        "title": "hysteria-hy2-tls",
        "config2json_script": None,
        "url_tmp": link,
        "user_cursors": ["auth___users"],
    }
    stand = SimpleNamespace(
        cfg=SimpleNamespace(test_sub_plan_id=2, timeouts=SimpleNamespace(bind_wait_s=0, stability_window_s=(1, 1))),
        os=Mock(
            show=Mock(return_value={"ActiveState": "active", "MainPID": "100"}),
            stable=Mock(return_value=(True, {"after": {"MainPID": "100", "ActiveState": "active"}})),
        ),
        panel=Mock(),
        db=Mock(),
    )
    stand.db.vnode.return_value = node
    service = Mock()
    service.links.return_value = [link]

    result = run_s15(stand, service, node, template, subscription)

    assert result["status"] == "ok"
    stand.os.stable.assert_called_once()


def test_s15_waits_for_pid_change_with_legacy_state_sidecar_on_fresh_bind(tmp_path):
    """При свежей привязке со старым .state.json (без ревизии) и reload_core_command с restart S1.5 ждёт смены MainPID."""
    path = tmp_path / "hy2.json"
    state_path = tmp_path / "hy2.json.state.json"
    path.write_text(json.dumps({"auth": {"type": "userpass", "users": []}}))
    state_path.write_text(json.dumps({"users": []}))
    subscription = {"id": 14, "uuid": "test-user", "b64_id": "test-subscription"}
    link = "hysteria2://14:test-user@example.org:8443?sni=example.org#test"
    node = {
        "id": 12,
        "service_name": "reinar-hy2-12",
        "reload_core_command": "systemctl restart reinar-hy2-12",
        "config_path": str(path),
        "config_link": link,
        "title": "test",
        "proto_port": 8443,
        "constant_node_data_obj": {"node_sni": "example.org"},
    }
    template = {
        "title": "hysteria-hy2-tls",
        "config2json_script": None,
        "url_tmp": link,
        "user_cursors": ["auth___users"],
    }
    events: list[str] = []
    poll_count = 0

    def fake_add_vnode(_plan_id, _node_id):
        path.write_text(
            json.dumps({"auth": {"type": "userpass", "users": [{"username": "14", "password": "test-user"}]}})
        )
        state_path.write_text(json.dumps({"users": [{"user_uuid": "test-user"}]}))

    def fake_show(_unit, *props):
        nonlocal poll_count
        if props == ("MainPID",):
            return {"MainPID": "100"}
        poll_count += 1
        if poll_count == 1:
            events.append("before_restart")
            return {"ActiveState": "active", "MainPID": "100"}
        events.append("after_restart")
        return {"ActiveState": "active", "MainPID": "200"}

    stand = SimpleNamespace(
        cfg=SimpleNamespace(test_sub_plan_id=2, timeouts=SimpleNamespace(bind_wait_s=5, stability_window_s=(1, 1))),
        os=Mock(
            show=Mock(side_effect=fake_show),
            stable=Mock(return_value=(True, {"after": {"MainPID": "200", "ActiveState": "active"}})),
        ),
        panel=Mock(add_vnode=Mock(side_effect=fake_add_vnode)),
        db=Mock(),
    )
    stand.db.vnode.return_value = node
    service = Mock()
    service.links.return_value = [link]

    result = run_s15(stand, service, node, template, subscription)

    assert result["status"] == "ok"
    assert events == ["before_restart", "after_restart"]
    assert result["main_pid_after"] == "200"
