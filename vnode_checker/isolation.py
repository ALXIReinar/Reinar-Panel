import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from vnode_checker.config import Config
from vnode_checker.db import Database, Row
from vnode_checker.node_config import NodeConfig
from vnode_checker.osutil import OperatingSystem
from vnode_checker.panel_api import Http, Panel

ANSI = re.compile(r"\x1b\[[0-9;]*m")
# Запас на откат системных часов (например, синхронизация Hyper-V в WSL2 или NTP):
# journalctl хранит записи в монотонном порядке, но --since фильтрует по realtime-метке.
JOURNAL_CLOCK_SKEW_MARGIN = timedelta(seconds=15)


class PreconditionFailed(RuntimeError):
    pass


def unit_name(node: Row) -> str:
    name = node.get("service_name")
    if isinstance(name, str) and (match := re.fullmatch(r"awg-quick@(awg[0-9]+)\.service", name)):
        if node.get("config_path") == str(Path("/etc/amnezia/amneziawg") / f"{match[1]}.conf"):
            return name
    if not isinstance(name, str) or not re.fullmatch(rf"reinar-[a-z0-9]+-{node['id']}", name):
        raise ValueError(f"Некорректное имя unit для ноды {node['id']}")
    return name


def stability_window(cfg: Config) -> int:
    low, high = cfg.timeouts.stability_window_s
    return (low + high) // 2


class Stand:
    def __init__(self, cfg: Config, db: Database, panel: Panel, os: OperatingSystem):
        self.cfg = cfg
        self.db = db
        self.panel = panel
        self.os = os

    def prepare(self, node_id: int | None = None) -> tuple[Row, Row]:
        cfg = self.cfg
        physical = self.db.physical_node(cfg.physical_node_title)
        if not physical or not physical["is_active"]:
            raise PreconditionFailed("Физическая нода отсутствует или не активна")
        sub = self.db.subscription(cfg.test_user_id, cfg.test_sub_plan_id)
        if not sub or not sub["is_active"] or not sub["plan_active"]:
            raise PreconditionFailed("Тестовая подписка или план отсутствуют либо не активны")
        foreign_ids = {row["id"] for row in self.db.visible_nodes(physical["id"])}
        foreign_ids.update(self.db.plan_vnodes(cfg.test_sub_plan_id))
        foreign_ids.discard(node_id)
        if foreign_ids:
            raise PreconditionFailed(f"Другие видимые ноды или локации тестового плана — {sorted(foreign_ids)}")
        for other in self.db.node_units(physical["id"]):
            if other["id"] == node_id or not other["service_name"]:
                continue
            state = self.os.show(other["service_name"], "ActiveState").get("ActiveState")
            if state in {"active", "activating", "reloading", "deactivating"}:
                raise PreconditionFailed(f"Другая нода ещё работает — {other['id']}, {other['service_name']}")
        selected = self.db.vnode(node_id) if node_id is not None else None
        allowed_pids = self.os.cgroup_pids(unit_name(selected)) if selected else set()
        occupied = [
            listener.raw
            for listener in self.os.listeners()
            if listener.port in cfg.required_free_ports and (not listener.pids or not listener.pids <= allowed_pids)
        ]
        if occupied:
            raise PreconditionFailed("Заняты порты:\n" + "\n".join(occupied))
        http = Http(cfg.timeouts.http_s)
        try:
            for url in dict.fromkeys((cfg.install_admin_url, cfg.admin_url, cfg.sub_service_url)):
                http.request("GET", url, "/")
        except RuntimeError as exc:
            raise PreconditionFailed(str(exc)) from None
        finally:
            http.close()
        return physical, sub

    def cleanup(self, node: Row, template: Row, sub: Row, *, detach_started: datetime | None = None) -> None:
        node_id = node["id"]
        unit = unit_name(node)
        plans = self.db.attached_plans(node_id)
        plan_id = self.cfg.test_sub_plan_id
        if set(plans) - {plan_id}:
            raise RuntimeError(f"Нода {node_id} используется в других планах")
        timeout = self.cfg.timeouts.unbind_wait_s
        if plan_id in plans:
            if not node["user_visible"] or self.os.show(unit, "ActiveState").get("ActiveState") != "active":
                raise RuntimeError(f"Для отвязки ноды {node_id} требуется работающий видимый unit")
            deadline = time.monotonic() + timeout
            while self.db.user_actions_pending(node_id):
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"Операции привязки ноды {node_id} остались в очереди")
                time.sleep(1)
            detach_started = detach_started or datetime.now(UTC)
            self.panel.remove_vnode(plan_id, node_id)
        if detach_started is not None and (node["user_visible"] or plan_id in plans):
            self._wait_unbound(node, template, sub, detach_started)
        elif node["user_visible"] and NodeConfig(node, template).wait_user(sub, False, 0)[0] is None:
            raise RuntimeError(f"Пользователь остался в конфиге ноды {node_id}")
        if node["user_visible"] or detach_started is not None:
            if self.db.attached_plans(node_id):
                raise RuntimeError(f"Не подтверждена отвязка ноды {node_id}")
            if node["user_visible"]:
                self.panel.set_visible(node_id, False)
        self.os.systemctl("stop", unit)
        self.os.systemctl("disable", unit)
        state = self.os.show(unit, "ActiveState", "MainPID", "UnitFileState")
        if state.get("ActiveState") not in {"inactive", "failed"} or state.get("MainPID") != "0":
            raise RuntimeError(f"Не подтверждена остановка ноды {node_id}")
        if state.get("UnitFileState") != "disabled":
            raise RuntimeError(f"Не подтверждено отключение автозапуска ноды {node_id}")

    def _wait_unbound(self, node: Row, template: Row, sub: Row, started: datetime) -> None:
        node_id = node["id"]
        config = NodeConfig(node, template)
        deadline = time.monotonic() + self.cfg.timeouts.unbind_wait_s
        marker = rf"node_proto_id: {node_id}\b"
        uuid = re.escape(str(sub["uuid"]))
        path = re.escape(str(config.path))
        removed = f"Пользователь удалён из буфера | node_proto_id: {node_id} | uuid: "
        delete_request = f"Операция над пользователями | action: delete; node_proto_id: {node_id};"
        absent = rf"Пользователя с uuid не существует в этом конфиге \| uuid: {uuid} \| config_file: {path}$"
        write = rf"Запись на диск \| {marker}.*\n"
        written = rf"Успешная запись \| {marker}"
        completed_write = re.compile(rf"{write}[\s\S]*?{written}")
        since = max(0.0, (started - JOURNAL_CLOCK_SKEW_MARGIN).timestamp())
        while True:
            output = self.os.run(
                "journalctl",
                "-u",
                self.cfg.node_client_unit,
                "--no-pager",
                "--output=cat",
                "--since",
                f"@{since:.6f}",
            )
            journal = ANSI.sub("", output.stdout)
            # Завершение записи вставки может прийти уже после удаления из буфера.
            _, found_removal, after_removal = journal.rpartition(removed)
            applied = found_removal and completed_write.search(after_removal)
            no_change = not found_removal and re.search(absent, journal, re.MULTILINE)
            _, requested, after_request = journal.partition(delete_request)
            revision_applied = (
                requested and completed_write.search(after_request) and config.versioned_removal_applied(sub)
            )
            if (applied or no_change or revision_applied) and not self.db.user_actions_pending(node_id):
                data, _ = config.wait_user(sub, False, 0)
                if data is not None and self.os.show(unit_name(node), "ActiveState").get("ActiveState") == "active":
                    return
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Журнал нод-клиента не подтвердил удаление пользователя с ноды {node_id}")
            time.sleep(1)
