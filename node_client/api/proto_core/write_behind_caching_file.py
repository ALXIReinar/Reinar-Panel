"""
Write-Behind Caching для батчинга операций с конфиг-файлами протоколов
"""

import asyncio
import os
import tempfile
import time
from collections.abc import Callable
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote
from weakref import WeakValueDictionary

import aiofiles
import aiohttp
import orjson
from fastapi.params import Depends
from pydantic import ValidationError
from starlette.requests import Request
from yarl import URL

from node_client.api.node_config.handlers import create_backup
from node_client.api.sandbox.hot_reload_executor import HotReloadExecutor
from node_client.api.sandbox.script_runner import TemplateScript, invoke_script
from node_client.config import AdminPanelUris, AuditModes, env
from node_client.exceptions import (
    AdminPanelError,
    NodeAuditError,
    NodeInitError,
    NodeNotRegisteredError,
    NodeStateCorruptedError,
)
from node_client.schemas.node_startup_schema import VnodeServiceDataSchema
from node_client.utils.logger_config import log_event
from node_client.utils.tmp_url_render import generate_link_from_json
from template_runner.core.client import TemplateClient
from template_runner.core.link import LinkTemplateError
from template_runner.core.protocol import TemplateError


async def _transform_users(script, users: list[dict]) -> list:
    if not users:
        return []
    if isinstance(script, TemplateScript):
        return await script.transform_many(users)
    return script(users)


