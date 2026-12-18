import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from template_runner.client import TemplateClient
from template_runner.core.protocol import TemplateError, diagnose_json_error, encode
from template_runner.runtime.ast_validator import SecurityError
from template_runner.runtime.compiler import TemplateCompiler
from template_runner.runtime.execution import execute
from template_runner.server import TemplateServer

SEED_PATH = Path(__file__).resolve().parents[2] / "web" / "db" / "seed_data.json"
NODE_PERMITTED = frozenset(
    {"yaml", "secrets", "hashlib", "uuid", "base64", "ipaddress", "cryptography", "grpc", "xtlsapi", "google", "time"}
)


@pytest.fixture(scope="module")
def seed_templates():
    data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    return {row["title"]: row for row in data["proto_templates"]}


@asynccontextmanager
async def runtime(path: Path, *, permitted: frozenset[str] = frozenset(), workers: int = 2):
    server = TemplateServer(workers=workers, queue_limit=4, permitted=permitted, max_deadline=5)
    client = TemplateClient(path)
    listener = None
    try:
        listener = await server.start(path)
        yield server, client
    finally:
        if listener is not None:
            listener.close()
        await client.aclose()
        await server.aclose()
        if listener is not None:
            await listener.wait_closed()


# ========== Компилятор и AST-песочница ==========


def test_compiler_loads_declared_library():
    """Компилятор подключает объявленную шаблоном библиотеку."""
    script = """
from decimal import Decimal
def config2json(raw):
    return {"number": str(Decimal(raw))}
"""
    converter = TemplateCompiler.get_compiled_func(script, "config2json", "decimal")
    assert converter("1.20") == {"number": "1.20"}


def test_compiler_checks_syntax_before_import(monkeypatch):
    """Синтаксически битый скрипт отклоняется до импорта объявленных библиотек."""
    imported: list[str] = []
    monkeypatch.setattr("template_runner.runtime.compiler.importlib.import_module", imported.append)

    with pytest.raises(SyntaxError):
        TemplateCompiler.get_compiled_func("def config2json(", "config2json", "decimal")

    assert imported == []


@pytest.mark.parametrize(
    "script",
    [
        "def f(): return ().__class__.__bases__",
        "def f(): return __import__('os')",
        "def f(): return f.__globals__",
    ],
)
def test_ast_validator_blocks_sandbox_escapes(script):
    """AST-валидатор блокирует обращение к опасным dunder-атрибутам и именам."""
    with pytest.raises(SecurityError):
        TemplateCompiler._get_compiled_code(script)


def test_restricted_import_blocks_undeclared_module():
    """Скрипт не может импортировать модуль, не входящий в разрешённый список."""
    script = "import os\ndef f(): return os.getcwd()\n"
    with pytest.raises(ImportError, match="запрещен в песочнице"):
        TemplateCompiler.get_compiled_func(script, "f")


# ========== Контракт execution.py (единый батч без legacy-костылей) ==========


@pytest.mark.asyncio
async def test_batch_transform_and_prepare_sub_strict_contract():
    """Батчевые точки входа всегда получают список и возвращают список той же длины."""
    transform_src = "def transform(users):\n    return [{'id': u['id'], 'n': len(users)} for u in users]\n"
    res = await execute(
        transform_src, "transform", [[{"id": "a"}, {"id": "b"}]], batch=True, libraries=None, permitted=frozenset()
    )
    assert res == [{"id": "a", "n": 2}, {"id": "b", "n": 2}]

    wrong_len = "def transform(users):\n    return []\n"
    with pytest.raises(TemplateError, match="invalid_batch_result"):
        await execute(wrong_len, "transform", [[{"id": "a"}]], batch=True, libraries=None, permitted=frozenset())

    mutated = "def transform(users):\n    users.pop()\n    return users\n"
    with pytest.raises(TemplateError, match="invalid_batch_result"):
        await execute(
            mutated, "transform", [[{"id": "a"}, {"id": "b"}]], batch=True, libraries=None, permitted=frozenset()
        )

    with pytest.raises(TemplateError, match="invalid_batch"):
        await execute(transform_src, "config2json", [[]], batch=True, libraries=None, permitted=frozenset())


@pytest.mark.asyncio
async def test_validate_batch_transform_checks_signature_without_invoking_function(tmp_path):
    """validate=True проверяет сигнатуру transform без вызова функции и без мутации кешированной области."""
    stateful_first_user = """
calls = 0

def transform(users):
    global calls
    calls += 1
    first = users[0]
    return [{'id': u['id'], 'first': first['id'], 'calls': calls} for u in users]
"""
    assert (
        await execute(
            stateful_first_user,
            "transform",
            [],
            batch=True,
            validate=True,
            scope_id="node-1",
            libraries=None,
            permitted=frozenset(),
        )
        is None
    )
    res = await execute(
        stateful_first_user,
        "transform",
        [[{"id": "u1"}, {"id": "u2"}]],
        batch=True,
        scope_id="node-1",
        libraries=None,
        permitted=frozenset(),
    )
    assert res == [{"id": "u1", "first": "u1", "calls": 1}, {"id": "u2", "first": "u1", "calls": 1}]

    for bad_sig in (
        "async def transform(users):\n    return list(users)\n",
        "def transform():\n    return []\n",
        "def transform(users, extra):\n    return list(users)\n",
    ):
        with pytest.raises(TemplateError, match="invalid_signature"):
            await execute(bad_sig, "transform", [], batch=True, validate=True, libraries=None, permitted=frozenset())

    missing_key_src = "def transform(users):\n    return [u['secret_custom_key'] for u in users]\n"
    top_level_key_err = "BROKEN = {}['top_level']\ndef transform(users):\n    return list(users)\n"
    async with runtime(tmp_path / "missing_key.sock") as (_, client):
        with pytest.raises(TemplateError) as exc_info:
            await client.run(missing_key_src, "transform", [[{"id": "1"}]], batch=True, deadline_seconds=2)
        assert exc_info.value.code == "missing_input_key"
        assert "secret_custom_key" not in (exc_info.value.detail or "")

        # Ошибка инициализации верхнего уровня не должна маскироваться под missing_input_key.
        with pytest.raises(TemplateError) as init_exc:
            await client.run(top_level_key_err, "transform", [[{"id": "1"}]], batch=True, deadline_seconds=2)
        assert init_exc.value.code == "script_failed"

        # validate='static' проверяет AST и пакетный контракт без импорта node-only библиотек.
        assert (
            await client.run(
                "import grpc\ndef transform(users):\n    return [{'id': u['user_uuid']} for u in users]\n",
                "transform",
                [],
                batch=True,
                validate="static",
                deadline_seconds=2,
            )
            is None
        )
        with pytest.raises(TemplateError, match="invalid_batch_result"):
            await client.run(
                "def transform(user_obj):\n    return {'id': user_obj['user_uuid']}\n",
                "transform",
                [],
                batch=True,
                validate="static",
                deadline_seconds=2,
            )

        # Обязательные keyword-only параметры отклоняются и в validate='static', как и в runtime.
        for bad_kwonly in (
            "def transform(users, *, formatting):\n    return list(users)\n",
            "def prepare_sub(rows, *, mode):\n    return list(rows)\n",
        ):
            entrypoint = "prepare_sub" if "prepare_sub" in bad_kwonly else "transform"
            with pytest.raises(TemplateError, match="invalid_signature"):
                await client.run(
                    bad_kwonly,
                    entrypoint,
                    [],
                    batch=True,
                    validate="static",
                    deadline_seconds=2,
                )

        # Опциональный keyword-only параметр со значением по умолчанию совместим с пакетным вызовом.
        assert (
            await client.run(
                "def transform(users, *, formatting='json'):\n    return list(users)\n",
                "transform",
                [],
                batch=True,
                validate="static",
                deadline_seconds=2,
            )
            is None
        )


