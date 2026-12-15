import pytest

from node_client.utils.tmp_url_render import generate_link_from_json
from web.utils.config_renderer import generate_config_link_from_raw_content


@pytest.mark.asyncio
@pytest.mark.parametrize('service', ['web', 'node'])
@pytest.mark.parametrize(
    'template', ['{{ 2 + 2 }}', '{{ key.upper }}', '{% if key %}x{% endif %}', pytest.param('x' * 70000, id='oversize')]
)
async def test_no_expressions(service, template):
    with pytest.raises(ValueError):
        if service == 'web':
            await generate_config_link_from_raw_content('{"key":"foo"}', template)
        else:
            generate_link_from_json(template, {'key': 'foo'})


@pytest.mark.asyncio
async def test_no_output_amplification():
    with pytest.raises(ValueError, match='длинная'):
        await generate_config_link_from_raw_content('{"key":"' + 'a' * 4096 + '"}', '{{key}}' * 17)


@pytest.mark.asyncio
async def test_two_stages():
    template = 'scheme://{custom}@{n_address}:{{ ports___0 }}'
    assert (
        await generate_config_link_from_raw_content('{"ports":[443]}', template) == 'scheme://{custom}@{n_address}:443'
    )
    assert generate_link_from_json(template, {'ports': [443]}) == (True, 'scheme://{custom}@{n_address}:443')
