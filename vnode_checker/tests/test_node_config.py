import json

import pytest

from vnode_checker.node_config import NodeConfig


def test_wait_user_ignores_subscription_id_outside_user_arrays(tmp_path):
    # Адрес интерфейса и endpoint метрик содержат число 1 даже после удаления пира.
    path = tmp_path / "config.json"
    data = {
        "endpoints": [{"address": ["172.31.0.1/16"], "peers": []}],
        "experimental": {"v2ray_api": {"listen": "127.0.0.1:10085", "stats": {"users": []}}},
    }
    path.write_text(json.dumps(data))
    config = NodeConfig(
        {"config_path": str(path)},
        {
            "config2json_script": None,
            "user_cursors": ["endpoints___0___peers", "experimental___v2ray_api___stats___users"],
        },
    )
    subscription = {"id": 1, "uuid": "00000000-0000-4000-8000-000000000001"}

    assert config.wait_user(subscription, False, 0)[0] == data
    assert config.wait_user(subscription, True, 0)[0] is None

    data["endpoints"][0]["peers"].append({"name": "1", "allowed_ips": ["172.31.0.2/32"]})
    path.write_text(json.dumps(data))
    assert config.wait_user(subscription, True, 0)[0] == data
    assert config.wait_user(subscription, False, 0)[0] is None


@pytest.mark.parametrize("entry", [{"user_uuid": "UUID"}, {"account": {"identifiers": ["UUID"]}}])
def test_wait_user_finds_exact_uuid_in_custom_cursor(tmp_path, entry):
    path = tmp_path / "config.json"
    subscription = {"id": 1, "uuid": "UUID"}
    config = NodeConfig({"config_path": str(path)}, {"config2json_script": None, "user_cursors": ["accounts"]})
    data = {"accounts": [entry], "metadata": {"user_uuid": "UUID"}}
    path.write_text(json.dumps(data))
    assert config.wait_user(subscription, True, 0)[0] == data
    assert config.wait_user(subscription, False, 0)[0] is None

    data["accounts"] = [{"id": "prefix-UUID-suffix"}]
    path.write_text(json.dumps(data))
    assert config.wait_user(subscription, False, 0)[0] == data


def test_wait_user_ignores_integer_fields_like_level_on_other_clients(tmp_path):
    """Числовые поля других клиентов (например level: 1) не должны приниматься за подписку с ID 1."""
    path = tmp_path / "xray.json"
    data = {
        "inbounds": [
            {
                "settings": {
                    "clients": [
                        {"id": "00000000-0000-4000-8000-000000000099", "email": "99", "level": 1},
                    ]
                }
            }
        ],
        "experimental": {"v2ray_api": {"stats": {"users": []}}},
    }
    path.write_text(json.dumps(data))
    config = NodeConfig(
        {"config_path": str(path)},
        {
            "config2json_script": None,
            "user_cursors": ["inbounds___0___settings___clients", "experimental___v2ray_api___stats___users"],
        },
    )
    subscription = {"id": 1, "uuid": "00000000-0000-4000-8000-000000000001"}

    assert config.wait_user(subscription, True, 0)[0] is None
    assert config.wait_user(subscription, False, 0)[0] == data

    data["experimental"]["v2ray_api"]["stats"]["users"].append("1")
    path.write_text(json.dumps(data))
    assert config.wait_user(subscription, True, 0)[0] == data