class ConfigWriteBuffer:
    """
    Глобальный менеджер write-behind кэширования для всех виртуальных нод

    Архитектура:
    - Один экземпляр на всё приложение
    - Отдельный буфер для каждой виртуальной ноды
    - Отдельный воркер для каждой ноды (изоляция)
    - Ноды регистрируются при старте и при реинициализации (данные из админки, /startup)
    """

    def __init__(self, max_batch: int = 5, timeout: float = 10.0, *, runner: TemplateClient | None = None):
        """
        Args:
            max_batch: Максимум операций в батче (на каждую ноду)
            timeout: Таймаут принудительной записи в секундах
        """
        self.max_batch = max_batch
        self.timeout = timeout
        self.runner = runner

        # Хранилище пользователей {node_proto_id: {uuid: user_obj}}
        self.buffer_storage: dict[int, dict[str, dict]] = {}

        # Локал стейт для инжекторов, скриптов сбора/парсинга метрик.
        # Переносное хранилище между изолированными окружениями скриптов
        self.local_state: dict[int, dict] = {}
        self.metrics_pending: dict[int, tuple[str, dict]] = {}

        # Метаданные нод {node_proto_id: {filepath, injectors, reload_command, скомпилированные скрипты}}
        self.node_metadata: dict[int, dict] = {}

        # Очереди операций для каждой ноды {node_proto_id: Queue}
        self.node_queues: dict[int, asyncio.Queue] = {}
        # Воркеры для каждой ноды {node_proto_id: Task}
        self.worker_tasks: dict[int, asyncio.Task] = {}
        # Активные задачи записи для каждой ноды {node_proto_id: set[Task]}
        self.pending_writes: dict[int, set[asyncio.Task]] = {}
        self.dirty_versions: dict[int, int] = {}
        self.operation_revisions: dict[int, dict[str, int]] = {}
        self.retry_after: dict[int, float] = {}
        # Ноды с битым/пустым .state.json: мутации и запись конфига заблокированы во избежание потери пользователей
        self.corrupted_nodes: dict[int, str] = {}
        self.config_locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()
        self.metrics_locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()
        # Реинициализации идут строго по одной: иначе устаревший ответ админки может примениться последним
        self.reinit_lock = asyncio.Lock()

    # ========== Инициализация от админки (/startup) ==========

    async def fetch_startup_data(
        self, admin_aiohttp: aiohttp.ClientSession, node_proto_ids: list[int], retries: int | None = None
    ) -> dict:
        """
        Запрашивает служебные данные виртуальных нод у админки

        Args:
            admin_aiohttp: HTTP-сессия к админке из lifespan (таймаут задан в ней)
            node_proto_ids: ID виртуальных нод (пустой список = все зарегистрированные)
            retries: Число попыток. По умолчанию env.startup_retries (старт приложения);
                реинициализация передаёт 1 — вызывающий ждёт ответа и не должен висеть минутами

        Returns:
            dict: Ответ /startup с ключами 'nodes', 'missing', 'node_title'

        Raises:
            AdminPanelError: админка не знает ноду (404) или недоступна после всех попыток
        """
        if retries is None:
            retries = env.startup_retries

        # quote: «#», «?», «/» в имени ноды иначе обрезают или ломают путь
        uri = AdminPanelUris.startup.format(node_title=quote(env.node_title, safe=''))
        url = str(
            URL.build(
                scheme='http',
                host=str(env.admin_panel_private_ip),
                port=env.admin_panel_port,
                path=uri,
                encoded=True,
            )
        )
        payload = {"node_proto_ids": node_proto_ids}
        if len(node_proto_ids) == 0:
            log_event(
                f'\033[33m[NodeInit]\033[0m Полная реинициализация виртуальных нод | node_title: \033[35m{env.node_title}\033[0m; url: \033[36m{url}\033[0m',
                level='WARNING',
            )

        last_error: Exception | None = None
        log_event(
            f'\033[33m[NodeInit]\033[0m Запрос обслуживаемых нод на этой физической ноде | node_title: \033[35m{env.node_title}\033[0m; url: \033[36m{url}\033[0m'
        )
        for attempt in range(1, retries + 1):
            try:
                async with admin_aiohttp.post(url, json=payload) as resp:
                    if resp.status == 404:
                        body = await resp.json()
                        raise AdminPanelError(f"Админка не знает ноду '{env.node_title}': {body.get('detail', body)}")
                    resp.raise_for_status()
                    data = await resp.json()

                log_event(
                    f"Данные от /startup получены | nodes: \033[32m{len(data.get('nodes', []))}\033[0m; missing: \033[33m{data.get('missing', [])}\033[0m"
                )
                return data

            except AdminPanelError:
                # Ошибка настройки (NODE_TITLE), повторы её не исправят
                log_event(
                    f'\033[33m[NodeInit]\033[0m Эта физическая нода не сущесвтует для админки | node_title: \033[35m{env.node_title}\033[0m; attempt: {attempt}',
                    level='CRITICAL',
                )
                raise
            except Exception as e:
                last_error = e
                log_event(
                    f"Попытка {attempt}/{retries} подключения к админке | url: \033[34m{url}\033[0m; error: \033[31m{repr(e)}\033[0m",
                    level='WARNING',
                )

            if attempt < retries:
                await asyncio.sleep(env.startup_retry_delay_s)

        raise AdminPanelError(
            f"Не удалось подключиться к админке (попыток: {retries}). URL: {url}. Последняя ошибка: {repr(last_error)}"
        )

    async def phys_node_sys_init(self, admin_aiohttp: aiohttp.ClientSession) -> None:
        """
        Инициализация физической ноды при старте приложения: регистрирует все её виртуальные ноды

        Raises:
            AdminPanelError: админка недоступна или не знает ноду
        """
        log_event(
            f"Инициализация физической ноды | node_title: \033[35m{env.node_title}\033[0m; admin_panel: \033[34m{env.admin_panel_private_ip}:{env.admin_panel_port}\033[0m"
        )
        data = await self.fetch_startup_data(admin_aiohttp, node_proto_ids=[])

        nodes = data.get('nodes', [])
        skipped = []
        for item in nodes:
            node_id = item.get('node_proto_id') if isinstance(item, dict) else None
            known = isinstance(node_id, int) and node_id in self.node_metadata
            try:
                await self.register_node(item)
            except (NodeInitError, TemplateError, OSError, ValueError, KeyError, TypeError) as exc:
                # Строгий аудит может упасть уже после запуска воркера.
                if not known and isinstance(node_id, int) and node_id in self.node_metadata:
                    await self.remove_node(node_id)
                skipped.append(node_id)
                log_event(f"Нода пропущена | node_proto_id: {node_id}; причина: {exc}", level='CRITICAL')

        log_event(
            f"Инициализация завершена | зарегистрировано: {len(nodes) - len(skipped)}; "
            f"пропущены: {skipped}; missing: {data.get('missing', [])}"
        )

    async def reinit_nodes(
        self, admin_aiohttp: aiohttp.ClientSession, node_proto_ids: list[int]
    ) -> tuple[list[int], list[int]]:
        """
        Реинициализация виртуальных нод без перезапуска нод-клиента. Выполняются строго по одной (reinit_lock):
        иначе устаревший ответ админки может примениться последним.

        1. Запрашивает актуальные данные у админки (одна попытка: вызывающий ждёт ответа)
        2. Проверяет и компилирует ВСЕ ноды во временную структуру. Ошибка любой ноды → NodeInitError,
           память нод-клиента не меняется (требования 4.5, 4.6)
        3. Применяет метаданные одним шагом; buffer_storage и local_state известных нод сохраняются
        4. Ноды из missing полностью убирает из памяти, включая воркер и очередь

        Args:
            admin_aiohttp: HTTP-сессия к админке из lifespan
            node_proto_ids: ID виртуальных нод (пустой список = все зарегистрированные)

        Returns:
            tuple: (зарегистрированные/обновлённые ID, удалённые ID)

        Raises:
            AdminPanelError: админка недоступна или не знает ноду
            NodeInitError: ошибка валидации/компиляции любой ноды
        """
        async with self.reinit_lock:
            data = await self.fetch_startup_data(admin_aiohttp, node_proto_ids=node_proto_ids, retries=1)

            compiled = {}
            for item in data.get('nodes', []):
                metadata = await self.compile_node(item)
                compiled[item['node_proto_id']] = metadata

            removed = list(data.get('missing', []))
            if not node_proto_ids:
                stale_ids = sorted(set(self.node_metadata) - set(compiled) - set(removed))
                removed.extend(stale_ids)

            for node_proto_id in removed:
                await self.remove_node(node_proto_id)

            await self.apply_nodes(compiled)

        return list(compiled), removed

    # ========== Регистрация виртуальных нод ==========

    async def register_node(self, item: dict) -> None:
        """
        Регистрация/обновление одной виртуальной ноды: проверка, компиляция и применение метаданных

        Args:
            item: Словарь с полями VnodeServiceData

        Raises:
            NodeInitError: при ошибке валидации или компиляции (память нод-клиента не меняется)
        """
        metadata = await self.compile_node(item)
        await self.apply_nodes({item['node_proto_id']: metadata})

    async def compile_node(self, item: dict) -> dict:
        """
        Проверяет элемент ответа /startup и компилирует его RAW-скрипты. Память нод-клиента НЕ меняет.

        Выполняет:
        0. Валидацию полей схемой VnodeServiceDataSchema
        1. Компиляцию RAW скриптов в функции (байт-код кэшируется в HotReloadExecutor)
        2. Проверку, что конфиг читается, а курсоры user_injectors указывают на массивы

        Args:
            item: Элемент ответа /startup (VnodeServiceData)

        Returns:
            dict: метаданные ноды для apply_nodes()

        Raises:
            NodeInitError: при ошибке валидации или компиляции
        """
        # 0. Валидация
        try:
            data = VnodeServiceDataSchema.model_validate(item)
        except ValidationError as e:
            raw_id = item.get('node_proto_id') if isinstance(item, dict) else None
            first = e.errors()[0]
            log_event(
                f'\033[32m[NodeInit]\033[0m Валидация через pydantic не пройдена | node_proto_id: \033[31m{raw_id}\033[0m',
                level='ERROR',
            )
            raise NodeInitError(
                raw_id if isinstance(raw_id, int) else None, _error_loc_to_field(first['loc']), first['msg']
            ) from e
        node_proto_id = data.node_proto_id
        libs = data.proto_python_lib

        # 1. Конвертеры конфига. Без скрипта конфиг считается JSON-ом
        config_loader: Callable = orjson.loads
        if data.config2json_script is not None:
            config_loader = await self._compile_script(
                node_proto_id, 'config2json_script', data.config2json_script, 'config2json', data.conf_converter_libs
            )
        config_dumper: Callable = _dump_json_config
        if data.json2config_script is not None:
            config_dumper = await self._compile_script(
                node_proto_id, 'json2config_script', data.json2config_script, 'json2config', data.conf_converter_libs
            )

        # 2. Конфиг читается, курсоры инжекторов указывают на массивы
        try:
            _, file_content = await self._read_config(data.filepath, True)
            json_content = await invoke_script(config_loader, file_content)
        except Exception as e:
            log_event(
                f'\033[32m[NodeInit]\033[0m Путь к конфиг-файлу некорректный | filepath: \033[34m{data.filepath}\033[0m; node_proto_id: \033[31m{data.node_proto_id}\033[0m',
                level='ERROR',
            )
            raise NodeInitError(node_proto_id, 'filepath', f'ошибка чтения/парсинга конфига: {repr(e)}') from e

        injectors = []
        for idx, inj in enumerate(data.user_injectors):
            field = f'user_injectors[{idx}]'
            try:
                self._navigate_to_path(json_content, inj.flatten_array_cursor)
            except Exception as e:
                log_event(
                    f'\033[32m[NodeInit]\033[0m Некорректный flatten_array_cursor для экстрактора | node_proto_id: \033[31m{data.node_proto_id}\033[0m; flatten_array_cursor: \033[34m{inj.flatten_array_cursor}\033[0m; extractor_script: \033[35m{inj.extractor_script[:150]}\033[0m',
                    level='ERROR',
                )
                raise NodeInitError(node_proto_id, f'{field}.flatten_array_cursor', repr(e)) from e
            injectors.append(
                {
                    'flatten_array_cursor': inj.flatten_array_cursor,
                    'extractor_script': await self._compile_script(
                        node_proto_id, f'{field}.extractor_script', inj.extractor_script, 'transform', inj.libs
                    ),
                }
            )

        # 3. Необязательные скрипты API операций и метрик (пустой скрипт — None)
        compile_optional = self._compile_optional
        add_script = await compile_optional(
            node_proto_id,
            'api_bulk_add_user_script',
            data.api_bulk_add_user_script,
            'bulk_add_users',
            libs,
            core_port=data.metrics_port,
        )
        delete_script = await compile_optional(
            node_proto_id,
            'api_bulk_delete_user_script',
            data.api_bulk_delete_user_script,
            'bulk_delete_users',
            libs,
            core_port=data.metrics_port,
        )
        metrics_script = await compile_optional(
            node_proto_id,
            'api_metrics_script',
            data.api_metrics_script,
            'get_metrics',
            libs,
            core_port=data.metrics_port,
        )
        parser = await compile_optional(
            node_proto_id, 'metrics_parser_code', data.metrics_parser_code, 'parse_metrics', libs
        )

        # 4. Метаданные ноды. В память их кладёт apply_nodes()
        log_event(
            f'\033[32m[NodeInit]\033[0m Компиляция шаблона успешна, передаём данные для регистрации ноды | node_proto_id: \033[31m{node_proto_id}\033[0m'
        )
        return {
            'filepath': data.filepath,
            'config2json_script': config_loader,
            'json2config_script': config_dumper,
            'injectors': injectors,
            'reload_command': data.reload_command,
            'api_bulk_add_user_script': add_script,
            'api_bulk_delete_user_script': delete_script,
            'api_metrics_script': metrics_script,
            'metrics_command': data.metrics_command,
            'metrics_parser_code': parser,
            'proto_python_lib': libs,
        }

    async def _compile_script(
        self,
        node_proto_id: int,
        field: str,
        raw_script: str,
        func_name: str,
        libs: str | None,
        *,
        core_port: int | None = None,
    ) -> Callable:
        """Компилирует скрипт шаблона и достаёт из него функцию; любая ошибка — NodeInitError с именем поля"""
        try:
            if self.runner is None:
                return HotReloadExecutor.get_compiled_func(raw_script, func_name, libs)
            script = TemplateScript(
                self.runner, raw_script, func_name, libs, env.template_runner_deadline_seconds, core_port=core_port
            )
            await script.validate()
            return script
        except Exception as e:
            raise NodeInitError(node_proto_id, field, repr(e)) from e

    async def _compile_optional(
        self,
        node_proto_id: int,
        field: str,
        raw_script: str | None,
        func_name: str,
        libs: str | None,
        *,
        core_port: int | None = None,
    ) -> Callable | None:
        """Как _compile_script, но скрипт необязателен: пустой или не заданный — None"""
        if not raw_script:
            return None
        return await self._compile_script(node_proto_id, field, raw_script, func_name, libs, core_port=core_port)

    async def apply_nodes(self, compiled: dict[int, dict]) -> None:
        """
        Применяет метаданные, заранее проверенные и скомпилированные через compile_node()

        1. Метаданные всех нод подменяются одним шагом, без await между ними: другие корутины
           не увидят половину обновления.
        2. Для новых нод создаются очередь, буфер пользователей, local_state и воркер.
           У известных нод buffer_storage, local_state и воркер не трогаются (требование 4.3).

        Args:
            compiled: {node_proto_id: метаданные из compile_node()}
        """
        new_ids = [node_proto_id for node_proto_id in compiled if node_proto_id not in self.node_metadata]
        without_state = set()

        async with AsyncExitStack() as locks:
            for node_proto_id in sorted(compiled):
                await locks.enter_async_context(self.config_lock(node_proto_id))
            for node_proto_id, metadata in compiled.items():
                previous = self.node_metadata.get(node_proto_id)
                revisions = self.operation_revisions.get(node_proto_id)
                if previous and revisions and previous['filepath'] != metadata['filepath']:
                    await self._write_user_state(
                        metadata['filepath'], self.buffer_storage[node_proto_id], revisions, pending=True
                    )
                    self.dirty_versions[node_proto_id] = self.dirty_versions.get(node_proto_id, 0) + 1
            self.node_metadata.update(compiled)

            for node_proto_id in new_ids:
                self.node_queues[node_proto_id] = asyncio.Queue()
                self.pending_writes[node_proto_id] = set()
                if not await self._load_users_from_config(node_proto_id):
                    without_state.add(node_proto_id)
                self.local_state[node_proto_id] = {}
                self.worker_tasks[node_proto_id] = asyncio.create_task(self._node_worker(node_proto_id))
        # Аудит — после того, как все новые ноды полностью созданы: исключение аудита (AUDIT_MODE=strict)
        # откатывает проблемную ноду из памяти, не оставляя осиротевший воркер
        for node_proto_id in new_ids:
            # Контрольная точка с pending восстанавливается штатным сбросом.
            if node_proto_id not in self.dirty_versions:
                try:
                    await self._audit_state(node_proto_id, initial_state=node_proto_id in without_state)
                except (ValueError, OSError) as exc:
                    await self.remove_node(node_proto_id)
                    raise NodeAuditError(node_proto_id, str(exc)) from exc
        log_event(
            f'\033[36m[Metadata reinit]\033[0m Аудит проведён для новых виртуальных нод в нод-клиенте | new_ids: \033[33m{len(new_ids)}\033[0m'
        )

        for node_proto_id in compiled:
            action_word = "зарегистрирована" if node_proto_id in new_ids else "обновлена"
            users_count = len(self.buffer_storage.get(node_proto_id, {}))
            log_event(
                f"Нода {action_word} | node_proto_id: \033[33m{node_proto_id}\033[0m | users_len: \033[32m{users_count}\033[0m"
            )

    async def remove_node(self, node_proto_id: int) -> None:
        """
        Полностью убирает виртуальную ноду из памяти нод-клиента (админка сообщила, что её больше нет)

        Сначала останавливается воркер и дожидаются начатые записи на диск: им ещё нужны метаданные.
        Остатки очереди на диск не сбрасываются — нода снята с учёта, её конфиг больше не ведём.
        """
        worker = self.worker_tasks.pop(node_proto_id, None)
        if worker is not None:
            log_event(f"Остановка воркера виртульной ноды | node_proto_id: \033[33m{node_proto_id}\033[0m")
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

        pending = list(self.pending_writes.get(node_proto_id, set()))
        if pending:
            log_event(f"Выполнение pending задач записи | node_proto_id: \033[33m{node_proto_id}\033[0m")
            await asyncio.gather(*pending, return_exceptions=True)

        async with self.metrics_locks.setdefault(node_proto_id, asyncio.Lock()), self.config_lock(node_proto_id):
            for storage in (
                self.node_metadata,
                self.node_queues,
                self.pending_writes,
                self.buffer_storage,
                self.local_state,
                self.metrics_pending,
                self.dirty_versions,
                self.operation_revisions,
                self.retry_after,
                self.corrupted_nodes,
            ):
                storage.pop(node_proto_id, None)

        log_event(f"Нода удалена из памяти нод-клиента | node_proto_id: \033[33m{node_proto_id}\033[0m")

    def config_lock(self, node_proto_id: int) -> asyncio.Lock:
        """Общая блокировка записи конфига и публикации метаданных виртуальной ноды."""
        return self.config_locks.setdefault(node_proto_id, asyncio.Lock())

    def _ensure_not_corrupted(self, node_id: int) -> None:
        reason = self.corrupted_nodes.get(node_id)
        if reason is not None:
            log_event(
                f"Операция отклонена: повреждён .state.json | node_proto_id: \033[31m{node_id}\033[0m; reason: {reason}",
                level='CRITICAL',
            )
            raise NodeStateCorruptedError(node_id, reason)

    async def accept_versioned_users(
        self, node_id: int, users: list[dict], action: Literal["add", "delete"], revisions: dict[str, int]
    ) -> None:
        """Фиксирует пользователей и ревизии вместе до подтверждения приёма."""
        self._ensure_not_corrupted(node_id)
        users_by_uuid = self.buffer_storage[node_id].copy()
        latest = self.operation_revisions.get(node_id, {}).copy()
        for user in users:
            if action == "add":
                users_by_uuid[user['user_uuid']] = user
            else:
                users_by_uuid.pop(user['user_uuid'], None)
            sub_id = str(user['user_sub_id'])
            latest[sub_id] = revisions[sub_id]

        await self._write_user_state(self.node_metadata[node_id]['filepath'], users_by_uuid, latest, pending=True)
        self.operation_revisions[node_id] = latest
        self.buffer_storage[node_id] = users_by_uuid
        self.dirty_versions[node_id] = self.dirty_versions.get(node_id, 0) + 1
        self.node_queues[node_id].put_nowait({'op': action})

    async def _write_user_state(self, filepath: str, users: dict, revisions: dict[str, int], pending: bool) -> None:
        state: dict = {'users': list(users.values())}
        if revisions:
            state.update(revisions=revisions, pending=pending)
        await self._write_config_atomic(f"{filepath}.state.json", orjson.dumps(state, option=orjson.OPT_INDENT_2))

    def get_metadata(self, node_proto_id: int) -> dict:
        """
        Возвращает метаданные виртуальной ноды

        Args:
            node_proto_id: ID виртуальной ноды

        Returns:
            dict: метаданные ноды со скомпилированными функциями

        Raises:
            NodeNotRegisteredError: если нода не зарегистрирована
        """
        meta = self.node_metadata.get(node_proto_id)
        if meta is None:
            log_event(
                f'Метаданные не найдены! Предусловия невыполнены: Служебный шаблон отсутствует/битый | node_proto_id: \033[33m{node_proto_id}\033[0m',
                level='ERROR',
            )
            raise NodeNotRegisteredError(node_proto_id)
        return meta

    async def read_config_json(self, node_proto_id: int, text: str) -> dict:
        """Конвертирует текст конфига в JSON (dict) через скомпилированный config2json_script ноды"""
        meta = self.get_metadata(node_proto_id)
        loader = meta['config2json_script']
        return await invoke_script(loader, text)

    async def dump_config(self, node_proto_id: int, data: dict) -> bytes:
        """Конвертирует JSON-структуру в байты конфига через скомпилированный json2config_script ноды"""
        meta = self.get_metadata(node_proto_id)
        dumper = meta['json2config_script']
        res = await invoke_script(dumper, data)
        if isinstance(res, str):
            return res.encode('utf-8')
        return res

    async def add_user(
        self,
        node_proto_id: int,
        user_obj: dict,
    ):
        """
        Добавляет пользователя в буфер (O(1))

        Args:
            node_proto_id: ID виртуальной ноды
            user_obj: Объект пользователя (user_uuid обязателен в required_user_data_obj любого шаблона)

        Raises:
            NodeNotRegisteredError: если нода не зарегистрирована
        """
        if node_proto_id not in self.node_metadata:
            log_event(
                f'Вставка не выполнена. Предусловия невыполнены: Служебный шаблон отсутствует/битый | node_proto_id: \033[33m{node_proto_id}\033[0m; user_uuid: \033[32m{user_obj.get("user_uuid", "UUID_PLACEHOLDER")}\033[0m',
                level='ERROR',
            )
            raise NodeNotRegisteredError(node_proto_id)

        self._ensure_not_corrupted(node_proto_id)

        uuid = user_obj['user_uuid']

        # Сценарий 1: Пользователь УЖЕ в буфере
        if node_proto_id in self.buffer_storage and uuid in self.buffer_storage[node_proto_id]:
            log_event(
                f"Пользователь УЖЕ в буфере | node_proto_id: \033[35m{node_proto_id}\033[0m | uuid: \033[32m{uuid}\033[0m"
            )
            return True, 200, 'Пользователь добавлен'

        # Сценарий 2: Очередь существует, пользователя нет
        if node_proto_id in self.node_queues:
            log_event(
                f"Добавление пользователя | node_proto_id: \033[32m{node_proto_id}\033[0m | uuid: \033[33m{uuid}\033[0m"
            )
            self.buffer_storage[node_proto_id][uuid] = user_obj
            self.dirty_versions[node_proto_id] = self.dirty_versions.get(node_proto_id, 0) + 1
            await self.node_queues[node_proto_id].put({'op': 'add', 'uuid': uuid})
            return True, 200, 'Пользователь добавлен'

        log_event(
            f'Вставка не выполнена. Нода не зарегистрирова в очереди | node_proto_id: \033[33m{node_proto_id}\033[0m; user_uuid: \033[32m{user_obj["user_uuid"]}\033[0m',
            level='ERROR',
        )
        raise NodeNotRegisteredError(node_proto_id)

    async def delete_user(
        self,
        node_proto_id: int,
        user_obj: dict,
    ):
        """
        Удаляет пользователя из буфера (O(1))

        Args:
            node_proto_id: ID виртуальной ноды
            user_obj: Объект пользователя (user_uuid обязателен в required_user_data_obj любого шаблона)

        Raises:
            NodeNotRegisteredError: если нода не зарегистрирована
        """
        if node_proto_id not in self.node_metadata or node_proto_id not in self.buffer_storage:
            log_event(
                f'Вставка не выполнена. Предусловия невыполнены: Служебный шаблон отсутствует/битый | node_proto_id: \033[33m{node_proto_id}\033[0m; user_uuid: \033[32m{user_obj.get("user_uuid", "UUID_PLACEHOLDER")}\033[0m',
                level='ERROR',
            )
            raise NodeNotRegisteredError(node_proto_id)

        self._ensure_not_corrupted(node_proto_id)

        uuid = user_obj['user_uuid']

        # Проверяем наличие пользователя
        if uuid not in self.buffer_storage[node_proto_id]:
            filepath = self.node_metadata[node_proto_id]['filepath']
            log_event(
                f'Пользователя с uuid не существует в этом конфиге | uuid: \033[33m{uuid}\033[0m; config_file: \033[32m{filepath}\033[0m',
                level='WARNING',
            )
            return True, 200, 'Пользователя уже не было'

        # Удаляем из кэша и добавляем в очередь
        del self.buffer_storage[node_proto_id][uuid]
        self.dirty_versions[node_proto_id] = self.dirty_versions.get(node_proto_id, 0) + 1
        log_event(
            f"Пользователь удалён из буфера | node_proto_id: \033[32m{node_proto_id}\033[0m | uuid: \033[32m{uuid}\033[0m"
        )

        await self.node_queues[node_proto_id].put({'op': 'delete', 'uuid': uuid})
        return True, 200, 'Пользователь удалён'

    async def stop(self):
        """Останавливает все воркеры и безопасно сбрасывает остатки на диск"""
        log_event("Остановка ConfigWriteBuffer...")
        # 1. ОСТАНАВЛИВАЕМ ВОРКЕРЫ ПЕРВЫМ ДЕЛОМ
        # Чтобы они перестали читать очереди и порождать новые pending_writes
        worker_tasks = list(self.worker_tasks.values())
        if worker_tasks:
            for task in worker_tasks:
                task.cancel()
            # Дожидаемся фактической остановки всех воркеров
            await asyncio.gather(*worker_tasks, return_exceptions=True)
            self.worker_tasks.clear()
        # 2. ДОЖИДАЕМСЯ ЗАВЕРШЕНИЯ АКТИВНЫХ ЗАПИСЕЙ
        # Теперь воркеры мертвы, список pending_writes больше не будет пополняться
        all_pending_writes = [task for tasks in self.pending_writes.values() for task in tasks]
        if all_pending_writes:
            log_event(f"Ожидание завершения {len(all_pending_writes)} активных записей I/O...")
            results = await asyncio.gather(*all_pending_writes, return_exceptions=True)
            for result in results:
                if isinstance(result, Exception) and not isinstance(result, asyncio.CancelledError):
                    log_event(f"Ошибка при завершении pending записи: {repr(result)}", level='ERROR')
            self.pending_writes.clear()
        # 3. СБРАСЫВАЕМ ОСТАТКИ НА ДИСК
        # Очереди теперь заморожены, можно безопасно сбросить остатки
        for node_id in list(self.node_metadata.keys()):
            queue = self.node_queues.get(node_id)
            if node_id in self.dirty_versions or (queue and not queue.empty()):
                log_event(f"Сброс остатков для node_proto_id: \033[33m{node_id}\033[0m")
                await self._write_node_to_disk(node_id)
        log_event("ConfigWriteBuffer полностью остановлен")

    async def bulk_action(
        self,
        node_proto_id: int,
        users: list[dict],
        action: Literal["add", "delete"],
    ):
        """
        Пакетная операция добавления/удаления пользователей

        Args:
            node_proto_id: ID виртуальной ноды
            users: список объектов пользователей
            action: "add" или "delete"

        Raises:
            NodeNotRegisteredError: если нода не зарегистрирована
        """
        if node_proto_id not in self.node_metadata:
            log_event(
                f'Бульк не выполнен. Предусловия невыполнены: Служебный шаблон отсутствует/битый | node_proto_id: \033[33m{node_proto_id}\033[0m; users_len: \033[32m{len(users)}\033[0m',
                level='ERROR',
            )
            raise NodeNotRegisteredError(node_proto_id)

        self._ensure_not_corrupted(node_proto_id)

        action_map = {"add": self.add_user, "delete": self.delete_user}

        # Только буфер и очередь: запись конфига и перезапуск ядра — дело воркера (одной записью на всю пачку)
        for u in users:
            await action_map[action](node_proto_id=node_proto_id, user_obj=u)
        return True, "Операция выполнена"

    async def _load_users_from_config(self, node_id: int) -> bool:
        """
        Загружает существующих пользователей из конфиг-файла в память

        Возвращает False только при отсутствии файла состояния.
        """
        metadata = self.node_metadata[node_id]
        try:
            "Читаем конфиг. Если его нет, начинаем с чистого листа"
            # Просто список в памяти будет изначально пуст. При сбросах на диск файл появится сам
            ok, state_config = await self._read_config(f"{metadata['filepath']}.state.json", False)
            if not ok:
                self.buffer_storage[node_id] = {}
                self.operation_revisions[node_id] = {}
                log_event(f'Начальное состояние без пользователей | node_proto_id: {node_id}', level='INFO')
                return False

            state_config = orjson.loads(state_config)
            if not isinstance(state_config, dict):
                raise ValueError("Корень .state.json должен быть JSON-объектом")
            users_arr = state_config.get('users', [])
            if not isinstance(users_arr, list):
                raise ValueError("Поле 'users' в .state.json должно быть списком")
            revisions = state_config.get('revisions', {})
            if not isinstance(revisions, dict):
                raise ValueError("Поле 'revisions' в .state.json должно быть объектом")
            # Создаём маппинг {uuid: user_obj}
            loaded_users: dict[str, dict] = {}
            for user_obj in users_arr:
                if not isinstance(user_obj, dict) or 'user_uuid' not in user_obj:
                    raise ValueError("Некорректная запись пользователя в .state.json")
                user_identifier_value = user_obj['user_uuid']
                loaded_users[user_identifier_value] = user_obj
            self.buffer_storage[node_id] = loaded_users
            self.operation_revisions[node_id] = revisions
            self.corrupted_nodes.pop(node_id, None)
            if state_config.get('pending'):
                self.dirty_versions[node_id] = 1
            log_event(
                f"Загружено пользователей из конфига | node_proto_id: \033[32m{node_id}\033[0m; count: \033[32m{len(self.buffer_storage[node_id])}\033[0m"
            )
        except Exception as e:
            log_event(
                f"Ошибка загрузки пользователей из State-конфига. Файл \"\033[33m{metadata.get('filepath')}.state.json\033[0m\" повреждён | node_proto_id: \033[31m{node_id}\033[0m; error: \033[34m{e}\033[0m",
                level='ERROR',
            )
            log_event(
                f"КРИТИЧНО: нода помечена как повреждённая (мутации и запись конфига заблокированы во избежание потери пользователей) | node_proto_id: \033[31m{node_id}\033[0m",
                level='CRITICAL',
            )
            self.corrupted_nodes[node_id] = str(e)
            self.buffer_storage[node_id] = {}
            self.operation_revisions[node_id] = {}
        return True

    async def _node_worker(self, node_id: int):
        """
        Воркер для конкретной ноды

        Логика:
        - Ждёт timeout секунд или пока очередь не заполнится до max_batch
        - Если очередь >= max_batch → пишет сразу
        - Если таймаут истёк и очередь не пуста → пишет
        """
        while True:
            # Нода удалена из памяти (remove_node) — воркеру больше нечего обслуживать
            if node_id not in self.node_metadata:
                break
            try:
                operations = []
                start_time = time.time()
                queue = self.node_queues[node_id]

                # Собираем батч операций
                while len(operations) < self.max_batch:
                    remaining_time = self.timeout - (time.time() - start_time)
                    # Если таймаут истёк
                    if remaining_time <= 0:
                        break
                    try:
                        # Пытаемся забрать операцию с таймаутом
                        op = await asyncio.wait_for(queue.get(), timeout=remaining_time)
                        operations.append(op)
                        queue.task_done()
                    except TimeoutError:
                        # Таймаут истёк, выходим
                        break

                # Запись сохраняет всё состояние буфера, а не только операции батча: забираем и остаток очереди,
                # чтобы пачка ушла одной записью и одним перезапуском ядра, а не порциями по max_batch
                while not queue.empty():
                    operations.append(queue.get_nowait())
                    queue.task_done()

                # Очередь задаёт момент сброса, а версия хранит состояние до успешной записи.
                if operations:
                    log_event(
                        f"\033[35m[Worker]\033[0m Батч собран | node_proto_id: \033[32m{node_id}\033[0m; opers_len: \033[35m{len(operations)}\033[0m"
                    )
                if (
                    node_id in self.dirty_versions
                    and not self.pending_writes[node_id]
                    and time.monotonic() >= self.retry_after.get(node_id, 0)
                ):
                    write_task = asyncio.create_task(self._write_node_to_disk(node_id))
                    self.pending_writes[node_id].add(write_task)
                    # Удаляем из pending после завершения
                    write_task.add_done_callback(lambda t: self.pending_writes.get(node_id, set()).discard(t))

            except asyncio.CancelledError:
                # stop() проверяет очередь после остановки воркера. Вернём незаписанный батч.
                for operation in operations:
                    queue.put_nowait(operation)
                break
            except Exception as e:
                log_event(
                    f"\033[35m[Worker]\033[0m Ошибка воркера | node_proto_id: \033[31m{node_id}; error: \033[34m{e}\033[0m",
                    level='CRITICAL',
                )
                # Пауза перед следующей попыткой: без неё повторяющаяся ошибка крутит цикл без единого await
                # и блокирует event loop всего нод-клиента
                await asyncio.sleep(self.timeout)

    async def _write_node_to_disk(self, node_id: int):
        """
        Записывает текущее состояние буфера в конфиг-файл

        НЕ читаем конфиг для получения пользователей - используем буфер!
        """
        async with self.config_lock(node_id):
            if node_id in self.corrupted_nodes:
                log_event(
                    f"\033[34m[Write]\033[0m Запись отменена: повреждён .state.json | node_proto_id: \033[31m{node_id}\033[0m",
                    level='CRITICAL',
                )
                return
            metadata = self.node_metadata[node_id]
            version = self.dirty_versions.get(node_id)
            users = self.buffer_storage[node_id].copy()
            revisions = self.operation_revisions.get(node_id, {})

            try:
                log_event(
                    f"\033[34m[Write]\033[0m Запись на диск | node_proto_id: \033[32m{node_id}\033[0m | users: \033[34m{len(self.buffer_storage[node_id])}\033[0m"
                )

                "0. Бэкап State в файл"
                await self._write_user_state(metadata['filepath'], users, revisions, pending=True)

                "1. Читаем конфиги. Стейт - для формирирован (только для получения структуры)"
                core_ok, config = await self._read_config(metadata['filepath'], True)
                # Конвертация в json формат
                config = await invoke_script(metadata['config2json_script'], config)

                "2. Прогоняем каждый массив операций для конкретно этого ядра"
                for inj in metadata['injectors']:
                    clients_array = self._navigate_to_path(config, inj['flatten_array_cursor'])

                    "3. Заменяем массив на актуальное состояние буфера. Фишка структуры O(1). Готовые пользовательские объекты для ядра получаем благодаря inj['extractor_script']"
                    clients_array.clear()

                    transformed_clients = await _transform_users(inj['extractor_script'], list(users.values()))
                    clients_array.extend(transformed_clients)

                "4. Атомарно записываем конфиг ядра"
                # Конвертация из json в конифг-формат
                encoded = await invoke_script(metadata['json2config_script'], config)
                if isinstance(encoded, str):
                    encoded = encoded.encode('utf-8')
                await self._write_config_atomic(metadata['filepath'], encoded)
                "5. Перезагружаем ядро (если нужно)"
                if metadata['reload_command']:
                    reloaded = await self._reload_core(metadata['reload_command'])
                    if revisions and not reloaded:
                        self.retry_after[node_id] = time.monotonic() + self.timeout
                        return

                if revisions:
                    await self._write_user_state(metadata['filepath'], users, revisions, pending=False)
                if self.dirty_versions.get(node_id) == version:
                    self.dirty_versions.pop(node_id, None)
                self.retry_after.pop(node_id, None)

                log_event(f"\033[34m[Write]\033[0m Успешная запись | node_proto_id: \033[32m{node_id}\033[0m")

            except Exception as e:
                self.retry_after[node_id] = time.monotonic() + self.timeout
                log_event(
                    f"\033[34m[Write]\033[0m КРИТИЧЕСКАЯ ошибка записи | node_proto_id: \033[31m{node_id}\033[0m | error: \033[34m{repr(e)}\033[0m",
                    level='CRITICAL',
                )

    async def reset_node_users_state(self, node_proto_id: int) -> None:
        """Синхронизирует буфер и .state.json после перезаписи конфига без переноса пользователей."""
        meta = self.get_metadata(node_proto_id)
        self.buffer_storage[node_proto_id] = {}
        self.dirty_versions.pop(node_proto_id, None)
        self.corrupted_nodes.pop(node_proto_id, None)
        revisions = self.operation_revisions.get(node_proto_id, {})
        await self._write_user_state(meta['filepath'], {}, revisions, pending=False)

    async def read_config_file(
        self,
        node_proto_id: int,
        *,
        exclude_users: bool = True,
        source_file: Path | None = None,
        error_prefix: str = 'Ошибка чтения файла',
        extra_payload: dict | None = None,
    ) -> tuple[int, dict]:
        """Читает конфиг (или бэкап) под config_lock с опциональной вырезкой пользователей."""
        async with self.config_lock(node_proto_id):
            meta = self.get_metadata(node_proto_id)
            config_path = meta['filepath']
            target_file = source_file or Path(config_path)
            try:
                if not await asyncio.to_thread(target_file.exists):
                    return 404, {'success': False, 'message': 'Файл не найден', 'path': config_path}
                if not await asyncio.to_thread(target_file.is_file):
                    return 400, {'success': False, 'message': 'Указанный путь не является файлом', 'path': config_path}

                content = await asyncio.to_thread(target_file.read_text, encoding='utf-8')
                if exclude_users:
                    json_content = await self.read_config_json(node_proto_id, content)
                    for inj in meta.get('injectors', []):
                        cursor = inj.get('flatten_array_cursor')
                        if cursor:
                            flatten_key2value(json_content, cursor, delete_obj=True)
                    content = (await self.dump_config(node_proto_id, json_content)).decode('utf-8')

                payload: dict = {'success': True, 'content': content, 'path': config_path}
                if extra_payload:
                    payload.update(extra_payload)
                return 200, payload
            except PermissionError:
                log_event(
                    f'Нет прав на чтение файла | node_proto_id: \033[33m{node_proto_id}\033[0m; file_path: \033[35m{config_path}\033[0m',
                    level='WARNING',
                )
                return 403, {'success': False, 'message': 'Нет прав для чтения файла', 'path': config_path}
            except UnicodeDecodeError:
                return 400, {
                    'success': False,
                    'message': 'Файл не является текстовым или имеет неподдерживаемую кодировку',
                    'path': config_path,
                }
            except Exception as exc:
                return 500, {'success': False, 'message': f'{error_prefix}: {exc}', 'path': config_path}

    async def write_config_file(
        self,
        node_proto_id: int,
        raw_content: str,
        tmp_link: str | None,
        *,
        transfer_users: bool = False,
        success_message: str = 'Файл успешно записан',
        target_label: str = 'новом конфиге',
        error_prefix: str = 'Ошибка записи файла',
        extra_payload: dict | None = None,
    ) -> tuple[int, dict]:
        """Атомарно записывает конфиг ноды под config_lock с бэкапом, рендером ссылки и синхронизацией буфера."""
        async with self.config_lock(node_proto_id):
            meta = self.get_metadata(node_proto_id)
            file_path = Path(meta['filepath'])
            try:
                new_file_json = await self.read_config_json(node_proto_id, raw_content)

                file_existed = await asyncio.to_thread(file_path.exists)
                if file_existed and transfer_users:
                    current_text = await asyncio.to_thread(file_path.read_text, encoding='utf-8')
                    current_json = await self.read_config_json(node_proto_id, current_text)
                    for inj in meta.get('injectors', []):
                        cursor = inj.get('flatten_array_cursor')
                        if cursor:
                            users_list = flatten_key2value(current_json, cursor)
                            if users_list is Exception:
                                return 422, {
                                    'success': False,
                                    'message': f"Курсор пользователей '{cursor}' не найден в текущем конфиге",
                                    'path': str(file_path),
                                }
                            replace_res = flatten_key2value(
                                new_file_json, cursor, new_last_obj=users_list, replace_last_obj=True
                            )
                            if replace_res is Exception:
                                return 422, {
                                    'success': False,
                                    'message': f"Курсор пользователей '{cursor}' не найден в {target_label}",
                                    'path': str(file_path),
                                }

                config_link: str | None = None
                if tmp_link:
                    try:
                        _, config_link = generate_link_from_json(tmp_link, new_file_json)
                    except LinkTemplateError as exc:
                        return 422, {'success': False, 'message': str(exc)}

                    if not config_link or not config_link.strip():
                        return 422, {'success': False, 'message': 'URL-шаблон вернул пустую ссылку'}

                if file_existed:
                    backup_path = await create_backup(str(file_path), node_proto_id)
                    if backup_path:
                        log_event(
                            f"Создан бэкап конфига | node_proto_id: \033[33m{node_proto_id}\033[0m; backup: \033[32m{backup_path}\033[0m",
                            level='INFO',
                        )

                new_content = await self.dump_config(node_proto_id, new_file_json)
                await self._write_config_atomic(str(file_path), new_content)
                if not transfer_users:
                    await self.reset_node_users_state(node_proto_id)

                payload: dict = {
                    'success': True,
                    'message': success_message,
                    'path': str(file_path),
                    'config_link': config_link,
                }
                if extra_payload:
                    payload.update(extra_payload)
                return 200, payload
            except PermissionError:
                return 403, {'success': False, 'message': 'Нет прав для записи файла', 'path': str(file_path)}
            except Exception as exc:
                return 500, {'success': False, 'message': f'{error_prefix}: {exc}', 'path': str(file_path)}

    async def rollback_config_file(
        self,
        node_proto_id: int,
        backup_file: Path,
        tmp_link: str | None,
        *,
        transfer_users: bool = False,
    ) -> tuple[int, dict]:
        """Восстанавливает конфиг из бэкапа под config_lock (с опциональным переносом пользователей и рендером ссылки)."""
        try:
            restored_raw = await asyncio.to_thread(backup_file.read_text, encoding='utf-8')
        except PermissionError:
            meta = self.get_metadata(node_proto_id)
            return 403, {'success': False, 'message': 'Нет прав для записи файла', 'path': meta['filepath']}
        except Exception as exc:
            meta = self.get_metadata(node_proto_id)
            return 500, {'success': False, 'message': f'Ошибка отката файла: {exc}', 'path': meta['filepath']}

        return await self.write_config_file(
            node_proto_id,
            restored_raw,
            tmp_link,
            transfer_users=transfer_users,
            success_message='Конфиг восстановлен из бэкапа',
            target_label='бэкапе конфига',
            error_prefix='Ошибка отката файла',
            extra_payload={'restored_version_id': backup_file.name},
        )

    async def _reload_core(self, reload_command: str) -> bool:
        """Выполняет команду перезагрузки ядра"""
        try:
            log_event(f'Выполнение команды перезагрузки: "\033[33m{reload_command}\033[0m"')
            process = await asyncio.create_subprocess_shell(
                reload_command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            try:
                # Без таймаута зависшая команда вешала запись, а с ней reinit (remove_node) и остановку
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=env.command_timeout)
            except TimeoutError:
                process.kill()
                log_event(
                    f'Команда перезагрузки ядра не завершилась за {env.command_timeout} с и прервана: "{reload_command}"',
                    level='CRITICAL',
                )
                return False

            if process.returncode == 0:
                log_event("Ядро успешно перезагружено")
                return True
            else:
                log_event(f"Ошибка перезагрузки ядра: \033[31m{stderr.decode()}\033[0m", level='CRITICAL')
        except Exception as e:
            log_event(f"Исключение при перезагрузке ядра | error: \033[34m{e}\033[0m", level='CRITICAL')
        return False

    async def _audit_state(self, node_id: int, *, initial_state: bool = False):
        """
        Сверяет Shadow State (фарш) с реальным конфигом (котлетами).
        mode: 'len_only', 'log_diff', 'strict'
        """
        metadata = self.node_metadata[node_id]
        state_filepath = f"{metadata['filepath']}.state.json"

        try:
            if node_id in self.corrupted_nodes:
                raise ValueError(f"Повреждён файл состояния .state.json: {self.corrupted_nodes[node_id]}")
            # 1. Читаем фарш (state.json) и конфиг
            if initial_state and not self.buffer_storage[node_id] and not self.operation_revisions[node_id]:
                state_users = []
            else:
                _, raw_state = await self._read_config(state_filepath, raise_exc=True)
                state_users = orjson.loads(raw_state)['users']

            _, config = await self._read_config(metadata['filepath'], raise_exc=True)
            # в Json - используем конвертер или orjson.loads по умолчанию
            if metadata['config2json_script'] is None:
                config = orjson.loads(config)
            else:
                config = await invoke_script(metadata['config2json_script'], config)

            # 2. Проверяем каждый инжектор (массив)
            for injector in metadata['injectors']:
                target_array = self._navigate_to_path(config, injector['flatten_array_cursor'])

                "Режим 1: Быстрая проверка длины"
                if len(state_users) != len(target_array):
                    msg = f"Дрифт длины! Ожидалось {len(state_users)}, в ядре {len(target_array)}"
                    log_event(
                        f"\033[36m[Audit]\033[0m Дрифт длины! Ожидалось {len(state_users)}, в ядре {len(target_array)}",
                        level='CRITICAL',
                    )
                    if env.audit_mode == AuditModes.strict:
                        raise ValueError(msg)

                if env.audit_mode == AuditModes.lite:
                    continue

                "Режимы 2 и 3: Глубокая проверка за O(N)"

                # Крутим фарш в ожидаемые котлеты и сериализуем в строки/байты
                expected = await _transform_users(injector['extractor_script'], state_users)
                expected_cutlets = {orjson.dumps(user, option=orjson.OPT_SORT_KEYS) for user in expected}

                # Сериализуем реальные котлеты из конфига
                actual_cutlets = set(
                    orjson.dumps(c, option=orjson.OPT_SORT_KEYS)  # .decode() # Если байты не подойдут
                    for c in target_array
                )

                # Магия множеств: Слияние - находит расхождения моментально!
                mismatches = expected_cutlets ^ actual_cutlets

                if mismatches:
                    # Кого не хватает, а кто лишний:
                    missing = expected_cutlets - actual_cutlets
                    alien = actual_cutlets - expected_cutlets

                    msg = f'\033[36m[Audit]\033[0m Статистика расхождений | total_mismatches: \033[35m{len(mismatches)}\033[0m; missing: \033[33m{len(missing)}\033[0m; alien: \033[31m{len(alien)}\033[0m'
                    log_event(msg, level='CRITICAL')

                    if env.audit_mode == AuditModes.strict:
                        raise ValueError(msg)

            log_event(f"\033[36m[Audit]\033[0m Аудит пройден успешно | node_proto_id: \033[32m{node_id}\033[0m")
            return True

        except Exception as e:
            log_event(
                f"Ошибка аудита | node_proto_id: \033[32m{node_id}\033[0m; err: \033[31m{repr(e)}\033[0m", level='ERROR'
            )
            if env.audit_mode == AuditModes.strict:
                raise
            return False

    # ========== Утилиты для работы с конфиг-файлами ==========
    @staticmethod
    async def _read_config(filepath: str, raise_exc: bool = False) -> tuple[bool, str]:
        """
        Читает конфиг-файл
        """
        try:
            async with aiofiles.open(filepath, encoding='utf-8') as f:
                content = await f.read()
                return True, content
        except FileNotFoundError:
            if not raise_exc:
                return False, ''

            log_event(f'Конфиг-файл не найден: "\033[31m{filepath}\033[0m"', level='ERROR')
            raise

        except orjson.JSONDecodeError as e:
            log_event(f'Ошибка парсинга JSON в "\033[31m{filepath}\033[0m"; error: \033[34m{e}\033[0m', level='ERROR')
            if not raise_exc:
                return False, ''

            raise

    @staticmethod
    def _write_config_atomic_sync(filepath: str, bytes_content: bytes) -> None:
        target = Path(filepath)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(bytes_content)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, str(target))
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    @staticmethod
    async def _write_config_atomic(filepath: str, bytes_content: bytes):
        """Атомарная запись конфига через временный файл в той же директории (без EXDEV) с fsync и правами 0600."""
        try:
            await asyncio.to_thread(ConfigWriteBuffer._write_config_atomic_sync, filepath, bytes_content)
            log_event(f"Конфиг атомарно обновлён: \033[33m{filepath}\033[0m")
        except Exception as e:
            log_event(
                f'Ошибка атомарной записи "\033[35m{filepath}\033[0m"; error: \033[34m{e}\033[0m', level='CRITICAL'
            )
            raise

    @staticmethod
    def _navigate_to_path(config: dict, flatten_path: str) -> list:
        """
        Навигация по flatten-json пути до массива

        Args:
            config: Конфиг-словарь
            flatten_path: Путь типа "inbounds___1___settings___clients"

        Returns:
            list: Ссылка на массив пользователей
        """
        current = flatten_key2value(config, flatten_path)
        if not isinstance(current, list):
            raise TypeError(f"Путь '{flatten_path}' не указывает на массив")
        return current


