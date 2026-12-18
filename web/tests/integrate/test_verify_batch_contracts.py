import socket
import subprocess
import sys

import pytest

from template_runner import TemplateClient, TemplateError
from template_runner.runtime.execution import execute
from template_runner.server import TemplateServer
from web.db.seed_data import load_seed_data
from web.db.verify_batch_contracts import (
    _main,
    check_extractor_source,
    check_prepare_sub_source,
    check_template_contracts,
    verify_batch_template_contracts,
)


@pytest.mark.asyncio
async def test_verify_batch_contracts_passes_on_seeded_templates(db_pool, db_seed):
    """Все 63 эталонных шаблона и 97 экстракторов в БД проходят проверку пакетного контракта."""
    async with db_pool.acquire() as conn:
        report = await check_template_contracts(conn)
        assert report.violations == []
        await verify_batch_template_contracts(conn)


@pytest.mark.asyncio
async def test_pre_seed_check_skips_only_sources_that_seed_overwrites(db_pool, db_seed):
    seed_templates = load_seed_data()["proto_templates"]
    title = seed_templates[0]["title"]
    cursor = seed_templates[0]["templates_users_extractors"][0]["flatten_array_cursor"]
    async with db_pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            template_id = await conn.fetchval(
                "UPDATE proto_templates SET sub_prepare_script = 'invalid syntax!' WHERE title = $1 RETURNING id",
                title,
            )
            await conn.execute(
                "UPDATE templates_users_extractors SET extractor_script = 'invalid syntax!' "
                "WHERE tmp_id = $1 AND flatten_array_cursor = $2",
                template_id,
                cursor,
            )
            retained_id = await conn.fetchval(
                "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) "
                "VALUES ($1, 'custom_users', 'invalid syntax!') RETURNING id",
                template_id,
            )
            report = await check_template_contracts(conn, seed_templates=seed_templates)
            assert [(item.table, item.record_id) for item in report.violations] == [
                ("templates_users_extractors", retained_id)
            ]
            report = await check_template_contracts(conn)
            assert len(report.violations) == 3
        finally:
            await transaction.rollback()


def test_check_prepare_sub_rejects_legacy_four_args_with_defaults():
    """Старый prepare_sub с 4 параметрами, где 3 имеют значения по умолчанию, отклоняется статически."""
    legacy_defaults = (
        "def prepare_sub(user_obj, config_link='', n_address='', n_title=''):\n"
        "    res = {'config_link': {'default': config_link}}\n"
        "    return res\n"
    )
    reason = check_prepare_sub_source(legacy_defaults)
    assert reason is not None


@pytest.mark.asyncio
async def test_verify_batch_contracts_ipc_catches_non_list_runtime_return(db_pool, db_seed, template_runner_socket):
    """IPC-проверка выявляет prepare_sub(rows), возвращающий словарь через переменную, а без IPC помечает как static-only."""
    async with db_pool.acquire() as conn:
        tmp_id = await conn.fetchval(
            """
            INSERT INTO proto_templates (
                title, url_tmp, status, is_accepted, sub_prepare_script,
                required_user_data_obj, constant_user_data_obj, probe_data
            )
            VALUES ($1, $2, 1, true, $3, '{}'::jsonb, '{}'::jsonb, $4::jsonb)
            RETURNING id
            """,
            "test-custom-dict-var-prepare",
            "vless://{{node___address}}#{{node___title}}",
            "def prepare_sub(rows):\n    res = {'config_link': {'default': 'vless://x'}}\n    return res\n",
            {"constant_node_data_obj": {}, "config_link": "vless://u@vpn.example.test:443#Test"},
        )
        runner = TemplateClient(template_runner_socket)
        try:
            # Без IPC статическая проверка не подтверждает форму возвращаемой переменной и явно возвращает шаблон в списке.
            static_only = await verify_batch_template_contracts(conn, seed_templates=[])
            assert "test-custom-dict-var-prepare" in static_only

            # Через IPC динамический пакетный вызов сразу выявляет invalid_batch_result.
            report = await check_template_contracts(conn, runner=runner)
            assert len(report.violations) == 1
            assert report.violations[0].template_title == "test-custom-dict-var-prepare"
            assert "invalid_batch_result" in report.violations[0].reason
            assert report.verified_count > 0
        finally:
            await runner.aclose()
            await conn.execute("DELETE FROM proto_templates WHERE id = $1", tmp_id)


@pytest.mark.asyncio
async def test_verify_batch_contracts_reports_legacy_custom_templates_and_extractors(db_pool, db_seed):
    """Пользовательские шаблоны со старыми prepare_sub(4 args) и transform(user_obj) выявляются до обновления."""
    async with db_pool.acquire() as conn:
        tmp_id = await conn.fetchval(
            """
            INSERT INTO proto_templates (
                title, url_tmp, status, is_accepted, sub_prepare_script,
                required_user_data_obj, constant_user_data_obj
            )
            VALUES ($1, $2, 1, true, $3, '{}'::jsonb, '{}'::jsonb)
            RETURNING id
            """,
            "test-custom-legacy-template",
            "vless://{{node___address}}#{{node___title}}",
            "def prepare_sub(user_obj, config_link, n_address, n_title):\n    return {'config_link': {'default': config_link}}\n",
        )
        try:
            await conn.execute(
                """
                INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script)
                VALUES ($1, $2, $3), ($1, $4, $5)
                """,
                tmp_id,
                "inbounds___0___settings___clients",
                "def transform(user_obj):\n    return {'id': user_obj['user_uuid']}\n",
                "inbounds___1___settings___clients",
                "def transform(users):\n    return {'static': 1}\n",
            )

            report = await check_template_contracts(conn)
            assert len(report.violations) == 3
            assert {v.table for v in report.violations} == {"proto_templates", "templates_users_extractors"}

            with pytest.raises(RuntimeError) as exc_info:
                await verify_batch_template_contracts(conn)
            message = str(exc_info.value)
            assert "test-custom-legacy-template" in message
            assert "inbounds___0___settings___clients" in message
            assert "inbounds___1___settings___clients" in message
        finally:
            await conn.execute("DELETE FROM proto_templates WHERE id = $1", tmp_id)