_NESTED_SCOPE_BATCH_SOURCES = (
    # Вложенная функция с собственным параметром rows вызывается для каждого элемента пакета.
    "def prepare_sub(rows):\n"
    "    def one(rows):\n"
    "        return {'config_link': {'default': rows['config_link']}}\n"
    "    return [one(row) for row in rows]\n",
    # Вложенная функция переопределяет rows локальной переменной.
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        rows = item\n"
    "        return {'conf': rows['config_link']}\n"
    "    return [one(row) for row in rows]\n",
    # Параметр lambda и цель генератора перекрывают внешнее имя.
    "def prepare_sub(rows):\n"
    "    pick = lambda rows: rows.get('config_link')\n"
    "    return [{'conf': pick(rows)} for rows in list(rows)]\n",
    # Имя rows захвачено шаблоном match (MatchAs) во вложенной функции.
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        match item:\n"
    "            case {'data': rows}:\n"
    "                return {'conf': rows.get('config_link')}\n"
    "        return None\n"
    "    return [one({'data': row}) for row in rows]\n",
    # Имя rows захвачено шаблоном match через явный as (MatchAs с подшаблоном).
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        match item:\n"
    "            case dict() as rows:\n"
    "                return {'conf': rows['config_link']}\n"
    "        return None\n"
    "    return [one(row) for row in rows]\n",
    # Имя rows захвачено остатком словаря match (MatchMapping.rest).
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        match item:\n"
    "            case {'kind': 'ok', **rows}:\n"
    "                return {'conf': rows.get('config_link')}\n"
    "        return None\n"
    "    return [one({'kind': 'ok', **row}) for row in rows]\n",
    # Имя rows захвачено звёздочкой match (MatchStar).
    "def prepare_sub(rows):\n"
    "    def one(item):\n"
    "        match item:\n"
    "            case [first, *rows]:\n"
    "                if isinstance(rows, dict):\n"
    "                    return {'conf': rows.get('config_link')}\n"
    "                return {'conf': first['config_link']}\n"
    "        return None\n"
    "    return [one([row, 1]) for row in rows]\n",
    # Переназначение параметра цикла (for rows in rows:) в собственной области функции.
    "def prepare_sub(rows):\n"
    "    out = []\n"
    "    for rows in rows:\n"
    "        out.append({'conf': rows['config_link']})\n"
    "    return out\n",
    # Второе определение точки входа переопределяет первое — Python вызывает последнее.
    "def prepare_sub(rows):\n"
    "    return {'conf': 'stale'}\n"
    "def prepare_sub(rows):\n"
    "    return [{'conf': row['config_link']} for row in rows]\n",
)


