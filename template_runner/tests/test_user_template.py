import pytest

from template_runner import create_vpn_like_user, resolve_user_template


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