def test_seed_data_imports_without_template_runner():
    """Статический сид и verify_batch_contracts не должны требовать установленный template_runner при импорте."""
    code = """
import sys

class _BlockTemplateRunner:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "template_runner" or fullname.startswith("template_runner."):
            raise ModuleNotFoundError("blocked template_runner")
        return None

sys.meta_path.insert(0, _BlockTemplateRunner())
import web.db.seed_data  # noqa: F401
import web.db.verify_batch_contracts  # noqa: F401
"""
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_static_checks_reject_required_kwonly_parameters():
    """Статические проверки отклоняют обязательные keyword-only и лишние позиционные параметры."""
    assert check_extractor_source("def transform(users, *, formatting):\n    return list(users)\n") is not None
    assert check_prepare_sub_source("def prepare_sub(rows, *, mode):\n    return list(rows)\n") is not None
    assert check_extractor_source("def transform(users, fallback=None):\n    return list(users)\n") is not None
    assert check_extractor_source("def transform(users, fallback=None, *args):\n    return list(users)\n") is not None
    assert check_extractor_source("def transform(users, *, formatting='json'):\n    return list(users)\n") is None
    assert check_prepare_sub_source("def prepare_sub(rows, *, mode='default'):\n    return list(rows)\n") is None


@pytest.mark.asyncio
async def test_verify_batch_contracts_cli_does_not_report_success_on_stale_socket(db_seed, tmp_path, capsys):
    """Протухший файл сокета (unavailable) не должен давать код 0 и рапорт об успешной IPC-проверке."""
    stale_sock = tmp_path / "stale.sock"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(str(stale_sock))
        sock.listen(1)
    finally:
        sock.close()
    assert stale_sock.is_socket()

    exit_code = await _main(str(stale_sock))
    output = capsys.readouterr().out

    assert exit_code != 0
    assert "прошли статическую и IPC-проверку" not in output
    assert "unavailable" in output


@pytest.mark.asyncio
async def test_verify_batch_contracts_cli_reports_unverified_on_dependency_denied_and_timeout(
    db_pool, db_seed, tmp_path, capsys
):
    """Скрипты, не подтверждённые из-за dependency_denied или timeout, отделяются от проверенных и не дают код 0."""
    sock_path = tmp_path / "restricted.sock"
    server = TemplateServer(workers=1, queue_limit=4, permitted=frozenset(), max_deadline=2)
    listener = await server.start(sock_path)
    async with db_pool.acquire() as conn:
        tmp_id = await conn.fetchval(
            """
            INSERT INTO proto_templates (
                title, url_tmp, status, is_accepted, sub_prepare_script, sub_required_libs,
                required_user_data_obj, constant_user_data_obj
            )
            VALUES ($1, $2, 1, true, $3, $4, '{}'::jsonb, '{}'::jsonb)
            RETURNING id
            """,
            "test-unverified-dep-denied",
            "vless://{{node___address}}#{{node___title}}",
            "def prepare_sub(rows):\n    return [{'config_link': {'default': r['config_link']}} for r in rows]\n",
            "yaml",
        )
    try:
        exit_code = await _main(str(sock_path))
        output = capsys.readouterr().out

        assert exit_code != 0
        assert "прошли статическую и IPC-проверку" not in output
        assert "dependency_denied" in output
        assert "test-unverified-dep-denied" in output
    finally:
        listener.close()
        await server.aclose()
        await listener.wait_closed()
        async with db_pool.acquire() as conn:
            await conn.execute("DELETE FROM proto_templates WHERE id = $1", tmp_id)


_NESTED_SCOPE_SOURCES_ACCEPTED = (
    "def prepare_sub(rows):\n"
    "    def one(rows):\n"
    "        return {'config_link': {'default': rows['config_link']}}\n"
    "    return [one(row) for row in rows]\n",
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        rows = item\n"
    "        return {'conf': rows['config_link']}\n"
    "    return [one(row) for row in rows]\n",
    "def prepare_sub(rows):\n"
    "    pick = lambda rows: rows.get('config_link')\n"
    "    return [{'conf': pick(rows)} for rows in list(rows)]\n",
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        match item:\n"
    "            case {'data': rows}:\n"
    "                return {'conf': rows.get('config_link')}\n"
    "        return None\n"
    "    return [one({'data': row}) for row in rows]\n",
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        match item:\n"
    "            case {'kind': 'ok', **rows}:\n"
    "                return {'conf': rows.get('config_link')}\n"
    "        return None\n"
    "    return [one({'kind': 'ok', **row}) for row in rows]\n",
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        match item:\n"
    "            case [first, *rows]:\n"
    "                if isinstance(rows, dict):\n"
    "                    return {'conf': rows.get('config_link')}\n"
    "                return {'conf': first['config_link']}\n"
    "        return None\n"
    "    return [one([row, 1]) for row in rows]\n",
    "def prepare_sub(rows):\n"
    "    out = []\n"
    "    for rows in rows:\n"
    "        out.append({'conf': rows['config_link']})\n"
    "    return out\n",
    "def prepare_sub(rows):\n"
    "    return {'conf': 'stale'}\n"
    "def prepare_sub(rows):\n"
    "    return [{'conf': row['config_link']} for row in rows]\n",
)
_NESTED_SCOPE_SOURCES_REJECTED = (
    "def prepare_sub(rows):\n    def link():\n        return rows['config_link']\n    return [link()]\n",
    "def prepare_sub(rows):\n    def helper():\n        return [1]\n    return {'conf': 'x'}\n",
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        nonlocal rows\n"
    "        match item:\n"
    "            case {'data': rows}:\n"
    "                return {'conf': rows.get('config_link')}\n"
    "        return None\n"
    "    return [one({'data': row}) for row in rows]\n",
    "def prepare_sub(rows):\n    pass\n",
    "def prepare_sub(rows):\n    return\n",
    "def prepare_sub(rows):\n    def helper():\n        return [1]\n    pass\n",
    "def prepare_sub(rows):\n    for row in rows:\n        yield row\n",
    "def prepare_sub(rows):\n    return ({},)\n",
    "def prepare_sub(rows):\n    return (row for row in rows)\n",
    "def prepare_sub(rows):\n    return list(rows)\ndef prepare_sub(rows):\n    return {}\n",
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source", "accepted"),
    [(source, True) for source in _NESTED_SCOPE_SOURCES_ACCEPTED]
    + [(source, False) for source in _NESTED_SCOPE_SOURCES_REJECTED],
)
async def test_static_checks_resolve_nested_scopes_same_as_runner(source, accepted):
    """Сид и validate='static' одинаково относят имя к параметру своей области видимости."""
    assert (check_prepare_sub_source(source) is None) is accepted
    assert (check_extractor_source(source.replace("prepare_sub", "transform")) is None) is accepted
    try:
        await execute(source, "prepare_sub", [], batch=True, validate="static", libraries=None, permitted=frozenset())
    except TemplateError as error:
        assert not accepted
        assert error.code == "invalid_batch_result"
    else:
        assert accepted


