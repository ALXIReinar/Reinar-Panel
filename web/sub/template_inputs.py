from ipaddress import ip_address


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
