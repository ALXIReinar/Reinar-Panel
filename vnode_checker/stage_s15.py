import base64
import json
import time
from urllib.parse import parse_qsl, unquote, urlsplit

from flatten_json import flatten
from jinja2 import Template

from vnode_checker.amneziawg import profile_checks
from vnode_checker.db import Row
from vnode_checker.isolation import Stand, stability_window, unit_name
from vnode_checker.node_config import NodeConfig, leaves
from vnode_checker.stage_s1 import check, stage
from vnode_checker.sub_service import SubService


def vmess_payload(link: str) -> dict:
    encoded = link.removeprefix("vmess://").split("#", 1)[0]
    try:
        obj = json.loads(base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True))
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


def link_title(link: str) -> str:
    if link.startswith("vmess://"):
        return unquote(str(vmess_payload(link).get("ps", "")))
    return unquote(link.partition("#")[2])


def hysteria_checks(link: str, subscription: Row, sni: str, config: dict) -> list[dict]:
    try:
        uri = urlsplit(link)
    except ValueError:
        return [check("hysteria_uri", False, "Неверный URI Hysteria2")]
    credentials = {"username": str(subscription["id"]), "password": str(subscription["uuid"])}
    expected_auth = f"{credentials['username']}:{credentials['password']}"
    server_auth = config.get("auth") or {}
    query = parse_qsl(uri.query, keep_blank_values=True)
    tls = [(key, value) for key, value in query if key in {"sni", "insecure"}]
    obfs = [(key, value) for key, value in query if key in {"obfs", "obfs-password"}]
    server_obfs = config.get("obfs") or {}
    obfs_type = server_obfs.get("type", "")
    expected_obfs = []
    if obfs_type == "salamander":
        expected_obfs = [("obfs", "salamander"), ("obfs-password", server_obfs["salamander"]["password"])]
    return [
        check("hysteria_uri", uri.scheme in {"hy2", "hysteria2"}, uri.scheme),
        check(
            "hysteria_auth",
            unquote(uri.netloc.rpartition("@")[0]) == expected_auth
            and server_auth.get("type") == "userpass"
            and credentials in server_auth.get("users", []),
            "Учетные данные подписки сверены с userpass",
        ),
        check(
            "hysteria_tls",
            bool(sni) and sorted(tls) in ([("sni", sni)], [("insecure", "0"), ("sni", sni)]),
            "SNI и проверка сертификата",
        ),
        check(
            "hysteria_obfs",
            obfs_type in {"", "salamander"} and sorted(obfs) == expected_obfs,
            "Параметры обфускации сверены с конфигом",
        ),
    ]


def structural_checks(link: str, port: int, hop_range: tuple[int, int] | None = None) -> list[dict]:
    decoded = unquote(link.split("#", 1)[0])
    checks = [check("placeholders", "{" not in decoded and "}" not in decoded, "Шаблонные скобки")]
    scheme, separator, _ = link.partition("://")
    checks.append(check("uri_scheme", bool(scheme and separator), scheme))
    if scheme == "vmess":
        obj = vmess_payload(link)
        required = {"ps", "add", "id", "net"}
        if obj.get("net") in {"grpc", "ws", "httpupgrade"}:
            required.add("path")
        missing = sorted(key for key in required if not obj.get(key))
        checks.append(
            check("json_values", not missing and not any("{" in str(v) or "}" in str(v) for v in leaves(obj)), missing)
        )
        checks.append(check("link_port", str(obj.get("port")) == str(port), obj.get("port")))
        return checks
    try:
        uri = urlsplit(link)
        if scheme in {"hy2", "hysteria2"} and hop_range:
            advertised = uri.netloc.rpartition(":")[2]
            expected = f"{hop_range[0]}-{hop_range[1]}"
            keys = [key for key, value in parse_qsl(uri.query, keep_blank_values=True) if not value]
            checks.extend(
                [
                    check("query_values", not keys, keys),
                    check("link_port", bool(uri.hostname) and advertised == expected, advertised),
                ]
            )
            return checks
        host, uri_port = uri.hostname, uri.port
    except ValueError:
        host, uri_port = None, None
    if host and uri_port is not None:
        keys = [key for key, value in parse_qsl(uri.query, keep_blank_values=True) if not value]
        port_matches = uri_port == port
        if scheme in {"wireguard", "awg"} and hop_range:
            port_matches = hop_range[0] <= uri_port <= hop_range[1]
        checks.extend([check("query_values", not keys, keys), check("link_port", port_matches, uri_port)])
        return checks
    checks.append(check("link_port", False, "Не удалось разобрать хост и порт"))
    return checks