async def _insert_custom_prepare_template(conn, title: str, script: str, *, probe_data: dict | None = None) -> int:
    return await conn.fetchval(
        """
        INSERT INTO proto_templates (
            title, url_tmp, status, is_accepted, sub_prepare_script,
            required_user_data_obj, constant_user_data_obj, probe_data
        )
        VALUES ($1, 'vless://{{node___address}}#{{node___title}}', 1, true, $2, '{}'::jsonb, '{}'::jsonb, $3::jsonb)
        RETURNING id
        """,
        title,
        script,
        probe_data or {},
    )


@pytest.mark.asyncio
async def test_check_template_contracts_validates_prepare_sub_items(db_pool, db_seed, template_runner_socket):
    """Элементы результата по probe_data проходят PreparedLocation; шаблон без локаций и без probe_data попадает в missing_probe_data."""
    runner = TemplateClient(template_runner_socket)
    sample_probe = {"constant_node_data_obj": {}, "config_link": "vless://u@vpn.example.test:443#Test"}
    async with db_pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            strings_id = await _insert_custom_prepare_template(
                conn,
                "test-strings-prepare",
                "def prepare_sub(rows):\n    return [row['config_link'] for row in rows]\n",
                probe_data=sample_probe,
            )
            none_with_probe_id = await _insert_custom_prepare_template(
                conn,
                "test-none-with-probe-prepare",
                "def prepare_sub(rows):\n    return [None for row in rows]\n",
                probe_data=sample_probe,
            )
            no_probe_id = await _insert_custom_prepare_template(
                conn,
                "test-no-probe-prepare",
                "def prepare_sub(rows):\n    return [{'config_link': {'default': row['config_link']}} for row in rows]\n",
            )
            valid_id = await _insert_custom_prepare_template(
                conn,
                "test-valid-prepare",
                (
                    "def prepare_sub(rows):\n"
                    "    return [\n"
                    "        None if r['user_obj']['user_sub_id'] == '1' else {'config_link': {'default': r['config_link']}}\n"
                    "        for r in rows\n"
                    "    ]\n"
                ),
                probe_data=sample_probe,
            )
            report = await check_template_contracts(conn, runner=runner)
        finally:
            await transaction.rollback()
            await runner.aclose()

    custom_ids = {strings_id, none_with_probe_id, no_probe_id, valid_id}
    violations = [item for item in report.violations if item.record_id in custom_ids]
    unverified = [item for item in report.unverified if item.record_id in custom_ids]
    missing_data = [item for item in report.missing_probe_data if item.record_id in custom_ids]
    assert {item.record_id for item in violations} == {strings_id, none_with_probe_id}
    assert any(item.record_id == strings_id and "PreparedLocation" in item.reason for item in violations)
    assert any(item.record_id == none_with_probe_id and "probe_data" in item.reason for item in violations)
    assert unverified == []
    assert [item.record_id for item in missing_data] == [no_probe_id]
    assert "probe_data" in missing_data[0].reason


