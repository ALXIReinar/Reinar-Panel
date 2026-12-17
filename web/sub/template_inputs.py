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
