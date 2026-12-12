import base64
from configparser import ConfigParser
from configparser import Error as ConfigError
from ipaddress import ip_interface, ip_network
from urllib.parse import urlsplit

from vnode_checker.stage_s1 import check


def profile_checks(
    profile: str,
    port: int,
    hop_range: tuple[int, int] | None = None,
    *,
    require_awg_options: bool = True,
) -> list[dict]:
    """Проверяет нативный профиль, полученный от саб-сервиса."""
    config = ConfigParser(interpolation=None)
    try:
        config.read_string(profile)
        interface, peer = config["Interface"], config["Peer"]
        address = ip_interface(interface["Address"])
        route = ip_network(peer["AllowedIPs"])
        endpoint = urlsplit(f"//{peer['Endpoint']}")
        endpoint_port = endpoint.port
        keys = (interface["PrivateKey"], peer["PublicKey"], peer["PresharedKey"])
        valid_keys = all(len(base64.b64decode(key, validate=True)) == 32 for key in keys)
        awg_fields = ("Jc", "Jmin", "Jmax", "S1", "S2", "H1", "H2", "H3", "H4")
        options = all(interface.get(field) for field in awg_fields)
    except (ConfigError, KeyError, ValueError):
        return [check("conf_structure", False, "Не удалось разобрать профиль")]

    port_matches = endpoint_port == port
    if hop_range is not None and endpoint_port is not None:
        port_matches = hop_range[0] <= endpoint_port <= hop_range[1]
    checks = [
        check("conf_placeholders", "{" not in profile and "}" not in profile, "Шаблонные скобки"),
        check("conf_keys", valid_keys, "Ключи пира"),
        check("conf_address", address.version == route.version and route.prefixlen == 0, str(address)),
        check("conf_endpoint", bool(endpoint.hostname) and port_matches, endpoint_port),
    ]
    if require_awg_options:
        checks.append(check("conf_awg_options", options, "Параметры AmneziaWG"))
    return checks
