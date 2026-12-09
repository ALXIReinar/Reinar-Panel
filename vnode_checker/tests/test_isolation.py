import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

from vnode_checker.isolation import JOURNAL_CLOCK_SKEW_MARGIN, Stand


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
        {"config2json_script": None, "user_cursors": ["clients"]},
        sub,
    )

    assert events == ["отвязка", "журнал", "журнал", "stop", "disable"]


def test_cleanup_waits_for_versioned_removal_to_be_applied(tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    config.write_text('{"clients": []}')
    state = tmp_path / "config.json.state.json"
    state.write_text(json.dumps({"users": [], "revisions": {"14": 2}, "pending": True}))
    stand = Stand(
        SimpleNamespace(node_client_unit="reinar-node", timeouts=SimpleNamespace(unbind_wait_s=30)),
        Mock(),
        Mock(),
        Mock(),
    )
    stand.db.user_actions_pending.return_value = False
    stand.os.show.return_value = {"ActiveState": "active"}
    stand.os.run.return_value = SimpleNamespace(
        stdout=(
            "Операция над пользователями | action: delete; node_proto_id: 101; users_len: 2\n"
            "Запись на диск | node_proto_id: 101 | users: 0\n"
            "Успешная запись | node_proto_id: 101\n"
        ),
    )
    clock = iter([0, 1, 31])
    monkeypatch.setattr("vnode_checker.isolation.time.monotonic", lambda: next(clock, 31))
    apply = Mock(
        side_effect=lambda _: state.write_text(json.dumps({"users": [], "revisions": {"14": 2}, "pending": False}))
    )
    monkeypatch.setattr("vnode_checker.isolation.time.sleep", apply)

    failure = None
    try:
        stand._wait_unbound(
            {"id": 101, "service_name": "reinar-vmess-101", "config_path": str(config)},
            {"config2json_script": None, "user_cursors": ["clients"]},
            {"id": 14, "uuid": "550e8400-e29b-41d4-a716-446655440000"},
            datetime.now(UTC),
        )
    except RuntimeError as exc:
        failure = str(exc)

    assert failure is None
    apply.assert_called_once_with(1)


def test_wait_unbound_shifts_journal_since_for_clock_skew(tmp_path):
    config = tmp_path / "config.json"
    config.write_text('{"clients": []}')
    state = tmp_path / "config.json.state.json"
    state.write_text(json.dumps({"users": [], "revisions": {"14": 2}, "pending": False}))
    stand = Stand(
        SimpleNamespace(node_client_unit="reinar-node", timeouts=SimpleNamespace(unbind_wait_s=30)),
        Mock(),
        Mock(),
        Mock(),
    )
    stand.db.user_actions_pending.return_value = False
    stand.os.show.return_value = {"ActiveState": "active"}
    stand.os.run.return_value = SimpleNamespace(
        stdout=(
            "Операция над пользователями | action: delete; node_proto_id: 23; users_len: 1\n"
            "Запись на диск | node_proto_id: 23 | users: 0\n"
            "Успешная запись | node_proto_id: 23\n"
        ),
    )
    started = datetime(2026, 12, 9, 18, 56, 42, tzinfo=UTC)

    stand._wait_unbound(
        {"id": 23, "service_name": "reinar-vmess-23", "config_path": str(config)},
        {"config2json_script": None, "user_cursors": ["clients"]},
        {"id": 14, "uuid": "550e8400-e29b-41d4-a716-446655440000"},
        started,
    )

    expected_since = f"@{(started - JOURNAL_CLOCK_SKEW_MARGIN).timestamp():.6f}"
    args = stand.os.run.call_args.args
    assert "--since" in args
    assert args[args.index("--since") + 1] == expected_since