@pytest.mark.asyncio
async def test_check_template_contracts_uses_saved_locations_for_amneziawg_and_custom(
    db_pool, db_seed, template_runner_socket
):
    """Зарегистрированные локации проверяются на сохранённых config_link и константах нод, а не на синтетической VLESS-ссылке."""
    import base64

    runner = TemplateClient(template_runner_socket)
    awg_link = (
        "awg://{user_private_key}@{n_address}:51820?"
        "public_key={server_public_key}&local_address={user_ip}"
        "&jc=4&jmin=40&jmax=90&s1=25&s2=55&h1=101&h2=202&h3=303&h4=404"
        "&reserved={reserved_bytes}&preshared_key={preshared_key}#{n_title}"
    )
    awg_constants = {
        "node_public_key": base64.b64encode(bytes(range(32))).decode("ascii"),
        "node_hash_salt": "awg-salt",
        "node_psk_salt": "awg-psk",
        "node_ipv4_subnet": "172.31.0.0/16",
    }
    async with db_pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            awg_id = await conn.fetchval("SELECT id FROM proto_templates WHERE title = 'amneziawg-awg-ipv4'")
            assert awg_id is not None
            node_id = await conn.fetchval(
                """
                INSERT INTO nodes (title, ip, private_ip, api_port, is_active)
                VALUES ('test-awg-phys-node', '203.0.113.10', '10.0.0.55', 8100, true)
                RETURNING id
                """
            )
            await conn.execute(
                """
                INSERT INTO nodes_protocols (
                    tmp_id, node_id, title, config_path, config_link, reg_status,
                    sub_node_address, constant_node_data_obj
                )
                VALUES ($1, $2, 'Амстердам AWG', '/etc/amnezia/awg0.conf', $3, 2, 'awg.example.test', $4::jsonb)
                """,
                awg_id,
                node_id,
                awg_link,
                awg_constants,
            )

            # Пользовательский шаблон с зарегистрированной локацией, проверяющий реальные поля локации и константы ноды.
            custom_ok_id = await _insert_custom_prepare_template(
                conn,
                "test-saved-loc-ok",
                (
                    "def prepare_sub(rows):\n"
                    "    for row in rows:\n"
                    "        if row['config_link'] != 'wg://node?peer=' + row['user_obj']['peer']:\n"
                    "            return [None for _ in rows]\n"
                    "        if row['n_address'] != 'custom.example.test' or row['n_title'] != '%D0%9D%D0%BE%D0%B4%D0%B0%201':\n"
                    "            return [None for _ in rows]\n"
                    "    return [{'conf': 'ok'} for _ in rows]\n"
                ),
            )
            await conn.execute(
                """
                INSERT INTO nodes_protocols (
                    tmp_id, node_id, title, config_path, config_link, reg_status,
                    sub_node_address, constant_node_data_obj
                )
                VALUES ($1, $2, 'Нода 1', '/etc/custom.conf', 'wg://node?peer=srv', 2, 'custom.example.test', '{"peer": "srv"}'::jsonb)
                """,
                custom_ok_id,
                node_id,
            )

            # Зарегистрированная локация, для которой prepare_sub возвращает None во всех пробах -> нарушение контракта.
            custom_none_id = await _insert_custom_prepare_template(
                conn,
                "test-saved-loc-none",
                "def prepare_sub(rows):\n    return [None for _ in rows]\n",
            )
            await conn.execute(
                """
                INSERT INTO nodes_protocols (
                    tmp_id, node_id, title, config_path, config_link, reg_status,
                    sub_node_address, constant_node_data_obj
                )
                VALUES ($1, $2, 'Сломанная локация', '/etc/broken.conf', 'vless://u@h:443', 2, 'broken.example.test', '{}'::jsonb)
                """,
                custom_none_id,
                node_id,
            )

            report = await check_template_contracts(conn, runner=runner)
        finally:
            await transaction.rollback()
            await runner.aclose()

    assert report.unverified == []
    assert [item.record_id for item in report.violations] == [custom_none_id]
    assert "Сломанная локация" in report.violations[0].reason
    assert report.missing_probe_data == []


@pytest.mark.asyncio
async def test_verify_batch_contracts_cli_exits_zero_on_seeded_db_with_working_ipc(
    db_pool, db_seed, template_runner_socket, capsys
):
    """Все 63 системных шаблона с probe_data проходят IPC-проверку с 0 нарушений и 0 missing_probe_data."""
    runner = TemplateClient(template_runner_socket)
    try:
        async with db_pool.acquire() as conn:
            report = await check_template_contracts(conn, runner=runner)
    finally:
        await runner.aclose()

    assert report.violations == []
    assert report.unverified == []
    assert report.missing_probe_data == []
    assert report.verified_count == 160

    exit_code = await _main(str(template_runner_socket))
    output = capsys.readouterr().out

    assert exit_code == 0, output
    assert "Проверка пакетного контракта завершена" in output
    assert "Проверено: 160" in output
    assert "Без подходящих сохранённых данных локаций" not in output


@pytest.mark.asyncio
async def test_verify_batch_contracts_cli_rejects_prepare_sub_returning_strings(
    db_pool, db_seed, template_runner_socket, capsys
):
    async with db_pool.acquire() as conn:
        tmp_id = await _insert_custom_prepare_template(
            conn,
            "test-cli-strings-prepare",
            "def prepare_sub(rows):\n    return [row['config_link'] for row in rows]\n",
            probe_data={"constant_node_data_obj": {}, "config_link": "vless://u@vpn.example.test:443#Test"},
        )
    try:
        exit_code = await _main(str(template_runner_socket))
        output = capsys.readouterr().out
    finally:
        async with db_pool.acquire() as conn:
            await conn.execute("DELETE FROM proto_templates WHERE id = $1", tmp_id)

    assert exit_code == 1
    assert "test-cli-strings-prepare" in output
    assert "Проверка пакетного контракта завершена" not in output


def test_static_checks_reject_compile_time_syntax_errors():
    """Статические проверки сида компилируют AST и отклоняют ошибки вроде break вне цикла."""
    bad_break = "def transform(users):\n    break\n    return list(users)\n"
    assert check_extractor_source(bad_break) is not None
    assert check_prepare_sub_source(bad_break.replace("transform", "prepare_sub")) is not None