@pytest.mark.asyncio
@pytest.mark.parametrize("source", _NESTED_SCOPE_BATCH_SOURCES)
async def test_static_validation_resolves_nested_scopes_like_runtime(source):
    """validate='static' и validate=True не путают одноимённые/переназначенные имена с пакетным аргументом."""
    rows = [{"config_link": "vless://a"}, {"config_link": "vless://b"}]
    result = await execute(source, "prepare_sub", [rows], batch=True, libraries=None, permitted=frozenset())
    assert len(result) == 2
    assert (
        await execute(source, "prepare_sub", [], batch=True, validate="static", libraries=None, permitted=frozenset())
        is None
    )
    assert (
        await execute(
            source.replace("prepare_sub", "transform"),
            "transform",
            [],
            batch=True,
            validate=True,
            libraries=None,
            permitted=frozenset(),
        )
        is None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source",
    [
        # Замыкание без перекрытия обращается к внешнему пакетному аргументу как к словарю.
        "def prepare_sub(rows):\n    def link():\n        return rows['config_link']\n    return [link()]\n",
        # Список во вложенной функции не делает словарный возврат точки входа пакетным.
        "def prepare_sub(rows):\n    def helper():\n        return [1]\n    return {'conf': 'x'}\n",
        # nonlocal связывает захват match с внешним пакетным параметром, а не с локальной переменной.
        "def prepare_sub(rows):\n"
        "    def one(item):\n"
        "        nonlocal rows\n"
        "        match item:\n"
        "            case {'data': rows}:\n"
        "                return {'conf': rows.get('config_link')}\n"
        "        return None\n"
        "    return [one({'data': row}) for row in rows]\n",
        # Отсутствие return с результатом (неявный None или пустой return).
        "def prepare_sub(rows):\n    pass\n",
        "def prepare_sub(rows):\n    return\n",
        "def prepare_sub(rows):\n    def helper():\n        return [1]\n    pass\n",
        "def prepare_sub(rows):\n    for row in rows:\n        yield row\n",
        # Литералы кортежей и не-списочных генераторов не являются list.
        "def prepare_sub(rows):\n    return ({},)\n",
        "def prepare_sub(rows):\n    return (row for row in rows)\n",
        "def prepare_sub(rows):\n    return {i: row for i, row in enumerate(rows)}\n",
        "def prepare_sub(rows):\n    return {str(row) for row in rows}\n",
        # Дублирующее определение точки входа: второе (фактически вызываемое) нарушает контракт.
        "def prepare_sub(rows):\n    return list(rows)\ndef prepare_sub(rows):\n    return {}\n",
    ],
)
async def test_static_validation_still_rejects_outer_scope_legacy_contract(source):
    with pytest.raises(TemplateError, match="invalid_batch_result"):
        await execute(source, "prepare_sub", [], batch=True, validate="static", libraries=None, permitted=frozenset())
    transform_source = source.replace("prepare_sub", "transform")
    with pytest.raises(TemplateError, match="invalid_batch_result"):
        await execute(
            transform_source, "transform", [], batch=True, validate="static", libraries=None, permitted=frozenset()
        )
    # Инициализация ноды (validate=True) также не пропускает функции без возвращаемого списка.
    with pytest.raises(TemplateError, match="invalid_batch_result"):
        await execute(
            transform_source, "transform", [], batch=True, validate=True, libraries=None, permitted=frozenset()
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source", "accepted"),
    [
        ("def transform(users):\n    return list(users)\n", True),
        ("def transform(users=None):\n    return list(users or [])\n", True),
        ("def transform(*args):\n    return list(args[0])\n", True),
        ("def transform(users, *, fallback=None):\n    return list(users)\n", True),
        ("def transform(users, fallback=None):\n    return list(users)\n", False),
        ("def transform(users, fallback=None, *args):\n    return list(users)\n", False),
        ("def transform(user_obj, a='', b='', c=''):\n    return [user_obj]\n", False),
    ],
)
async def test_batch_signature_rule_matches_across_static_validate_and_runtime(source, accepted):
    """Статическая проверка, validate=True и рабочий batch-вызов применяют единое правило сигнатуры."""
    for entrypoint, script in (("transform", source), ("prepare_sub", source.replace("transform", "prepare_sub"))):
        for args, validate in (([], "static"), ([], True), ([[{"id": "1"}]], False)):
            if accepted:
                await execute(
                    script,
                    entrypoint,
                    args,
                    batch=True,
                    validate=validate,
                    libraries=None,
                    permitted=frozenset(),
                )
            else:
                with pytest.raises(TemplateError, match="invalid_signature"):
                    await execute(
                        script,
                        entrypoint,
                        args,
                        batch=True,
                        validate=validate,
                        libraries=None,
                        permitted=frozenset(),
                    )


@pytest.mark.asyncio
async def test_prepare_sub_near_orjson_depth_limit_replaces_only_deep_location(tmp_path):
    """P3: локация на грани глубины orjson (проходит encode(item), падает в обёртке) заменяется на None."""
    source = """
def prepare_sub(rows):
    out = []
    for row in rows:
        if row["n_title"] == "deep":
            nested = {}
            cur = nested
            for _ in range(252):
                nxt = {}
                cur["a"] = nxt
                cur = nxt
            out.append(nested)
        else:
            out.append({"config_link": {"default": "vless://" + row["n_title"]}})
    return out
"""
    rows = [
        {"user_obj": {}, "config_link": "", "n_address": "a", "n_title": "deep"},
        {"user_obj": {}, "config_link": "", "n_address": "b", "n_title": "ok"},
    ]
    async with runtime(tmp_path / "depth.sock") as (_, client):
        result = await client.run(source, "prepare_sub", [rows], batch=True, deadline_seconds=2)
    assert result == [None, {"config_link": {"default": "vless://ok"}}]


@pytest.mark.asyncio
async def test_template_declaring_dependency_does_not_grant_permission():
    """Объявление библиотеки в шаблоне не обходит белый список --allow исполнителя."""
    source = """
def config2json(raw):
    return str(decimal.Decimal(raw))
"""
    assert await execute(source, "config2json", ["42"], libraries="decimal", permitted=frozenset({"decimal"})) == "42"
    with pytest.raises(TemplateError, match="dependency_denied"):
        await execute(source, "config2json", ["42"], libraries="decimal", permitted=frozenset())


# ========== Диагностика JSON-контракта (без утечки значений) ==========


def test_encode_error_reports_path_and_type_without_values_or_arbitrary_keys():
    """При ошибке orjson.dumps в detail попадает только структурный путь и тип, без секретных ключей и значений."""
    secret_key = (999, "super-secret-pubkey-value")
    with pytest.raises(TemplateError) as exc_info:
        encode({"state": {"short_secret_tok": {secret_key: [1, 2]}}})
    err = exc_info.value
    assert err.code == "invalid_value"
    assert err.detail is not None
    assert "$.state.<key>" in err.detail
    assert "tuple" in err.detail
    assert "short_secret_tok" not in err.detail
    assert "super-secret-pubkey-value" not in err.detail


def test_encode_handles_cyclic_containers_without_recursion_error():
    """Циклические списки и словари возвращают TemplateError('invalid_value'), а не RecursionError."""
    cyclic_dict: dict = {}
    cyclic_dict["self"] = cyclic_dict
    with pytest.raises(TemplateError) as exc_dict:
        encode({"result": cyclic_dict})
    assert exc_dict.value.code == "invalid_value"
    assert exc_dict.value.detail is not None
    assert "циклическая ссылка" in exc_dict.value.detail

    cyclic_list: list = []
    cyclic_list.append(cyclic_list)
    with pytest.raises(TemplateError) as exc_list:
        encode({"result": cyclic_list})
    assert exc_list.value.code == "invalid_value"
    assert exc_list.value.detail is not None
    assert "циклическая ссылка" in exc_list.value.detail


