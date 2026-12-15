from ipaddress import IPv6Address, ip_address
from urllib.parse import urlsplit


def bracket_uri_host(uri: str, node_address: str) -> str:
    """Скобки нужны только вокруг известного IPv6 в authority готовой ссылки."""
    try:
        address = str(IPv6Address(node_address))
        parsed = urlsplit(uri)
    except ValueError:
        return uri
    user, separator, host_port = parsed.netloc.rpartition('@')
    if host_port != address and not host_port.startswith(address + ':'):
        return uri
    return parsed._replace(netloc=f'{user}{separator}[{address}]{host_port[len(address) :]}').geturl()


def urlsafe_address(node_ip_or_domain):
    try:
        # Проверяем, является ли адрес валидным IPv4 или IPv6
        node_ip_or_domain = str(ip_address(node_ip_or_domain))
    except ValueError:
        # Если это не IP, то считаем доменом. Конвертируем в punycode (IDNA)
        try:
            node_ip_or_domain = node_ip_or_domain.encode('idna').decode('ascii')
        except (UnicodeError, UnicodeDecodeError):
            # Если punycode провалился - оставляем как есть
            # Клиент получит ошибку DNS при попытке подключения
            # ВАЖНО: НЕ используем quote() для hostname - это сломает DNS резолвинг
            pass
    return node_ip_or_domain


def resolve_user_template(template: dict, uuid: str, user_sub_id: int | None = None) -> dict:
    """
    Подставляет значения в шаблон пользователя

    Поддерживаемые маркеры:
    - {USER_UUID} → uuid пользователя
    - {USER_SUB_ID} → id подписки пользователя. В json объекте преобразуется в str
    - Обычное значение (без {}) → используется как есть

    Args:
        template: Шаблон из required_user_data_obj
        uuid: UUID пользователя (обязательно)
        user_sub_id: Telegram username (опционально)

    Returns:
        dict: Разрешённый шаблон с подставленными значениями

    Raises:
        ValueError: Если требуется user_sub_id, но он не передан

    Examples:
        >>> template = {"id": "{USER_UUID}", "email": "{USER_SUB_ID}"}
        >>> resolve_user_template(template, "abc-123", 1)
        {"id": "abc-123", "email": "1"}

        >>> template = {"password": "{USER_UUID}", "level": 5}
        >>> resolve_user_template(template, "abc-123")
        {"password": "abc-123", "level": 5}
    """
    markers_map = {
        '{USER_UUID}': uuid,
        '{USER_SUB_ID}': str(user_sub_id),
    }

    # Проверяем что user_sub_id передан, если он требуется в шаблоне
    if '{USER_SUB_ID}' in template.values() and user_sub_id is None:
        raise ValueError(
            f"Одно из полей шаблона требует user_sub_id (плейсхолдер {{USER_SUB_ID}}), "  # noqa: F541
            f"но оно не передано"  # noqa: F541
        )

    resolved = {}
    for key, value in template.items():
        # Если значение не строка, используем как есть
        if not isinstance(value, str):
            resolved[key] = value
            continue

        # Подстановка маркеров, если значение совпадает с ключом
        if value in markers_map:
            resolved[key] = markers_map[value]
        else:
            # Обычное значение - используем как есть
            resolved[key] = value

    return resolved


def create_vpn_like_user(
    user_uuid,
    user_sub_id,
    required_user_data_obj: dict | None,
    constant_user_data_obj: dict | None,
    constant_node_data_obj: dict | None,
):
    """Собирает готовый объект пользователя для впн-ядра из шаблон-скриптов"""

    "1. Подстановка значений в шаблон через плейсхолдеры"
    try:
        if (
            not isinstance(required_user_data_obj, dict)
            or not isinstance(constant_user_data_obj, dict)
            or not isinstance(constant_node_data_obj, dict)
        ):
            raise TypeError('Поля шаблона пользователя и констант ноды должны быть JSON-объектами')
        required_user_obj = resolve_user_template(
            template=required_user_data_obj,
            uuid=user_uuid,
            user_sub_id=user_sub_id,
        )
        final_user_obj = {
            **required_user_obj,
            **constant_user_data_obj,
            **constant_node_data_obj,
            'user_uuid': user_uuid,
            'user_sub_id': str(user_sub_id),
        }
        return True, final_user_obj
    except Exception as e:
        return False, repr(e)
