import json
import time
from ipaddress import ip_network
from pathlib import Path

from vnode_checker.db import Row
from vnode_checker.sandbox.compiler import TemplateCompiler

_SUBSCRIPTION_ID_FIELDS = ("email", "name", "username")


def _matches_subscription(entry: object, user_id: str, user_uuid: str) -> bool:
    return (
        entry == user_id
        or (isinstance(entry, dict) and any(entry.get(field) == user_id for field in _SUBSCRIPTION_ID_FIELDS))
        or any(value == user_uuid for value in leaves(entry))
    )


class NodeConfig:
    def __init__(self, node: Row, template: Row):
        self.path = Path(node["config_path"])
        self.state_path = self.path.with_suffix(self.path.suffix + ".state.json")
        self.is_awg = (node.get("service_name") or "").startswith("awg-quick@")
        self.params = node.get("constant_node_data_obj") or {}
        self.user_cursors = template.get("user_cursors") or []
        script = template["config2json_script"]
        self.convert = (
            json.loads
            if script is None
            else TemplateCompiler.get_compiled_func(script, "config2json", template["conf_converter_libs"])
        )

    def read(self) -> dict:
        text = self.path.read_text(encoding="utf-8")
        data = self.convert(text)
        if not isinstance(data, dict):
            raise ValueError("Конвертер конфига должен вернуть JSON-объект")
        return data

    def has_subscription_revision(self, subscription: Row) -> bool:
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        revisions = state.get("revisions") if isinstance(state, dict) else None
        return isinstance(revisions, dict) and str(subscription["id"]) in revisions

    def versioned_addition_applied(self, subscription: Row) -> bool:
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(state, dict) or state.get("pending") is not False:
            return False
        revisions = state.get("revisions")
        users = state.get("users")
        return (
            isinstance(revisions, dict)
            and str(subscription["id"]) in revisions
            and isinstance(users, list)
            and any(isinstance(user, dict) and user.get("user_uuid") == str(subscription["uuid"]) for user in users)
        )

    def versioned_removal_applied(self, subscription: Row) -> bool:
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(state, dict) or state.get("pending") is not False:
            return False
        revisions = state.get("revisions")
        users = state.get("users")
        return (
            isinstance(revisions, dict)
            and str(subscription["id"]) in revisions
            and isinstance(users, list)
            and all(
                isinstance(user, dict)
                and isinstance(user.get("user_uuid"), str)
                and user["user_uuid"] != str(subscription["uuid"])
                for user in users
            )
        )

    def awg_peer(self, data: dict, sub_id: int) -> dict | None:
        network = ip_network(self.params.get("node_ipv6_subnet") or self.params["node_ipv4_subnet"], strict=False)
        offset = sub_id
        if network.version == 4:
            usable_ips = network.num_addresses - 2
            offset = sub_id % usable_ips + 1 if usable_ips > 0 else 0
        allowed_ip = f"{network[offset]}/{network.max_prefixlen}"
        return next((peer for peer in data["Peers"] if peer.get("AllowedIPs") == allowed_ip), None)

    def _configured_users(self, data: dict) -> list[object]:
        if not self.user_cursors:
            raise ValueError("У шаблона нет курсоров пользователей")
        users: list[object] = []
        for cursor in self.user_cursors:
            current = data
            for key in cursor.split("___"):
                if isinstance(current, list):
                    current = current[int(key)]
                elif isinstance(current, dict):
                    current = current[key]
                else:
                    raise ValueError("Некорректный путь к массиву пользователей")
            if not isinstance(current, list):
                raise ValueError("Курсор пользователей не указывает на массив")
            users.extend(current)
        return users

    def wait_user(self, subscription: Row, present: bool, timeout: int) -> tuple[dict | None, float]:
        started = time.monotonic()
        user_uuid = str(subscription["uuid"])
        user_id = str(subscription["id"])
        while True:
            try:
                data = self.read()
                found = (
                    self.awg_peer(data, subscription["id"]) is not None
                    if self.is_awg
                    else any(_matches_subscription(entry, user_id, user_uuid) for entry in self._configured_users(data))
                )
            except (OSError, ValueError, KeyError, IndexError):
                pass
            else:
                if found == present:
                    return data, time.monotonic() - started
            elapsed = time.monotonic() - started
            if elapsed >= timeout:
                return None, elapsed
            time.sleep(min(1, timeout - elapsed))


def leaves(value):
    if isinstance(value, dict):
        for child in value.values():
            yield from leaves(child)
    elif isinstance(value, list):
        for child in value:
            yield from leaves(child)
    else:
        yield value