def test_diagnose_json_error_detects_non_finite_float_and_int_overflow():
    assert "float" in (diagnose_json_error({"x": float("nan")}) or "")
    assert "64-битного" in (diagnose_json_error({"big": 1 << 70}) or "")
    assert diagnose_json_error({"ok": [1, "two", True, None, 3.5]}) is None


def test_diagnose_json_error_hides_custom_and_dynamic_type_names():
    """Имена пользовательских и динамических типов не попадают в диагностику IPC (только custom_object)."""
    secret_obj_cls = type("SecretPayload_UUID_1234", (), {})
    with pytest.raises(TemplateError) as exc_obj:
        encode({"result": secret_obj_cls()})
    assert exc_obj.value.code == "invalid_value"
    assert exc_obj.value.detail is not None
    assert "custom_object" in exc_obj.value.detail
    assert "SecretPayload_UUID_1234" not in exc_obj.value.detail

    secret_key_cls = type("SecretKeyType_5678", (tuple,), {})
    with pytest.raises(TemplateError) as exc_key:
        encode({"state": {secret_key_cls((1, "secret")): 1}})
    assert exc_key.value.code == "invalid_value"
    assert exc_key.value.detail is not None
    assert "custom_object" in exc_key.value.detail
    assert "SecretKeyType_5678" not in exc_key.value.detail

    secret_dict_cls = type("SecretCycleDict_9012", (dict,), {})
    cyclic = secret_dict_cls()
    cyclic["self"] = cyclic
    with pytest.raises(TemplateError) as exc_cycle:
        encode({"result": cyclic})
    assert exc_cycle.value.code == "invalid_value"
    assert exc_cycle.value.detail is not None
    assert "custom_object" in exc_cycle.value.detail
    assert "SecretCycleDict_9012" not in exc_cycle.value.detail


# ========== IPC: кеш исходников, таймаут, seccomp, изоляция пачек ==========


@pytest.mark.asyncio
async def test_socket_runs_batch_and_reuses_source(tmp_path):
    """Повторный вызов по сокету переиспользует кешированный исходник скрипта."""
    source = "def transform(users):\n    return [len(users)] * len(users)\n"
    async with runtime(tmp_path / "runner.sock") as (server, client):
        for users, expected in [([{}, {}], [2, 2]), ([{}, {}, {}], [3, 3, 3])]:
            assert await client.run(source, "transform", [users], batch=True, deadline_seconds=2) == expected
        assert list(server.sources.values()) == [source]


@pytest.mark.asyncio
async def test_socket_reports_configured_library_policy(tmp_path):
    async with runtime(tmp_path / "runner.sock", permitted=frozenset({"decimal"})) as (_, client):
        policy = await client.allowed_packages(deadline_seconds=2)
        assert "decimal" in policy
        assert "json" in policy
        assert "requests" not in policy


@pytest.mark.asyncio
async def test_client_check_ready_passes_on_new_runner_and_rejects_legacy_server(tmp_path):
    """Проверка готовности отличает новый пакетный template_runner от старого по-пользовательского сервера."""
    import subprocess
    import sys

    from template_runner.core.protocol import read_frame, read_payload, write_frame

    # 1. Новый исполнитель проходит проверку готовности и через API, и через CLI-команду для install.sh.
    new_sock = tmp_path / "new.sock"
    async with runtime(new_sock) as (_, client):
        packages = await client.check_ready(deadline_seconds=2)
        assert "json" in packages
        proc = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, "-m", "template_runner.client", "--check", str(new_sock)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr

    # 2. Старый сервер без операции allowed_packages (как node_client.template_runtime.server) отклоняется.
    legacy_no_policy_sock = tmp_path / "legacy_no_policy.sock"

    async def legacy_no_policy_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = await read_frame(reader)
            if not isinstance(request.get("script_id"), str):
                return
        finally:
            writer.close()
            await writer.wait_closed()

    legacy_srv = await asyncio.start_unix_server(legacy_no_policy_handler, path=legacy_no_policy_sock)
    try:
        legacy_client = TemplateClient(legacy_no_policy_sock)
        try:
            with pytest.raises(TemplateError, match="unavailable"):
                await legacy_client.check_ready(deadline_seconds=2)
        finally:
            await legacy_client.aclose()
    finally:
        legacy_srv.close()
        await legacy_srv.wait_closed()

    # 3. Сервер со старым по-пользовательским контрактом transform(user) возвращает [[1], [1]] вместо [2, 2] и отклоняется.
    legacy_per_user_sock = tmp_path / "legacy_per_user.sock"

    async def legacy_per_user_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                request = await read_frame(reader)
                await read_payload(reader)
                if request.get("operation") == "allowed_packages":
                    await write_frame(writer, {"result": ["json"]})
                else:
                    await write_frame(writer, {"result": [[1], [1]]})
        except (EOFError, OSError):
            pass
        finally:
            writer.close()
            await writer.wait_closed()

    per_user_srv = await asyncio.start_unix_server(legacy_per_user_handler, path=legacy_per_user_sock)
    try:
        per_user_client = TemplateClient(legacy_per_user_sock)
        try:
            with pytest.raises(TemplateError, match="invalid_batch_result"):
                await per_user_client.check_ready(deadline_seconds=2)
        finally:
            await per_user_client.aclose()
    finally:
        per_user_srv.close()
        await per_user_srv.wait_closed()

    # 4. Отсутствующий сокет отклоняется.
    missing_client = TemplateClient(tmp_path / "missing.sock")
    try:
        with pytest.raises(TemplateError, match="unavailable"):
            await missing_client.check_ready(deadline_seconds=2)
    finally:
        await missing_client.aclose()


