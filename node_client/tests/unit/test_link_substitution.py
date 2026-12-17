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
