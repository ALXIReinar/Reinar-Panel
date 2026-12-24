import pytest

from node_client.utils.tmp_url_render import generate_link_from_json


@pytest.mark.parametrize(
    'template', ['{{ 2 + 2 }}', '{{ key.upper }}', '{% if key %}x{% endif %}', pytest.param('x' * 70000, id='oversize')]
)
def test_no_expressions(template):
    with pytest.raises(ValueError):
        generate_link_from_json(template, {'key': 'foo'})


def test_two_stages():
    template = 'scheme://{custom}@{n_address}:{{ ports___0 }}'
    assert generate_link_from_json(template, {'ports': [443]}) == (True, 'scheme://{custom}@{n_address}:443')


def test_null_value_renders_as_empty_string_not_none():
    """#29: null-значение в JSON-конфиге подставляется как пустая строка, а не 'None'."""
    template = 'vless://u@h:443?sni={{ sni }}&sid={{ sid }}'
    ok, link = generate_link_from_json(template, {'sni': None, 'sid': 'abcd'})
    assert ok is True
    assert link == 'vless://u@h:443?sni=&sid=abcd'