@pytest.mark.asyncio
async def test_prepare_sub_unserializable_item_does_not_drop_neighbors(tmp_path):
    """P2: одна несериализуемая локация в пачке заменяется на None, соседние сохраняются."""
    source = """
def prepare_sub(rows):
    out = []
    for row in rows:
        if row["n_title"] == "broken":
            out.append({"bad": {1, 2, 3}})
        else:
            out.append({"config_link": {"default": "vless://" + row["n_title"]}})
    return out
"""
    rows = [
        {"user_obj": {}, "config_link": "", "n_address": "a", "n_title": "ok1"},
        {"user_obj": {}, "config_link": "", "n_address": "b", "n_title": "broken"},
        {"user_obj": {}, "config_link": "", "n_address": "c", "n_title": "ok2"},
    ]
    async with runtime(tmp_path / "runner.sock", permitted=NODE_PERMITTED) as (_, client):
        result = await client.run(source, "prepare_sub", [rows], batch=True, deadline_seconds=2)
    assert result == [
        {"config_link": {"default": "vless://ok1"}},
        None,
        {"config_link": {"default": "vless://ok2"}},
    ]


@pytest.mark.asyncio
async def test_prepare_sub_cyclic_item_replaces_only_broken_location(tmp_path):
    """Циклический объект в одной локации заменяется на None, не роняя всю пачку."""
    source = """
def prepare_sub(rows):
    out = []
    for row in rows:
        if row["n_title"] == "cyclic":
            bad = {}
            bad["loop"] = bad
            out.append(bad)
        else:
            out.append({"config_link": {"default": "vless://" + row["n_title"]}})
    return out
"""
    rows = [
        {"user_obj": {}, "config_link": "", "n_address": "a", "n_title": "ok1"},
        {"user_obj": {}, "config_link": "", "n_address": "b", "n_title": "cyclic"},
        {"user_obj": {}, "config_link": "", "n_address": "c", "n_title": "ok2"},
    ]
    async with runtime(tmp_path / "runner.sock", permitted=NODE_PERMITTED) as (_, client):
        result = await client.run(source, "prepare_sub", [rows], batch=True, deadline_seconds=2)
    assert result == [
        {"config_link": {"default": "vless://ok1"}},
        None,
        {"config_link": {"default": "vless://ok2"}},
    ]


@pytest.mark.asyncio
async def test_server_aborts_stalled_response_writer_on_timeout(tmp_path, monkeypatch):
    """При таймауте записи ответа сервер принудительно рвёт транспорт и освобождает connections."""
    import hashlib
    import time

    from template_runner.core.protocol import read_frame, write_frame, write_payload
    from template_runner.runtime import server as runner_server

    monkeypatch.setattr(runner_server, "_RESPONSE_WRITE_TIMEOUT", 0.2)
    source = "def config2json(size):\n    return 'x' * size\n"
    script_id = hashlib.sha256(source.encode()).hexdigest()
    sock_path = tmp_path / "stalled.sock"

    async with runtime(sock_path) as (server, _):
        reader, writer = await asyncio.open_unix_connection(str(sock_path))
        try:
            # Отправляем запрос на большой ответ (8 МиБ) и перестаём читать, чтобы забить send-буфер сокета.
            await write_frame(
                writer,
                {
                    "script_id": script_id,
                    "entrypoint": "config2json",
                    "libraries": None,
                    "deadline": time.monotonic() + 3,
                },
            )
            await write_payload(writer, encode([8 * 1024 * 1024]))
            reply = await read_frame(reader)
            assert reply == {"error": "source_required"}
            await write_frame(writer, {"source": source})

            # Ждём, пока обработчик сервера попадёт в таймаут записи и принудительно закроет соединение.
            active = tuple(server.connections)
            assert active
            await asyncio.wait_for(asyncio.gather(*active), timeout=3.0)
            assert not server.connections
        finally:
            writer.transport.abort()


@pytest.mark.asyncio
async def test_non_batch_invalid_value_propagates_safe_detail_over_ipc(tmp_path):
    """Ошибка сериализации состояния возвращает код invalid_value и диагностический путь."""
    source = """
def parse_metrics(raw, users, state):
    state[(1, "secret_peer")] = [10, 20]
    return [], []
"""
    async with runtime(tmp_path / "runner.sock", permitted=NODE_PERMITTED) as (_, client):
        with pytest.raises(TemplateError) as exc_info:
            await client.run(source, "parse_metrics", ["", {}, {}], return_state=True, deadline_seconds=2)
    assert exc_info.value.code == "invalid_value"
    assert exc_info.value.detail is not None
    assert "$.result.state" in exc_info.value.detail
    assert "tuple" in exc_info.value.detail
    assert "secret_peer" not in exc_info.value.detail


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mutation", "expected_fragment"),
    [
        ("state['x'] = float('inf')", "float"),
        ("state['x'] = float('-inf')", "float"),
        ("state['x'] = float('nan')", "float"),
        ("state['x'] = (1, 2)", "tuple"),
        ("from collections import defaultdict\n    state['x'] = defaultdict(int)", "custom_object"),
    ],
)
async def test_return_state_rejects_non_strict_json_values_before_serialization(tmp_path, mutation, expected_fragment):
    """local_state проверяется по строгому JSON-контракту до orjson: inf/nan/tuple/defaultdict отклоняются."""
    source = f"def parse_metrics(raw, users, state):\n    {mutation}\n    return [], []\n"
    async with runtime(tmp_path / "strict_state.sock", permitted=frozenset({"collections"})) as (_, client):
        with pytest.raises(TemplateError) as exc_info:
            await client.run(
                source, "parse_metrics", ["", {}, {}], libraries="collections", return_state=True, deadline_seconds=2
            )
    assert exc_info.value.code == "invalid_value"
    assert exc_info.value.detail is not None
    assert "$.result.state" in exc_info.value.detail
    assert expected_fragment in exc_info.value.detail


