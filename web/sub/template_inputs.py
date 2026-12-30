from ipaddress import ip_address

DEFAULT_COUNTRY_FLAG = '🌐'


def country_code_to_flag(country_code: str | None) -> str:
    """Преобразует ISO 3166-1 alpha-2 код страны в эмодзи-флаг; дефолт 🌐."""
    if not country_code or len(country_code) != 2:
        return DEFAULT_COUNTRY_FLAG
    code = country_code.upper()
    if not ('A' <= code[0] <= 'Z' and 'A' <= code[1] <= 'Z'):
        return DEFAULT_COUNTRY_FLAG
    return chr(0x1F1E6 + ord(code[0]) - ord('A')) + chr(0x1F1E6 + ord(code[1]) - ord('A'))


def format_location_title(title: str, country_code: str | None) -> tuple[str, str]:
    """Возвращает (n_flag, formatted_title) в формате '{n_flag}:{title[:28]}' с учётом лимита Happ (30 символов)."""
    n_flag = country_code_to_flag(country_code)
    return n_flag, f'{n_flag}:{title[:28]}'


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