@pytest.mark.asyncio
async def test_check_template_contracts_checks_extractors_on_all_registered_node_constants_and_rejects_null_user_data(
    db_pool, db_seed, template_runner_socket
):
    """CLI проверяет экстракторы по всем уникальным реальным наборам констант без синтетики и сохраняет NULL как sub."""
    runner = TemplateClient(template_runner_socket)
    async with db_pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            node_id = await conn.fetchval(
                """
                INSERT INTO nodes (title, ip, private_ip, api_port, is_active)
                VALUES ('test-cli-ext-node', '203.0.113.20', '10.0.0.66', 8100, true)
                RETURNING id
                """
            )
            # 1. Шаблон с двумя зарегистрированными нодами: у первой есть node_method, у второй — нет.
            tmp_ext_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-real-node-ext",
                "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n",
            )
            await conn.execute(
                """
                INSERT INTO nodes_protocols (
                    tmp_id, node_id, title, config_path, config_link, reg_status,
                    sub_node_address, constant_node_data_obj
                )
                VALUES
                    ($1, $2, 'Node With Method', '/etc/m1.json', 'vless://u@h:443', 2, 'm1.example.test', '{"node_method": "aes"}'::jsonb),
                    ($1, $2, 'Node Without Method', '/etc/m2.json', 'vless://u@h:443', 2, 'm2.example.test', '{}'::jsonb)
                """,
                tmp_ext_id,
                node_id,
            )
            ext_id = await conn.fetchval(
                """
                INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script)
                VALUES ($1, 'clients', $2)
                RETURNING id
                """,
                tmp_ext_id,
                "def transform(users):\n    return [{'m': u['node_method']} for u in users]\n",
            )

            # 2. Шаблон с зарегистрированной локацией и дефолтным required_user_data_obj = '{}' (как сразу после create).
            tmp_default_req_id = await conn.fetchval(
                """
                INSERT INTO proto_templates (title, url_tmp, status, is_accepted, sub_prepare_script)
                VALUES ('test-cli-default-required', 'vless://{{node___address}}#{{node___title}}', 1, true, $1)
                RETURNING id
                """,
                "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n",
            )
            await conn.execute(
                """
                INSERT INTO nodes_protocols (
                    tmp_id, node_id, title, config_path, config_link, reg_status,
                    sub_node_address
                )
                VALUES ($1, $2, 'Default Req Loc', '/etc/n1.json', 'vless://u@h:443', 2, 'n1.example.test')
                """,
                tmp_default_req_id,
                node_id,
            )

            # 3. Шаблон с дефолтными пустыми константами constant_user_data_obj / constant_node_data_obj:
            #    исправный экстрактор должен пройти без violations, а экстрактор, падающий на [], — попасть в violations.
            tmp_null_consts_id = await conn.fetchval(
                """
                INSERT INTO proto_templates (
                    title, url_tmp, status, is_accepted, required_user_data_obj
                )
                VALUES (
                    'test-cli-arq-default-consts', 'vless://{{node___address}}#{{node___title}}', 1, true,
                    '{"user_uuid": "{USER_UUID}", "user_sub_id": "{USER_SUB_ID}"}'::jsonb
                )
                RETURNING id
                """
            )
            await conn.execute(
                """
                INSERT INTO nodes_protocols (
                    tmp_id, node_id, title, config_path, config_link, reg_status,
                    sub_node_address
                )
                VALUES ($1, $2, 'Default Const Node', '/etc/nc1.json', NULL, 2, 'nc1.example.test')
                """,
                tmp_null_consts_id,
                node_id,
            )
            ok_null_ext_id = await conn.fetchval(
                """
                INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script)
                VALUES ($1, 'clients_ok', $2)
                RETURNING id
                """,
                tmp_null_consts_id,
                "def transform(users):\n    return [{'id': u['user_uuid']} for u in users]\n",
            )
            bad_empty_ext_id = await conn.fetchval(
                """
                INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script)
                VALUES ($1, 'clients_empty_fail', $2)
                RETURNING id
                """,
                tmp_null_consts_id,
                "def transform(users):\n    _ = users[0]\n    return [{'id': u['user_uuid']} for u in users]\n",
            )

            # 4. Шаблон без нод с экстрактором, кидающим KeyError на пустой пачке [] -> violations (не missing_probe_data).
            tmp_no_nodes_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-empty-keyerror-no-nodes",
                "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n",
            )
            empty_keyerr_ext_id = await conn.fetchval(
                """
                INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script)
                VALUES ($1, 'clients_keyerr', $2)
                RETURNING id
                """,
                tmp_no_nodes_id,
                "def transform(users):\n    if not users:\n        raise KeyError('k')\n    return [{'id': u['user_uuid']} for u in users]\n",
            )

            # 5. Зарегистрированная локация с config_link IS NULL и prepare_sub, падающим на None -> violations.
            tmp_null_link_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-null-config-link",
                "def prepare_sub(rows):\n    return [{'conf': r['config_link'].strip()} for r in rows]\n",
            )
            await conn.execute(
                """
                INSERT INTO nodes_protocols (
                    tmp_id, node_id, title, config_path, config_link, reg_status,
                    sub_node_address, constant_node_data_obj
                )
                VALUES ($1, $2, 'Null Link Loc', '/etc/nl1.json', NULL, 2, 'nl1.example.test', '{}'::jsonb)
                """,
                tmp_null_link_id,
                node_id,
            )

            # 6. Сохранённые пробельные sub_prepare_script и extractor_script не пропускаются фильтром -> violations.
            tmp_ws_id = await _insert_custom_prepare_template(conn, "test-cli-whitespace-scripts", "   ")
            ws_ext_id = await conn.fetchval(
                """
                INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script)
                VALUES ($1, 'clients_ws', '   ')
                RETURNING id
                """,
                tmp_ws_id,
            )

            # 7. Проба prepare_sub по probe_data вызывает скрипт отдельно для каждого подписчика (1 строка).
            tmp_single_sub_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-single-sub-per-call",
                (
                    "def prepare_sub(rows):\n"
                    "    if len(rows) != 1 or len({r['user_obj']['user_uuid'] for r in rows}) != 1:\n"
                    "        raise ValueError('bad batch shape')\n"
                    "    return [{'conf': rows[0]['user_obj']['user_uuid']}]\n"
                ),
                probe_data={"constant_node_data_obj": {}, "config_link": "vless://u@vpn.example.test:443#Test"},
            )

            report = await check_template_contracts(conn, runner=runner)
        finally:
            await transaction.rollback()
            await runner.aclose()

    ext_violations = [
        item for item in report.violations if item.table == "templates_users_extractors" and item.record_id == ext_id
    ]
    default_req_violations = [
        item for item in report.violations if item.table == "proto_templates" and item.record_id == tmp_default_req_id
    ]
    ok_null_ext_violations = [
        item
        for item in report.violations
        if item.table == "templates_users_extractors" and item.record_id == ok_null_ext_id
    ]
    bad_empty_ext_violations = [
        item
        for item in report.violations
        if item.table == "templates_users_extractors" and item.record_id == bad_empty_ext_id
    ]
    empty_keyerr_violations = [
        item
        for item in report.violations
        if item.table == "templates_users_extractors" and item.record_id == empty_keyerr_ext_id
    ]
    null_link_violations = [
        item for item in report.violations if item.table == "proto_templates" and item.record_id == tmp_null_link_id
    ]
    ws_prepare_violations = [
        item for item in report.violations if item.table == "proto_templates" and item.record_id == tmp_ws_id
    ]
    ws_ext_violations = [
        item for item in report.violations if item.table == "templates_users_extractors" and item.record_id == ws_ext_id
    ]
    single_sub_issues = [
        item
        for item in (*report.violations, *report.unverified, *report.missing_probe_data)
        if item.table == "proto_templates" and item.record_id == tmp_single_sub_id
    ]
    assert len(ext_violations) == 1
    assert "missing_input_key" in ext_violations[0].reason
    assert default_req_violations == []
    assert ok_null_ext_violations == []
    assert len(bad_empty_ext_violations) == 1
    assert len(empty_keyerr_violations) == 1
    assert len(null_link_violations) == 1
    assert len(ws_prepare_violations) == 1
    assert len(ws_ext_violations) == 1
    assert single_sub_issues == []