@pytest.mark.asyncio
async def test_ipc_diagnostic_does_not_leak_custom_class_name_from_script(tmp_path):
    """Имя динамического типа из скрипта заменяется на custom_object в error.detail по IPC."""
    source = """
from collections import namedtuple

def config2json(raw):
    SecretType = namedtuple("SecretUserClass_token123", ["x"])
    return {SecretType(1): "v"}
"""
    async with runtime(tmp_path / "secret_type.sock", permitted=frozenset({"collections"})) as (_, client):
        with pytest.raises(TemplateError) as exc_info:
            await client.run(source, "config2json", [""], libraries="collections", deadline_seconds=2)
    assert exc_info.value.code == "invalid_value"
    assert exc_info.value.detail is not None
    assert "custom_object" in exc_info.value.detail
    assert "SecretUserClass_token123" not in exc_info.value.detail


@pytest.mark.asyncio
async def test_timeout_reaps_worker_while_other_slot_serves_requests(tmp_path, monkeypatch):
    """Зависший скрипт убивается по дедлайну (SIGKILL), второй воркер продолжает отвечать."""
    source = "def config2json(value):\n    return value + 1\n"
    hanging = "import time\ntime.sleep(5)\ndef config2json(value):\n    return value\n"
    async with runtime(tmp_path / "runner.sock", permitted=frozenset({"time"})) as (server, client):
        timed_out_worker = server.workers[0].process
        assert timed_out_worker is not None
        dispatched = asyncio.Event()
        run_worker = server.workers[0].run

        async def observe_dispatch(request, payload):
            dispatched.set()
            return await run_worker(request, payload)

        monkeypatch.setattr(server.workers[0], "run", observe_dispatch)
        slow = asyncio.create_task(client.run(hanging, "config2json", [0], libraries="time", deadline_seconds=0.25))
        try:
            await asyncio.wait_for(dispatched.wait(), 2)
            assert server.pending == 1
            assert await client.run(source, "config2json", [41], deadline_seconds=1) == 42
            assert not slow.done()
            with pytest.raises(TemplateError, match="timeout"):
                await slow
            await asyncio.wait_for(timed_out_worker.wait(), 2)
            assert timed_out_worker.returncode is not None
            assert await client.run(source, "config2json", [99], deadline_seconds=2) == 100
        finally:
            if not slow.done():
                slow.cancel()
                await asyncio.gather(slow, return_exceptions=True)


@pytest.mark.asyncio
async def test_worker_allows_threads_and_rejects_new_processes(tmp_path):
    """Seccomp разрешает потоки, но блокирует создание новых процессов."""
    source = """
async def config2json(value):
    result = await asyncio.to_thread(int, value)
    try:
        await asyncio.create_subprocess_exec('/bin/true')
    except Exception:
        return result
    return None
"""
    async with runtime(tmp_path / "runner.sock", permitted=NODE_PERMITTED) as (_, client):
        assert await client.run(source, "config2json", ["42"], deadline_seconds=2) == 42


# ========== P1 регрессия: IPC round-trip всех 3 семейств парсеров метрик из seed_data.json ==========


async def _run_parser_tick(client: TemplateClient, template: dict, raw, users: dict, state: dict):
    outcome = await client.run(
        template["metrics_parser_code"],
        "parse_metrics",
        [raw, users, state],
        libraries=template["proto_python_lib"],
        return_state=True,
        deadline_seconds=2,
    )
    state.clear()
    state.update(outcome["state"])
    return tuple(outcome["value"]) if outcome["tuple"] else outcome["value"]


@pytest.mark.asyncio
async def test_xray_singbox_metrics_parser_ipc_roundtrip_with_remainder(tmp_path, seed_templates):
    """P1: парсер Xray/sing-box переживает IPC-сериализацию с дробным остатком и сбросом счётчика."""
    template = seed_templates["xray-vless-reality-tcp"]
    state: dict = {}
    mib = 1024 * 1024
    async with runtime(tmp_path / "runner.sock", permitted=NODE_PERMITTED) as (_, client):
        # 1. Пустая базовая выборка
        traffic, troubles = await _run_parser_tick(client, template, [], {}, state)
        assert (traffic, troubles) == ([], [])

        # 2. Прирост 1 МиБ + 1 байт → дельта 1 МиБ, остаток 1 байт в state["remainder"]["41"]
        raw1 = [{"name": "user>>>41>>>traffic>>>uplink", "value": mib + 1}]
        traffic, troubles = await _run_parser_tick(client, template, raw1, {}, state)
        assert traffic == [{"user_sub_id": 41, "total_mb_used": 1}]
        assert troubles == []
        assert state["remainder"] == {"41": 1}

        # 3. Повтор тех же счётчиков → пустой результат, остаток сохранён
        traffic, troubles = await _run_parser_tick(client, template, raw1, {}, state)
        assert traffic == []
        assert state["remainder"] == {"41": 1}

        # 4. Прирост ещё (1 МиБ - 1 байт) → с остатком ровно 1 МиБ, остаток обнулён
        raw2 = [{"name": "user>>>41>>>traffic>>>uplink", "value": 2 * mib}]
        traffic, troubles = await _run_parser_tick(client, template, raw2, {}, state)
        assert traffic == [{"user_sub_id": 41, "total_mb_used": 1}]
        assert state["remainder"] == {}

        # 5. Сброс счётчика ядром (новое значение меньше прошлого) → учитывается целиком
        raw3 = [{"name": "user>>>41>>>traffic>>>uplink", "value": mib}]
        traffic, troubles = await _run_parser_tick(client, template, raw3, {}, state)
        assert traffic == [{"user_sub_id": 41, "total_mb_used": 1}]


