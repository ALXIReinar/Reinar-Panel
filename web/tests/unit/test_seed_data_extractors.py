"""Тесты очистки устаревших templates_users_extractors в seed_data.py и корректности cli_cmds."""

import json
from pathlib import Path

import pytest

from web.db.seed_data import insert_proto_templates


def test_seed_data_amneziawg_cli_cmds_do_not_duplicate_awg_quick_prefix():
    """Ловит дубль awg-quick@{service_name}: conf-install.sh уже регистрирует service_name='awg-quick@<iface>.service'."""
    seed_path = Path(__file__).resolve().parents[2] / 'db' / 'seed_data.json'
    data = json.loads(seed_path.read_text(encoding='utf-8'))
    bad = []
    for tpl in data.get('proto_templates', []):
        cmds = (tpl.get('cli_cmds') or {}).get('commands') or []
        for item in cmds:
            cmd = item.get('command', '') if isinstance(item, dict) else str(item)
            if 'awg-quick@{service_name}' in cmd:
                bad.append((tpl['title'], cmd))
    assert bad == []


@pytest.mark.asyncio
async def test_insert_proto_templates_deletes_stale_extractors(db_pool, db_seed):
    """Устаревший экстрактор шаблона, отсутствующий в seed_data, удаляется при обновлении."""
    title = 'test-stale-extractor-tpl'
    template_v1 = {
        'title': title,
        'core_id': 1,
        'status': 2,
        'templates_users_extractors': [
            {'flatten_array_cursor': 'inbounds.*.clients', 'extractor_script': 'pass', 'libs': None},
            {'flatten_array_cursor': 'obsolete.cursor', 'extractor_script': 'pass', 'libs': None},
        ],
    }
    template_v2 = {
        'title': title,
        'core_id': 1,
        'status': 2,
        'templates_users_extractors': [
            {'flatten_array_cursor': 'inbounds.*.clients', 'extractor_script': 'return []', 'libs': None},
        ],
    }
    async with db_pool.acquire() as db_conn:
        try:
            await insert_proto_templates(db_conn, [template_v1])
            tpl_id = await db_conn.fetchval('SELECT id FROM proto_templates WHERE title = $1', title)
            cursors_v1 = {
                r['flatten_array_cursor']
                for r in await db_conn.fetch(
                    'SELECT flatten_array_cursor FROM templates_users_extractors WHERE tmp_id = $1', tpl_id
                )
            }
            assert cursors_v1 == {'inbounds.*.clients', 'obsolete.cursor'}

            await insert_proto_templates(db_conn, [template_v2])
            rows_v2 = await db_conn.fetch(
                'SELECT flatten_array_cursor, extractor_script FROM templates_users_extractors WHERE tmp_id = $1',
                tpl_id,
            )
            assert [(r['flatten_array_cursor'], r['extractor_script']) for r in rows_v2] == [
                ('inbounds.*.clients', 'return []')
            ]
        finally:
            await db_conn.execute('DELETE FROM proto_templates WHERE title = $1', title)
