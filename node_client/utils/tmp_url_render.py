from flatten_json import flatten

from template_runner.core.link import render_link


def generate_link_from_json(tmp_link: str, node_config_json: dict):
    """
    Собирает готовую конфиг-ссылку для клиента до этапа подстановки user_uuid перед самой выдачей подписки

    :param tmp_link: vless://{user___uuid}@{{node___address}}:{{inbounds___0___port}}?encryption=none...type={{inbounds___0___streamSettings___network}}#{{node___title}}
    :param node_config_json: конфиг файл ноды
    :param node_ip_or_domain: публичный ip ноды или домен для. Необходим в пользовательском конфиге
    :param node_title:
    :return: vless://{user_uuid}@192.168.1.100:443?encryption=none&flow=xtls-rprx-vision&security=reality&sni=ads.x5.ru&fp=chrome&pbk=ABC123...&sid=709c400f8da05efa&type=tcp#MyNode
    """

    "делаем все элементы плоскими"
    flat_config = flatten(node_config_json, separator='___')
    flat_config = {k: ('' if v is None else v) for k, v in flat_config.items()}

    "Рендерим двойные плейсхолдеры '{{v___0___item}}' "
    return True, render_link(tmp_link, flat_config)