@pytest.mark.asyncio
async def test_amneziawg_metrics_parser_ipc_roundtrip_with_remainder(tmp_path, seed_templates):
    """P1: парсер AmneziaWG хранит счётчики пиров и остаток в JSON-совместимом виде."""
    template = seed_templates["amneziawg-awg-ipv4"]
    state: dict = {}
    mib = 1024 * 1024
    users = {"u1": {"user_sub_id": "41", "node_ipv4_subnet": "172.31.0.0/16"}}
    iface = "priv\tpub\t51820\toff\n"

    def peer_line(rx: int, tx: int) -> str:
        return f"{iface}peerPubKey==\tpsk\t1.2.3.4:1\t172.31.0.42/32\t0\t{rx}\t{tx}\t25\n"

    async with runtime(tmp_path / "runner.sock", permitted=frozenset({"ipaddress"})) as (_, client):
        # 1. Базовая выборка (только интерфейс)
        traffic, troubles = await _run_parser_tick(client, template, iface, users, state)
        assert (traffic, troubles) == ([], [])

        # 2. Прирост 1 МиБ + 100 байт
        traffic, troubles = await _run_parser_tick(client, template, peer_line(mib + 100, 0), users, state)
        assert traffic == [{"user_sub_id": 41, "total_mb_used": 1}]
        assert troubles == []
        assert state["remainder"] == {"41": 100}

        # 3. Повтор без изменений → пусто
        traffic, troubles = await _run_parser_tick(client, template, peer_line(mib + 100, 0), users, state)
        assert traffic == []

        # 4. Добор до следующего МиБ (mib - 100 в tx)
        traffic, troubles = await _run_parser_tick(client, template, peer_line(mib + 100, mib - 100), users, state)
        assert traffic == [{"user_sub_id": 41, "total_mb_used": 1}]
        assert state["remainder"] == {}


@pytest.mark.asyncio
async def test_hysteria_metrics_parser_ipc_roundtrip_with_remainder(tmp_path, seed_templates):
    """P1: парсер Hysteria использует строковые ключи и переносит дробный остаток байтов."""
    template = seed_templates["hysteria-hy2-tls"]
    state: dict = {}
    mib = 1024 * 1024
    half_plus = mib // 2 + 1024

    async with runtime(tmp_path / "runner.sock", permitted=NODE_PERMITTED) as (_, client):
        # 1. Пустая выборка
        traffic, troubles = await _run_parser_tick(client, template, "{}", {}, state)
        assert (traffic, troubles) == ([], [])

        # 2. Меньше 1 МиБ → ничего не отдаём, остаток сохранён
        raw1 = json.dumps({"41": {"tx": half_plus, "rx": 0}})
        traffic, troubles = await _run_parser_tick(client, template, raw1, {}, state)
        assert traffic == []
        assert troubles == []
        assert state["remainder"] == {"41": half_plus}

        # 3. Повтор тех же счётчиков → пусто, остаток не задвоился
        traffic, troubles = await _run_parser_tick(client, template, raw1, {}, state)
        assert traffic == []
        assert state["remainder"] == {"41": half_plus}

        # 4. Ещё half_plus → суммарно 1 МиБ + 2048 байт
        raw2 = json.dumps({"41": {"tx": half_plus * 2, "rx": 0}})
        traffic, troubles = await _run_parser_tick(client, template, raw2, {}, state)
        assert traffic == [{"user_sub_id": 41, "total_mb_used": 1}]
        assert state["remainder"] == {"41": 2048}

        # 5. Сброс счётчика ядром → новое значение + остаток
        raw3 = json.dumps({"41": {"tx": mib - 2048, "rx": 0}})
        traffic, troubles = await _run_parser_tick(client, template, raw3, {}, state)
        assert traffic == [{"user_sub_id": 41, "total_mb_used": 1}]
        assert state["remainder"] == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "template_title",
    [
        "hysteria-hy2-tls",
        "hysteria-hy2-tls-hopping",
        "hysteria-hy2-tls-salamander",
        "hysteria-hy2-tls-salamander-hopping",
    ],
)
async def test_hysteria_metrics_parser_cold_start_does_not_double_charge(tmp_path, seed_templates, template_title):
    """После рестарта node_client (пустой local_state) накопленный трафик Hysteria берётся за базу, а не начисляется повторно."""
    template = seed_templates[template_title]
    mib = 1024 * 1024
    nine_mib_raw = json.dumps({"41": {"tx": 9 * mib, "rx": 0}})

    async with runtime(tmp_path / "runner.sock", permitted=NODE_PERMITTED) as (_, client):
        # 1. Холодный старт с уже накопленными 9 МиБ — сохраняем базу, ничего не начисляем.
        state: dict = {}
        traffic, troubles = await _run_parser_tick(client, template, nine_mib_raw, {}, state)
        assert (traffic, troubles) == ([], [])

        # 2. Имитируем рестарт node_client (local_state очищен), счётчик ядра прежний (9 МиБ) — снова 0 начислений.
        state = {}
        traffic, troubles = await _run_parser_tick(client, template, nine_mib_raw, {}, state)
        assert (traffic, troubles) == ([], [])

        # 3. Рост на 1 МиБ у существующего пользователя и появление нового пользователя (3 МиБ) — начисляются оба.
        raw_growth = json.dumps({"41": {"tx": 10 * mib, "rx": 0}, "42": {"tx": 0, "rx": 3 * mib}})
        traffic, troubles = await _run_parser_tick(client, template, raw_growth, {}, state)
        assert troubles == []
        assert sorted(traffic, key=lambda item: item["user_sub_id"]) == [
            {"user_sub_id": 41, "total_mb_used": 1},
            {"user_sub_id": 42, "total_mb_used": 3},
        ]

        # 4. Сброс счётчика ядра (10 МиБ -> 2 МиБ) — начисляется целиком 2 МиБ.
        raw_reset = json.dumps({"41": {"tx": 2 * mib, "rx": 0}, "42": {"tx": 0, "rx": 3 * mib}})
        traffic, troubles = await _run_parser_tick(client, template, raw_reset, {}, state)
        assert (traffic, troubles) == ([{"user_sub_id": 41, "total_mb_used": 2}], [])