def _wait_config_applied(
    stand: Stand,
    config: NodeConfig,
    unit: str,
    node: Row,
    subscription: Row,
    before_pid: str | None,
    already_present: bool,
    deadline: float,
    timeout: int,
) -> tuple[bool, str]:
    restarts_core = "restart" in (node.get("reload_core_command") or "")
    has_revision = config.has_subscription_revision(subscription)
    if not restarts_core and not has_revision:
        return True, "Ожидание перезапуска не требуется"
    while True:
        state = stand.os.show(unit, "ActiveState", "MainPID")
        active_state = state.get("ActiveState")
        if active_state == "failed":
            return False, "Unit перешёл в состояние failed во время применения конфига"
        has_revision = config.has_subscription_revision(subscription)
        if has_revision:
            applied = config.versioned_addition_applied(subscription) and active_state == "active"
        else:
            current_pid = state.get("MainPID")
            pid_ok = (
                bool(current_pid)
                and current_pid != "0"
                and (already_present or not before_pid or before_pid == "0" or current_pid != before_pid)
            )
            applied = active_state == "active" and pid_ok
        if applied:
            return True, "Конфиг применён ядром"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False, f"Применение конфига ядром не подтверждено за {timeout} с"
        # Конфиг уже записан на диск; ждём завершения штатного рестарта ядра перед окном стабильности.
        time.sleep(min(0.25, remaining))


def run_s15(stand: Stand, service: SubService, node: Row, template: Row, subscription: Row) -> dict:
    unit = unit_name(node)
    node_id = node["id"]
    config = NodeConfig(node, template)
    already_present = config.wait_user(subscription, True, 0)[0] is not None
    before = stand.os.show(unit, "MainPID").get("MainPID")
    stand.panel.set_visible(node_id, True)
    stand.panel.add_vnode(stand.cfg.test_sub_plan_id, node_id)
    timeout = stand.cfg.timeouts.bind_wait_s
    deadline = time.monotonic() + timeout
    data, waited = config.wait_user(subscription, True, timeout)
    after = stand.os.show(unit, "MainPID").get("MainPID")
    checks = [
        check(
            "user_in_config",
            data is not None,
            "Пользователь найден"
            if data is not None
            else f"Запись пользователя в конфиг не подтверждена за {waited:.1f} с",
        )
    ]
    result = {
        "main_pid_before": before,
        "main_pid_after": after,
        "waited_s": waited,
        "note": "Принятие клиентом проверяет S2",
    }
    if data is None:
        return result | stage(checks)
    if not config.is_awg:
        applied, apply_detail = _wait_config_applied(
            stand, config, unit, node, subscription, before, already_present, deadline, timeout
        )
        if not applied:
            checks.append(check("core_after_bind", False, apply_detail))
        else:
            stable, evidence = stand.os.stable(unit, stability_window(stand.cfg))
            checks.append(check("core_after_bind", stable, evidence))
            result["main_pid_after"] = evidence["after"].get("MainPID")
    if config.is_awg:
        peer = config.awg_peer(data, subscription["id"])
        if peer is None:
            raise RuntimeError("Пир исчез из конфига после привязки")
        expected = [peer["PublicKey"], peer["AllowedIPs"]]
        while True:
            live = stand.os.run("awg", "show", config.path.stem, "allowed-ips").stdout
            active = expected in [line.split() for line in live.splitlines()]
            remaining = deadline - time.monotonic()
            if active or remaining <= 0:
                break
            # Файл уже записан, а awg syncconf может ещё выполняться.
            time.sleep(min(0.25, remaining))
        checks.append(
            check(
                "awg_peer_active",
                active,
                "Пир загружен через awg syncconf" if active else f"Пир не появился в ядре за {timeout} с",
            )
        )
    latest = stand.db.vnode(node_id)
    if not latest:
        raise RuntimeError(f"Нода {node_id} исчезла из БД")
    template_title = template["title"]
    native_awg = template_title.startswith(("amneziawg-", "singbox-awg-"))
    wg_family = native_awg or template_title.startswith("singbox-wg-")
    params = latest["constant_node_data_obj"] or {}
    hop_range = (
        (params["node_hop_start"], params["node_hop_end"])
        if {"node_hop_start", "node_hop_end"} <= params.keys()
        else None
    )
    links = service.links(subscription["b64_id"], "hiddify" if wg_family else "happ")
    by_title = [(link_title(link), link) for link in links]
    matched = [link for title, link in by_title if title == latest["title"]]
    expected_links = 0 if wg_family and "-ipv6" in template_title else 1
    checks.append(check("subscription_link", len(matched) == expected_links, [title for title, _ in by_title]))
    if len(matched) == expected_links == 1:
        result["link"] = matched[0]
        checks.extend(structural_checks(matched[0], latest["proto_port"], hop_range))
        if template_title.startswith("hysteria-"):
            checks.extend(hysteria_checks(matched[0], subscription, params.get("node_sni", ""), data))
    if native_awg or template_title.startswith("singbox-wg-ipv6"):
        profiles = service.profiles(subscription["b64_id"])
        matched_profiles = [item["config"] for item in profiles if item["title"] == latest["title"]]
        checks.append(check("subscription_conf", len(matched_profiles) == 1, latest["title"]))
        if len(matched_profiles) == 1:
            result["conf"] = matched_profiles[0]
            checks.extend(
                profile_checks(matched_profiles[0], latest["proto_port"], hop_range, require_awg_options=native_awg)
            )
    rendered = Template(template["url_tmp"]).render(flatten(data, separator="___"))
    saved = latest["config_link"]
    checks.append(
        check(
            "recomputed_link",
            rendered == saved,
            None
            if rendered == saved
            else {
                "db": saved,
                "recomputed": rendered,
            },
        )
    )
    return result | stage(checks)