@pytest.mark.asyncio
async def test_seed_warning_keeps_custom_extractor_of_standard_template(db_pool, db_seed):
    """Предупреждение сида скрывает только заменённые исходники, а не все записи штатного шаблона."""
    seed_templates = load_seed_data()["proto_templates"]
    title = seed_templates[0]["title"]
    async with db_pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            template_id = await conn.fetchval("SELECT id FROM proto_templates WHERE title = $1", title)
            await conn.execute(
                "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) "
                "VALUES ($1, 'custom_users', $2)",
                template_id,
                "def transform(users):\n    return [user['user_uuid'] for user in users]\n",
            )
            static_only = await verify_batch_template_contracts(conn, seed_templates=seed_templates)
        finally:
            await transaction.rollback()

    assert static_only == [f"{title} [custom_users]"]


@pytest.mark.asyncio
async def test_check_template_contracts_groups_locations_by_plan_and_separates_runner_policies(
    db_pool, db_seed, tmp_path
):
    """CLI группирует локации по тарифам и разделяет политики исполнителей админки, sub и нод."""
    from template_runner.server import TemplateServer

    admin_sock = tmp_path / "admin.sock"
    sub_sock = tmp_path / "sub.sock"
    node_sock = tmp_path / "node.sock"
    # У админки есть и time (нет в штатном sub), и urllib (нет в штатной ноде).
    admin_srv = TemplateServer(
        workers=1, queue_limit=4, permitted=frozenset({"time", "urllib", "base64"}), max_deadline=3
    )
    sub_srv = TemplateServer(workers=1, queue_limit=4, permitted=frozenset({"urllib", "base64"}), max_deadline=3)
    node_srv = TemplateServer(workers=1, queue_limit=4, permitted=frozenset({"urllib", "time"}), max_deadline=3)
    admin_l = await admin_srv.start(admin_sock)
    sub_l = await sub_srv.start(sub_sock)
    node_l = await node_srv.start(node_sock)
    admin_client = TemplateClient(admin_sock)
    sub_client = TemplateClient(sub_sock)
    node_client = TemplateClient(node_sock)
    try:
        async with db_pool.acquire() as conn:
            transaction = conn.transaction()
            await transaction.start()
            try:
                node_id = await conn.fetchval(
                    "INSERT INTO nodes (title, ip, private_ip, api_port, is_active) "
                    "VALUES ('test-plan-node', '203.0.113.30', '10.0.0.77', 8100, true) RETURNING id"
                )
                plan_1 = await conn.fetchval(
                    "INSERT INTO sub_plans (title, description, position, is_active) VALUES ('P1', 'd', 1, true) RETURNING id"
                )
                plan_2 = await conn.fetchval(
                    "INSERT INTO sub_plans (title, description, position, is_active) VALUES ('P2', 'd', 2, true) RETURNING id"
                )
                # 1. Шаблон с 2 локациями в разных тарифах и скриптом rows[1].
                tmp_plans_id = await _insert_custom_prepare_template(
                    conn,
                    "test-cli-per-plan-batches",
                    "def prepare_sub(rows):\n    _ = rows[1]\n    return [{'conf': 'ok'} for _ in rows]\n",
                )
                v1 = await conn.fetchval(
                    "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, sub_node_address, constant_node_data_obj) "
                    "VALUES ($1, $2, 'L1', '/etc/1.json', 'vless://u@h:443', 2, 'h1.test', '{}'::jsonb) RETURNING id",
                    tmp_plans_id,
                    node_id,
                )
                v2 = await conn.fetchval(
                    "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, sub_node_address, constant_node_data_obj) "
                    "VALUES ($1, $2, 'L2', '/etc/2.json', 'vless://u@h:443', 2, 'h2.test', '{}'::jsonb) RETURNING id",
                    tmp_plans_id,
                    node_id,
                )
                await conn.execute(
                    "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($3, $4)",
                    plan_1,
                    v1,
                    plan_2,
                    v2,
                )

                # 2. prepare_sub с библиотекой time (есть у админки, нет у штатного sub).
                tmp_time_id = await conn.fetchval(
                    "INSERT INTO proto_templates (title, url_tmp, status, is_accepted, sub_prepare_script, sub_required_libs, required_user_data_obj, constant_user_data_obj) "
                    "VALUES ('test-cli-sub-time-lib', 'vless://{{node___address}}#{{node___title}}', 1, true, $1, 'time', '{}'::jsonb, '{}'::jsonb) RETURNING id",
                    "import time\ndef prepare_sub(rows):\n    return [{'conf': str(int(time.time()))} for _ in rows]\n",
                )
                # 3. Экстрактор с библиотекой urllib (есть у админки, нет у штатной ноды).
                ext_urllib_id = await conn.fetchval(
                    "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script, libs) "
                    "VALUES ($1, 'clients_urllib', $2, 'urllib') RETURNING id",
                    tmp_time_id,
                    "from urllib.parse import quote\ndef transform(users):\n    return [{'u': quote(u['user_uuid'])} for u in users]\n",
                )

                # Прогон через один админский сокет: rows[1] -> violations; time (prepare_sub) и urllib (extractor) -> unverified.
                report_admin_only = await check_template_contracts(conn, runner=admin_client)
                # Прогон через целевые сокеты sub (без time) и node (с urllib): time -> violations, urllib -> ok.
                report_dedicated = await check_template_contracts(conn, sub_runner=sub_client, node_runner=node_client)
            finally:
                await transaction.rollback()
    finally:
        for listener in (admin_l, sub_l, node_l):
            listener.close()
        await admin_client.aclose()
        await sub_client.aclose()
        await node_client.aclose()
        await admin_srv.aclose()
        await sub_srv.aclose()
        await node_srv.aclose()
        for listener in (admin_l, sub_l, node_l):
            await listener.wait_closed()

    assert any(v.record_id == tmp_plans_id and v.table == "proto_templates" for v in report_admin_only.violations)
    assert any(u.record_id == tmp_time_id and u.table == "proto_templates" for u in report_admin_only.unverified)
    assert any(
        u.record_id == ext_urllib_id and u.table == "templates_users_extractors" for u in report_admin_only.unverified
    )

    assert any(v.record_id == tmp_time_id and v.table == "proto_templates" for v in report_dedicated.violations)
    assert not any(
        item.record_id == ext_urllib_id and item.table == "templates_users_extractors"
        for item in (*report_dedicated.violations, *report_dedicated.unverified)
    )


