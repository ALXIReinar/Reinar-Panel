def resolve_user_template(template: dict, uuid: str, user_sub_id: int | str | None = None) -> dict:
    """Подставляет значения маркеров {USER_UUID} и {USER_SUB_ID} в шаблон пользователя."""
    markers_map = {
        '{USER_UUID}': uuid,
        '{USER_SUB_ID}': str(user_sub_id),
    }

    if '{USER_SUB_ID}' in template.values() and user_sub_id is None:
        raise ValueError("Одно из полей шаблона требует user_sub_id (плейсхолдер {USER_SUB_ID}), но оно не передано")

    resolved = {}
    for key, value in template.items():
        if not isinstance(value, str):
            resolved[key] = value
            continue
        resolved[key] = markers_map.get(value, value)

    return resolved


def create_vpn_like_user(
    user_uuid: str,
    user_sub_id: int | str,
    required_user_data_obj: dict | None,
    constant_user_data_obj: dict | None,
    constant_node_data_obj: dict | None,
) -> tuple[bool, dict | str]:
    """Собирает суперобъект пользователя для VPN-ядра и скриптов шаблонов."""
    try:
        if (
            not isinstance(required_user_data_obj, dict)
            or (constant_user_data_obj is not None and not isinstance(constant_user_data_obj, dict))
            or (constant_node_data_obj is not None and not isinstance(constant_node_data_obj, dict))
        ):
            raise TypeError('Поля шаблона пользователя и констант ноды должны быть JSON-объектами')
        required_user_obj = resolve_user_template(
            template=required_user_data_obj,
            uuid=user_uuid,
            user_sub_id=user_sub_id,
        )
        final_user_obj = {
            **required_user_obj,
            **(constant_user_data_obj or {}),
            **(constant_node_data_obj or {}),
            'user_uuid': user_uuid,
            'user_sub_id': str(user_sub_id),
        }
        return True, final_user_obj
    except Exception as exc:
        return False, repr(exc)