def _dump_json_config(data: dict) -> bytes:
    """Конвертер по умолчанию (шаблон без json2config_script): конфиг ядра — JSON"""
    return orjson.dumps(data, option=orjson.OPT_INDENT_2)


def _error_loc_to_field(loc: tuple) -> str:
    """('user_injectors', 0, 'extractor_script') → 'user_injectors[0].extractor_script'"""
    field = ''
    for part in loc:
        if isinstance(part, int):
            field += f'[{part}]'
        else:
            field += f'.{part}' if field else str(part)
    return field


def flatten_key2value(
    json_obj: dict,
    flatten_key: str,
    new_last_obj: dict = None,
    replace_last_obj: bool = False,
    delete_obj: bool = False,
):
    """
    Ультимативная функция для парсинга flatten-json ключей
    1. Может просто возращать конечное значение
    2. Удалять последний объект по ключу
    3. Подменять последний объект.
    ВАЖНО: Передача ключа. Предполагается, что файл-контент передан без конечного объекта по ключу
    То есть, изначально содержимое файла было получено с УДАЛЕНИЕМ объекта по этому ключу. Значит, что ключ к пользователям:
    должен быть таким же как при чтении файла

    Exception используется в качестве Fallback для гарантированного понимания "Мы точно не нашли объект по ключу"

    :param json_obj: Исходный json
    :param flatten_key: flatten-json ключ-строка
    :param new_last_obj: Если нужна подмена, новый объект взамен старого
    :param replace_last_obj: Флаг для подмены
    :param delete_obj: Флаг для удаления последнего объекта
    :return:
    """
    keys = flatten_key.split('___')
    current = json_obj

    for idx, key in enumerate(keys):
        # Пытаемся преобразовать в int (для индексов массивов)
        if key.isdigit():
            key = int(key)

        # Исполняем операцию над последним объектом по flatten ключу. Изменения отобразятся в исходном json_obj
        if idx == len(keys) - 1:
            # Удаляем объект
            if delete_obj:
                try:
                    del current[key]
                except (KeyError, IndexError, TypeError):
                    return Exception
                return None
            # Подменяем содержимое
            if replace_last_obj and new_last_obj is not None:
                try:
                    current[key] = new_last_obj
                except (KeyError, IndexError, TypeError):
                    return Exception
                return None

        # Простой select. Продвигаемся дальше
        try:
            current = current[key]
        except (ValueError, TypeError, KeyError, IndexError):
            current = current.get(key, Exception) if isinstance(current, dict) else Exception

        # Ранний выход, если ключ не найден
        if current is Exception:
            return Exception

    return current


def get_proto_cores_buffer(request: Request):
    return request.app.state.core_buffer


CoreBuffersDep = Annotated[ConfigWriteBuffer, Depends(get_proto_cores_buffer)]
