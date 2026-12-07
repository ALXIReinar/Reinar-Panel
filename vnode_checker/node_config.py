import json
import re
import time
from ipaddress import ip_network
from pathlib import Path

from vnode_checker.db import Row
from vnode_checker.sandbox.compiler import TemplateCompiler


class NodeConfig:
    def __init__(self, node: Row, template: Row):
        self.path = Path(node["config_path"])
        self.is_awg = (node.get("service_name") or "").startswith("awg-quick@")
        self.params = node.get("constant_node_data_obj") or {}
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

    def versioned_removal_applied(self, subscription: Row) -> bool:
        state_path = self.path.with_suffix(self.path.suffix + ".state.json")
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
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

    def wait_user(self, subscription: Row, present: bool, timeout: int) -> tuple[dict | None, float]:
        started = time.monotonic()
        user_uuid = str(subscription["uuid"])
        # Короткий ID подписки может случайно встретиться внутри ключа или short ID ядра.
        user_id = re.compile(rf"(?<![A-Za-z0-9]){re.escape(str(subscription['id']))}(?![A-Za-z0-9])")
        while True:
            try:
                data = self.read()
            except (OSError, ValueError):
                data = None
            elapsed = time.monotonic() - started
            if data is not None:
                found = (
                    self.awg_peer(data, subscription["id"]) is not None
                    if self.is_awg
                    else any(
                        isinstance(value, str) and (user_uuid in value or user_id.search(value))
                        for value in leaves(data)
                    )
                )
                if found == present:
                    return data, elapsed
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
