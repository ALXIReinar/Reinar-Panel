from types import SimpleNamespace
from unittest.mock import Mock

from vnode_checker.isolation import Stand


def test_cleanup_waits_for_removal_write_before_stopping_unit(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"clients": []}')
    stand = Stand(
        SimpleNamespace(test_sub_plan_id=2, node_client_unit="reinar-node", timeouts=SimpleNamespace(unbind_wait_s=30)),
        Mock(),
        Mock(),
        Mock(),
    )
    stand.db.attached_plans.side_effect = [[2], []]
    stand.db.user_actions_pending.return_value = False
    stand.os.show.return_value = {"ActiveState": "active", "MainPID": "11"}
    events = []
    stand.panel.remove_vnode.side_effect = lambda *_: events.append("отвязка")
    stand.os.systemctl.side_effect = lambda action, _unit: events.append(action)
    sub = {"id": 14, "uuid": "550e8400-e29b-41d4-a716-446655440000"}
    initial = (
        f"Пользователь удалён из буфера | node_proto_id: 101 | uuid: {sub['uuid']}\n"
        "Успешная запись | node_proto_id: 101\n"
    )
    completed = initial + "Запись на диск | node_proto_id: 101 | users: 0\nУспешная запись | node_proto_id: 101\n"
    journal = iter([initial, completed])

    def read_journal(*_args):
        events.append("журнал")
        return SimpleNamespace(stdout=next(journal))

    stand.os.run.side_effect = read_journal
    monkeypatch.setattr("vnode_checker.isolation.time.sleep", lambda _: None)
    stand.os.show.side_effect = [
        {"ActiveState": "active", "MainPID": "11"},
        {"ActiveState": "active", "MainPID": "11"},
        {"ActiveState": "inactive", "MainPID": "0", "UnitFileState": "disabled"},
    ]
    stand.cleanup(
        {"id": 101, "service_name": "reinar-vmess-101", "user_visible": True, "config_path": str(path)},
        {"config2json_script": None},
        sub,
    )

    assert events == ["отвязка", "журнал", "журнал", "stop", "disable"]