def test_prepare_sub_isolates_oversized_location_exceeding_frame_limit(monkeypatch):
    """Локация prepare_sub, превышающая MAX_FRAME_SIZE, заменяется на None, не ломая соседей."""
    from template_runner.core import protocol
    from template_runner.runtime.worker import _encode_result

    monkeypatch.setattr(protocol, "MAX_FRAME_SIZE", 512)
    oversized = {"conf": "x" * 1024}
    valid = {"conf": "ok"}

    encoded = _encode_result("prepare_sub", True, [oversized, valid])
    assert len(encoded) <= 512
    assert json.loads(encoded) == {"result": [None, valid]}

    # Локация помещается одна, но вместе с небольшим соседом превышает общий лимит кадра:
    # итоговый кадр не должен вылезать за MAX_FRAME_SIZE и должен сохранить первую локацию и позицию None.
    near_limit = {"conf": "a" * 470}
    neighbor = {"conf": "b" * 40}
    packed = _encode_result("prepare_sub", True, [near_limit, neighbor])
    assert len(packed) <= 512
    assert json.loads(packed) == {"result": [near_limit, None]}

    # Если первая локация чуть-чуть не влезает с учётом обёртки и позиции соседа, остаётся сосед.
    barely_too_big = {"conf": "c" * 485}
    packed_second = _encode_result("prepare_sub", True, [barely_too_big, valid])
    assert len(packed_second) <= 512
    assert json.loads(packed_second) == {"result": [None, valid]}

    # Для prepare_sub не должен строиться полный промежуточный буфер всего списка сразу — только поэлементно.
    from template_runner.runtime import worker

    orig_encode = worker.encode
    max_batch_encoded = 0

    def spy_encode(value):
        nonlocal max_batch_encoded
        if isinstance(value, dict) and isinstance(value.get("result"), list):
            max_batch_encoded = max(max_batch_encoded, len(value["result"]))
        return orig_encode(value)

    monkeypatch.setattr(worker, "encode", spy_encode)
    packed_no_full_buf = _encode_result("prepare_sub", True, [oversized, valid])
    assert max_batch_encoded <= 1
    assert len(packed_no_full_buf) <= 512
    assert json.loads(packed_no_full_buf) == {"result": [None, valid]}
    monkeypatch.setattr(worker, "encode", orig_encode)

    # Для экстрактора (не prepare_sub) превышение лимита кадра остаётся ошибкой frame_too_large.
    with pytest.raises(TemplateError) as exc_info:
        _encode_result("transform", True, [oversized, valid])
    assert exc_info.value.code == "frame_too_large"


def test_library_policy_loads_yaml_and_caches_with_lru():
    """Политика библиотек читается из YAML, кэшируется через lru_cache и валидирует имена ролей."""
    from template_runner import clear_library_policy_cache, load_library_policy

    clear_library_policy_cache()
    first = load_library_policy()
    second = load_library_policy()
    assert first is second
    assert {"json", "orjson", "flatten_json", "jmespath"} <= first.base
    assert "urllib" in first.role_extra("sub")
    assert "grpc" in first.role_extra("node")
    assert "time" in first.role_extra("admin")
    assert first.role_allowed("sub") == first.base | first.role_extra("sub")

    with pytest.raises(ValueError, match="Неизвестная роль"):
        first.role_extra("nonexistent_role")


@pytest.mark.asyncio
async def test_template_server_fails_fast_with_clear_diff_on_missing_packages(tmp_path):
    """Старт исполнителя падает с чётким диффом, если пакеты из YAML/--allow отсутствуют в Python-окружении."""
    import sys

    from template_runner import MissingPolicyPackagesError

    # 1. Прямая инициализация TemplateServer с несуществующими пакетами -> MissingPolicyPackagesError с диффом.
    with pytest.raises(MissingPolicyPackagesError) as exc_info:
        TemplateServer(
            workers=1,
            queue_limit=2,
            permitted=frozenset({"decimal", "reinar_missing_pkg_b", "reinar_missing_pkg_a"}),
            max_deadline=3,
        )
    assert exc_info.value.missing == ("reinar_missing_pkg_a", "reinar_missing_pkg_b")
    message = str(exc_info.value)
    assert "  - reinar_missing_pkg_a" in message
    assert "  - reinar_missing_pkg_b" in message
    assert "  - decimal" not in message
    assert "  - json" not in message

    # 2. CLI-старт с YAML, где указаны отсутствующие пакеты -> код 1, сокет не создаётся, в stderr — чёткий дифф.
    bad_policy = tmp_path / "bad_policy.yaml"
    bad_policy.write_text(
        "base:\n  - json\n  - orjson\nroles:\n  broken:\n    - decimal\n    - ghost_lib_one\n    - ghost_lib_two\n",
        encoding="utf-8",
    )
    bad_sock = tmp_path / "bad.sock"
    bad_proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "template_runner.server",
        "--socket",
        str(bad_sock),
        "--policy",
        str(bad_policy),
        "--role",
        "broken",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr_bytes = await asyncio.wait_for(bad_proc.communicate(), timeout=10)
    stderr_text = stderr_bytes.decode("utf-8")
    assert bad_proc.returncode == 1
    assert not bad_sock.exists()
    assert "  - ghost_lib_one" in stderr_text
    assert "  - ghost_lib_two" in stderr_text
    assert "  - decimal" not in stderr_text
    assert "role=broken" in stderr_text

    # 3. CLI-старт с валидным YAML и --role поднимает сокет и отдаёт политику base | role + --allow.
    good_policy = tmp_path / "good_policy.yaml"
    good_policy.write_text(
        "base:\n  - json\n  - orjson\nroles:\n  custom:\n    - decimal\n",
        encoding="utf-8",
    )
    good_sock = tmp_path / "good.sock"
    server_proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "template_runner.server",
        "--socket",
        str(good_sock),
        "--policy",
        str(good_policy),
        "--role",
        "custom",
        "--allow",
        "fractions",
        "--workers",
        "1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    client = TemplateClient(good_sock)
    try:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5.0
        while loop.time() < deadline:
            if good_sock.is_socket():
                break
            assert server_proc.returncode is None
            await asyncio.sleep(0.05)
        assert good_sock.is_socket()
        allowed = await client.allowed_packages(deadline_seconds=2)
        assert set(allowed) == {"json", "orjson", "decimal", "fractions"}
    finally:
        await client.aclose()
        if server_proc.returncode is None:
            server_proc.terminate()
            try:
                await asyncio.wait_for(server_proc.wait(), timeout=5)
            except TimeoutError:
                server_proc.kill()
                await server_proc.wait()
