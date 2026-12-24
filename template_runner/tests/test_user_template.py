import pytest

from template_runner import create_vpn_like_user, resolve_user_template
from template_runner.core.link import render_link


def test_resolve_user_template_substitutes_markers():
    template = {'id': '{USER_UUID}', 'email': '{USER_SUB_ID}', 'level': 5, 'flow': 'xtls-rprx-vision'}
    assert resolve_user_template(template, 'uuid-1', 42) == {
        'id': 'uuid-1',
        'email': '42',
        'level': 5,
        'flow': 'xtls-rprx-vision',
    }


def test_resolve_user_template_requires_user_sub_id_when_marker_present():
    with pytest.raises(ValueError, match='USER_SUB_ID'):
        resolve_user_template({'email': '{USER_SUB_ID}'}, 'uuid-1', None)


def test_create_vpn_like_user_layer_priority_and_validation():
    ok, user = create_vpn_like_user(
        'uuid-1',
        7,
        {'id': '{USER_UUID}', 'shared': 'required'},
        {'shared': 'const_user', 'user_uuid': 'override-blocked'},
        {'shared': 'const_node', 'user_sub_id': 'override-blocked'},
    )
    assert ok is True
    assert user == {
        'id': 'uuid-1',
        'shared': 'const_node',
        'user_uuid': 'uuid-1',
        'user_sub_id': '7',
    }

    ok_bad, err = create_vpn_like_user('uuid-1', 7, None, {}, {})
    assert ok_bad is False
    assert isinstance(err, str)


def test_create_vpn_like_user_allows_none_in_constant_objects():
    """#35: None в constant_user_data_obj и constant_node_data_obj не роняет сборку пользователя."""
    ok, user = create_vpn_like_user('uuid-1', 7, {'id': '{USER_UUID}'}, None, None)
    assert ok is True
    assert user == {'id': 'uuid-1', 'user_uuid': 'uuid-1', 'user_sub_id': '7'}

    ok_user_only, user2 = create_vpn_like_user('uuid-2', 8, {'id': '{USER_UUID}'}, {'flow': 'vision'}, None)
    assert ok_user_only is True
    assert user2 == {'id': 'uuid-2', 'flow': 'vision', 'user_uuid': 'uuid-2', 'user_sub_id': '8'}

    ok_node_only, user3 = create_vpn_like_user('uuid-3', 9, {'id': '{USER_UUID}'}, None, {'sni': 'example.com'})
    assert ok_node_only is True
    assert user3 == {'id': 'uuid-3', 'sni': 'example.com', 'user_uuid': 'uuid-3', 'user_sub_id': '9'}

    ok_bad_type, err = create_vpn_like_user('uuid-4', 10, {'id': '{USER_UUID}'}, 'not-a-dict', {})  # type: ignore[arg-type]
    assert ok_bad_type is False
    assert isinstance(err, str)


def test_render_link_substitutes_empty_string_for_none_values():
    """#29: None в значениях render_link подставляется как пустая строка, а не 'None'."""
    rendered = render_link(
        'vless://{{uuid}}@{{host}}:{{port}}?sni={{sni}}', {'uuid': 'u1', 'host': 'h1', 'port': 443, 'sni': None}
    )
    assert rendered == 'vless://u1@h1:443?sni='