@pytest.mark.asyncio
async def test_verify_batch_contracts_checks_single_user_hidden_peer_templates_seed_overrides_and_legacy_runner(
    db_pool, db_seed, template_runner_socket, tmp_path
):
    """CLI проверяет пачку из 1 пользователя, фильтры видимости/объединение шаблонов sub, будущий сид и check_ready()."""
    import asyncio

    from template_runner.core.protocol import read_frame, read_payload, write_frame

    runner = TemplateClient(template_runner_socket)
    seed_templates = load_seed_data()["proto_templates"]
    std_title = seed_templates[0]["title"]

    async with db_pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            node_id = await conn.fetchval(
                "INSERT INTO nodes (title, ip, private_ip, api_port, is_active) "
                "VALUES ('test-r11-node', '203.0.113.31', '10.0.0.78', 8100, true) RETURNING id"
            )
            plan_id = await conn.fetchval(
                "INSERT INTO sub_plans (title, description, position, is_active) VALUES ('PlanR11', 'd', 1, true) RETURNING id"
            )

            # 1. Экстрактор, падающий на пачке из 1 пользователя (users[1]).
            tmp_single_ext = await _insert_custom_prepare_template(
                conn, "test-cli-single-user-ext", "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n"
            )
            await conn.execute(
                "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, user_visible, sub_node_address, constant_node_data_obj) "
                "VALUES ($1, $2, 'SingleExtLoc', '/etc/s1.json', 'vless://u@h:443', 2, true, 's1.test', '{}'::jsonb)",
                tmp_single_ext,
                node_id,
            )
            single_ext_id = await conn.fetchval(
                "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) "
                "VALUES ($1, 'clients_single', $2) RETURNING id",
                tmp_single_ext,
                "def transform(users):\n    if not users:\n        return []\n    _ = users[1]\n    return [{'id': u['user_uuid']} for u in users]\n",
            )

            # 2. Видимая и скрытая локации одного шаблона в одном тарифе + скрипт rows[1].
            tmp_hidden_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-visible-plus-hidden",
                "def prepare_sub(rows):\n    _ = rows[1]\n    return [{'conf': 'ok'} for _ in rows]\n",
            )
            vh1 = await conn.fetchval(
                "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, user_visible, sub_node_address, constant_node_data_obj) "
                "VALUES ($1, $2, 'Vis1', '/etc/vh1.json', 'vless://u@h:443', 2, true, 'vh1.test', '{}'::jsonb) RETURNING id",
                tmp_hidden_id,
                node_id,
            )
            vh2 = await conn.fetchval(
                "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, user_visible, sub_node_address, constant_node_data_obj) "
                "VALUES ($1, $2, 'Hid2', '/etc/vh2.json', 'vless://u@h:443', 2, false, 'vh2.test', '{}'::jsonb) RETURNING id",
                tmp_hidden_id,
                node_id,
            )
            await conn.execute(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($1, $3)",
                plan_id,
                vh1,
                vh2,
            )

            # 3. Два шаблона с одинаковым (sub_prepare_script, sub_required_libs) в одном тарифе.
            merged_script = (
                "def prepare_sub(rows):\n"
                "    if len(rows) > 1:\n"
                "        raise ValueError('merged templates')\n"
                "    return [{'conf': 'ok'} for _ in rows]\n"
            )
            tmp_m1 = await _insert_custom_prepare_template(conn, "test-cli-merged-1", merged_script)
            tmp_m2 = await _insert_custom_prepare_template(conn, "test-cli-merged-2", merged_script)
            vm1 = await conn.fetchval(
                "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, user_visible, sub_node_address, constant_node_data_obj) "
                "VALUES ($1, $2, 'M1', '/etc/m1.json', 'vless://u@h:443', 2, true, 'm1.test', '{}'::jsonb) RETURNING id",
                tmp_m1,
                node_id,
            )
            vm2 = await conn.fetchval(
                "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, user_visible, sub_node_address, constant_node_data_obj) "
                "VALUES ($1, $2, 'M2', '/etc/m2.json', 'vless://u@h:443', 2, true, 'm2.test', '{}'::jsonb) RETURNING id",
                tmp_m2,
                node_id,
            )
            await conn.execute(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($1, $3)",
                plan_id,
                vm1,
                vm2,
            )

            # 4. Пользовательский экстрактор штатного шаблона зависит от добавленной владельцем constant_user_data_obj,
            #    которую входящий сид перезатрёт -> в --pre-seed обязан попасть в violations (missing_input_key).
            std_id = await conn.fetchval("SELECT id FROM proto_templates WHERE title = $1", std_title)
            await conn.execute(
                "UPDATE proto_templates SET constant_user_data_obj = constant_user_data_obj || '{\"owner_only_key\": \"v\"}'::jsonb WHERE id = $1",
                std_id,
            )
            await conn.execute(
                "INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, config_link, reg_status, user_visible, sub_node_address, constant_node_data_obj) "
                "VALUES ($1, $2, 'StdCustomLoc', '/etc/std.json', 'vless://u@h:443', 2, true, 'std.test', '{}'::jsonb)",
                std_id,
                node_id,
            )
            custom_std_ext_id = await conn.fetchval(
                "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) "
                "VALUES ($1, 'custom_owner_cursor', $2) RETURNING id",
                std_id,
                "def transform(users):\n    return [{'k': u['owner_only_key']} for u in users]\n",
            )

            report = await check_template_contracts(conn, runner=runner, seed_templates=seed_templates)
        finally:
            await transaction.rollback()
            await runner.aclose()

    assert any(v.record_id == single_ext_id and v.table == "templates_users_extractors" for v in report.violations)
    assert any(v.record_id == tmp_hidden_id and v.table == "proto_templates" for v in report.violations)
    assert any(v.record_id == tmp_m1 and v.table == "proto_templates" for v in report.violations)
    assert any(v.record_id == tmp_m2 and v.table == "proto_templates" for v in report.violations)
    assert any(
        v.record_id == custom_std_ext_id and v.table == "templates_users_extractors" and "missing_input_key" in v.reason
        for v in report.violations
    )

    # 5. Старый несовместимый IPC-исполнитель: _main вызывает check_ready() и возвращает код 2 (а не 1).
    legacy_sock = tmp_path / "legacy_sub.sock"

    async def handle_legacy(reader, writer):
        try:
            await read_frame(reader)
            await read_payload(reader)
            await write_frame(writer, {"error": "invalid_request"})
        except Exception:
            pass
        finally:
            writer.close()

    legacy_server = await asyncio.start_unix_server(handle_legacy, path=str(legacy_sock))
    try:
        exit_code = await _main(None, sub_socket_path=str(legacy_sock), pre_seed=True)
    finally:
        legacy_server.close()
        await legacy_server.wait_closed()
    assert exit_code == 2


@pytest.mark.asyncio
async def test_check_template_contracts_extractor_probe_data_and_missing_probe_data(
    db_pool, db_seed, template_runner_socket
):
    """Экстрактор без нод проверяется строго по probe_data (missing_input_key -> violations), а без probe_data -> missing_probe_data."""
    runner = TemplateClient(template_runner_socket)
    async with db_pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            # 1. Без нод и без probe_data -> missing_probe_data (не violations).
            tmp_empty_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-ext-no-probe",
                "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n",
            )
            ext_no_probe_id = await conn.fetchval(
                "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) "
                "VALUES ($1, 'clients_no_probe', $2) RETURNING id",
                tmp_empty_id,
                "def transform(users):\n    return [{'k': u['custom_node_k']} for u in users]\n",
            )

            # 2. С probe_data без нужного ключа -> violations (missing_input_key не глотается).
            tmp_bad_probe_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-ext-bad-probe",
                "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n",
                probe_data={"constant_node_data_obj": {}, "config_link": "vless://u@h:443"},
            )
            ext_bad_probe_id = await conn.fetchval(
                "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) "
                "VALUES ($1, 'clients_bad_probe', $2) RETURNING id",
                tmp_bad_probe_id,
                "def transform(users):\n    return [{'k': u['custom_node_k']} for u in users]\n",
            )

            # 3. С валидным probe_data -> verified (нет ни в violations, ни в missing_probe_data).
            tmp_ok_probe_id = await _insert_custom_prepare_template(
                conn,
                "test-cli-ext-ok-probe",
                "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n",
                probe_data={"constant_node_data_obj": {"custom_node_k": "ok"}, "config_link": "vless://u@h:443"},
            )
            ext_ok_probe_id = await conn.fetchval(
                "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) "
                "VALUES ($1, 'clients_ok_probe', $2) RETURNING id",
                tmp_ok_probe_id,
                "def transform(users):\n    return [{'k': u['custom_node_k']} for u in users]\n",
            )

            report = await check_template_contracts(conn, runner=runner)
        finally:
            await transaction.rollback()
            await runner.aclose()

    assert any(
        item.table == "templates_users_extractors" and item.record_id == ext_no_probe_id
        for item in report.missing_probe_data
    )
    assert any(
        item.table == "templates_users_extractors"
        and item.record_id == ext_bad_probe_id
        and "missing_input_key" in item.reason
        for item in report.violations
    )
    assert not any(
        item.table == "templates_users_extractors" and item.record_id == ext_ok_probe_id
        for item in (*report.violations, *report.unverified, *report.missing_probe_data)
    )
