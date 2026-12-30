from datetime import UTC, datetime, timedelta  # noqa: I001
from typing import Literal
from uuid import uuid4
from asyncpg import Connection, UniqueViolationError
import secrets
import base64  # noqa: F401

from web.schemas.user_schema import UserSubUpdItem, UserSubAddItem
from web.utils.anything import CoreProtoActions, VnodeRegStatuses, wildcard_to_ilike
from web.config_dir.config import env  # noqa: F401
from web.utils.logger_config import log_event


class UsersQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def bulk_create(
        self,
        users_data: list[dict],  # [{tg_username, tg_id}, ...]
    ):
        """Bulk создание пользователей"""
        query = """
        INSERT INTO users (tg_id, tg_username)
        SELECT t.tg_id, t.tg_username
        FROM UNNEST($1::bigint[], $2::varchar[]) AS t(tg_id, tg_username)
        ON CONFLICT DO NOTHING
        RETURNING id, tg_username
        """
        tg_ids = tuple(u['tg_id'] for u in users_data)
        tg_usernames = tuple(u['tg_username'] for u in users_data)

        return await self.conn.fetch(query, tg_ids, tg_usernames)

    async def bulk_update_action(
        self, user_ids: list[int], action: str, *, by_subscription: bool = False
    ) -> tuple[int, list[int]]:
        """
        3 upd-варианта.

        Возвращает (сколько подписок изменено, ID событий outbox). Это разные числа: событий — по одному на каждую
        ноду подписки, а для подписок, которых в ядрах нет (is_limited), их нет вовсе
        """
        target = 'user_subs.id' if by_subscription else 'user_subs.user_id'
        selection = f"""
            {target} = ANY($1::bigint[])
            AND EXISTS (SELECT 1 FROM users u WHERE u.id = user_subs.user_id AND NOT u.is_deleted)
        """
        "Активируем подписки"
        query_activate = f"""
        UPDATE user_subs SET is_active = true
        WHERE {selection} AND is_active = false AND is_limited = false
        RETURNING id AS user_sub_id, sub_plan_id, uuid
        """

        "Деактивируем подписки"
        query_deactivate = f"""
        UPDATE user_subs SET is_active = false
        WHERE {selection} AND is_active = true
        RETURNING id AS user_sub_id, sub_plan_id, uuid, is_limited
        """

        "Сброс трафика"
        query_reset_traffic = f"""
        WITH previous AS (
            SELECT id, is_limited,
                   NOT infinite_traffic AND (
                       (used_mb_limit IS NOT NULL AND COALESCE(used_mb, 0) >= used_mb_limit)
                       OR (traffic_limit_day IS NOT NULL AND traffic_limit_day <= 0)
                       OR (used_mb_limit IS NULL AND traffic_limit_day IS NULL)
                   ) AS still_limited
            FROM user_subs
            WHERE {selection}
            ORDER BY id FOR UPDATE
        )
        UPDATE user_subs s
        SET traffic_used_day_mb = 0, is_limited = previous.is_limited AND previous.still_limited
        FROM previous WHERE s.id = previous.id
        RETURNING s.id AS user_sub_id, s.sub_plan_id, s.uuid,
                  previous.is_limited AND NOT s.is_limited AND s.is_active
                  AND (s.infinite_expire OR s.expire_date > now()) AS should_restore
        """

        "Outbox-фиксация перед отправкой в фон"
        action_map = {
            'activate': (query_activate, CoreProtoActions.add, ''),
            'deactivate': (
                query_deactivate,
                CoreProtoActions.delete,
                'WHERE a.is_limited = false',
            ),  # ограниченные пользователи уже удалены из ядер
            'reset_traffic': (
                query_reset_traffic,
                CoreProtoActions.add,
                'WHERE a.should_restore',
            ),  # Те, кто не блокнут и так в ядрах
        }
        action_query, action_param, is_limited_filter = action_map[action]
        base_query = f'''
        WITH action AS (
            {action_query}
        ),
        sub_nodes_info AS (
            SELECT a.uuid, a.user_sub_id, a.sub_plan_id, np.id AS node_proto_id
            FROM action a
            JOIN vnodes_sub_plans vsp ON vsp.sub_plan_id = a.sub_plan_id 
            JOIN nodes_protocols np ON np.id = vsp.node_proto_id AND np.reg_status = $3
            JOIN nodes n ON np.node_id = n.id AND n.is_active = true 
            {is_limited_filter}
        ),
        events AS (
            INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id)
            SELECT uuid, user_sub_id, $2, node_proto_id
            FROM sub_nodes_info
            RETURNING id AS event_id
        )
        SELECT (SELECT COUNT(*) FROM action) AS affected_subs,
               COALESCE((SELECT array_agg(event_id) FROM events), '{{}}') AS event_ids -- Список вида [event_id]
        '''  # noqa: W291
        row = await self.conn.fetchrow(base_query, user_ids, action_param, VnodeRegStatuses.success)
        return row['affected_subs'], list(row['event_ids'])

    async def bulk_delete(self, user_ids: list[int]) -> tuple[int, list[int]]:
        """
        Удаление пользователей.

        Возвращает (сколько пользователей удалено, ID событий outbox). Событий может не быть вовсе: у пользователя
        нет активной подписки или его уже нет в ядрах (is_limited)
        """
        query = """
        WITH sub_off AS (
            UPDATE user_subs SET is_active = false
            WHERE user_id = ANY($1) AND is_active = true
            RETURNING id AS user_sub_id, uuid, user_id 
        ),
        del_users AS (
            UPDATE users SET is_deleted = true 
            WHERE id = ANY($1) AND is_deleted = false
            RETURNING id AS user_id
        ),
        sub_nodes_info AS (
            SELECT so.uuid, so.user_sub_id, so.user_id, us.sub_plan_id, np.id AS node_proto_id
            FROM sub_off so
            JOIN del_users du ON du.user_id = so.user_id
            JOIN user_subs us ON us.id = so.user_sub_id AND us.is_limited = false -- Сборный фильтр, который поставит удаляться в фон только тех пользователей, которые точно есть в впн-ядрах
            -- Это те пользователи, которые не удалены из-за лимита (is_limited = false) и те, у которых была активна подписка(is_active = true)
            JOIN vnodes_sub_plans vsp ON vsp.sub_plan_id = us.sub_plan_id 
            JOIN nodes_protocols np ON np.id = vsp.node_proto_id AND np.reg_status = $3
            JOIN nodes n ON np.node_id = n.id AND n.is_active = true 
        ),
        events AS (
            INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id)
            SELECT uuid, user_sub_id, $2, node_proto_id
            FROM sub_nodes_info
            RETURNING id AS event_id
        )
        SELECT (SELECT COUNT(*) FROM del_users) AS deleted_users,
               COALESCE((SELECT array_agg(event_id) FROM events), '{}') AS event_ids
        """  # noqa: W291
        row = await self.conn.fetchrow(query, user_ids, CoreProtoActions.delete, VnodeRegStatuses.success)
        return row['deleted_users'], list(row['event_ids'])

    async def bulk_assign_plan(
        self,
        user_ids: list[int],
        sub_plan_id: int,
        *,
        offer_id: int | None = None,
        ttl_days: int | None = None,
        note: str | None = None,
    ) -> tuple[int, list[int]]:
        """Массово выдаёт тариф пользователям и пишет события добавления в sub_nodes_outbox."""
        if not user_ids:
            return 0, []

        async with self.conn.transaction():
            plan_exists = await self.conn.fetchval(
                "SELECT id FROM sub_plans WHERE id = $1 AND NOT is_deleted FOR SHARE", sub_plan_id
            )
            if not plan_exists:
                raise LookupError(f"Тарифный план не найден или архивирован: {sub_plan_id}")

            traffic_limit_day = None
            used_mb_limit = None
            infinite_traffic = True
            infinite_expire = True
            effective_ttl = ttl_days

            if offer_id is not None:
                offer = await self.conn.fetchrow(
                    """
                    SELECT ttl_days, traffic_limit_day_mb, traffic_limit_mb, infinite_traffic, infinite_expire
                    FROM sub_plan_offers
                    WHERE id = $1 AND sub_plan_id = $2
                    """,
                    offer_id,
                    sub_plan_id,
                )
                if not offer:
                    raise LookupError(f"Предложение {offer_id} не найдено в тарифе {sub_plan_id}")
                traffic_limit_day = offer['traffic_limit_day_mb']
                used_mb_limit = offer['traffic_limit_mb']
                infinite_traffic = bool(offer['infinite_traffic'])
                infinite_expire = bool(offer['infinite_expire'])
                if effective_ttl is None:
                    effective_ttl = offer['ttl_days']

            if ttl_days is not None:
                infinite_expire = False

            expire_date = (
                None if infinite_expire or effective_ttl is None else datetime.now(UTC) + timedelta(days=effective_ttl)
            )

            valid_user_ids = [
                row['id']
                for row in await self.conn.fetch(
                    "SELECT id FROM users WHERE id = ANY($1::bigint[]) AND NOT is_deleted", user_ids
                )
            ]
            if not valid_user_ids:
                return 0, []

            uuids = [str(uuid4()) for _ in valid_user_ids]
            b64_ids = [secrets.token_urlsafe(24) for _ in valid_user_ids]

            query = """
            WITH inserted AS (
                INSERT INTO user_subs (
                    user_id, sub_plan_id, is_active, is_limited, expire_date,
                    traffic_used_day_mb, infinite_traffic, uuid, b64_id, infinite_expire,
                    traffic_limit_day, used_mb, used_mb_limit, note
                )
                SELECT t.uid, $4, true, false, $5, 0, $6, t.u_uuid, t.u_b64, $7, $8, 0, $9, $10
                FROM UNNEST($1::bigint[], $2::varchar[], $3::varchar[]) AS t(uid, u_uuid, u_b64)
                ON CONFLICT (user_id, sub_plan_id) DO NOTHING
                RETURNING id AS user_sub_id, uuid, sub_plan_id
            ),
            events AS (
                INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id)
                SELECT i.uuid, i.user_sub_id, $11, np.id
                FROM inserted i
                JOIN vnodes_sub_plans vsp ON vsp.sub_plan_id = i.sub_plan_id
                JOIN nodes_protocols np ON np.id = vsp.node_proto_id AND np.reg_status = $12
                JOIN nodes n ON n.id = np.node_id AND n.is_active = true
                RETURNING id AS event_id
            )
            SELECT (SELECT COUNT(*)::int FROM inserted) AS assigned_count,
                   COALESCE((SELECT array_agg(event_id) FROM events), '{}') AS event_ids
            """
            row = await self.conn.fetchrow(
                query,
                valid_user_ids,
                uuids,
                b64_ids,
                sub_plan_id,
                expire_date,
                infinite_traffic,
                infinite_expire,
                traffic_limit_day,
                used_mb_limit,
                note,
                CoreProtoActions.add,
                VnodeRegStatuses.success,
            )
            return int(row['assigned_count']), list(row['event_ids'])

    async def all(
        self,
        last_id: int | None,
        sort_by: Literal['asc', 'desc'],
        limit: int,
        search: str | None,
        online_status: int | None,
        sub_plan_id: int | None,
        is_active: bool | None,
        is_limited: bool | None,
        order_by: Literal['id', 'traffic', 'expire_date', 'registered_at'] = 'id',
        offset: int = 0,
    ):
        """Страница пользователей с серверной сортировкой, wildcard-поиском и общим числом совпадений."""
        direction, comparison = ('ASC', '>') if sort_by == 'asc' else ('DESC', '<')
        search_like = wildcard_to_ilike(search.strip()) if search and search.strip() else None

        order_expr_map = {
            'id': f'm.id {direction}',
            'traffic': f'm.sort_traffic {direction}, m.id {direction}',
            'expire_date': f'm.sort_expire {direction} NULLS LAST, m.id {direction}',
            'registered_at': f'm.sort_registered {direction} NULLS LAST, m.id {direction}',
        }
        order_clause = order_expr_map[order_by]
        params: list[object] = [search_like, online_status, sub_plan_id, is_active, is_limited]
        next_idx = 6
        cursor_filter = ''
        if order_by == 'id':
            cursor_filter = f'WHERE ${next_idx}::bigint IS NULL OR m.id {comparison} ${next_idx}'
            params.append(last_id)
            next_idx += 1

        limit_idx = next_idx
        params.append(limit)
        next_idx += 1

        offset_clause = ''
        if order_by != 'id' or last_id is None:
            offset_clause = f'OFFSET ${next_idx}'
            params.append(offset)
            next_idx += 1

        query = f'''
        WITH matched AS (
            SELECT u.id,
                   u.registered_at AS sort_registered,
                   COALESCE((SELECT SUM(s.used_mb) FROM user_subs s WHERE s.user_id = u.id), 0) AS sort_traffic,
                   (SELECT MAX(s.expire_date) FROM user_subs s WHERE s.user_id = u.id AND s.is_active) AS sort_expire
            FROM users u
            WHERE NOT u.is_deleted
              AND ($1::text IS NULL OR u.tg_username ILIKE $1 ESCAPE '\\' OR COALESCE(u.tg_id::text, '') ILIKE $1 ESCAPE '\\')
              AND ($2::int IS NULL OR u.online_status = $2)
              AND (($3::int IS NULL AND $4::boolean IS NULL AND $5::boolean IS NULL) OR EXISTS (
                  SELECT 1 FROM user_subs s WHERE s.user_id = u.id
                    AND ($3 IS NULL OR s.sub_plan_id = $3)
                    AND ($4 IS NULL OR s.is_active = $4)
                    AND ($5 IS NULL OR s.is_limited = $5)
              ))
        ), page AS (
            SELECT m.id, ROW_NUMBER() OVER (ORDER BY {order_clause}) AS rn
            FROM matched m
            {cursor_filter}
            ORDER BY {order_clause}
            LIMIT ${limit_idx} {offset_clause}
        ), user_subscriptions AS (
            SELECT
                us.user_id,
                json_agg(
                    json_build_object(
                        'sub_id', us.id,
                        'sub_plan_title', sp.title,
                        'is_active', us.is_active,
                        'is_limited', us.is_limited,
                        'expire_date', us.expire_date,
                        'traffic_used_total', us.used_mb,
                        'traffic_used_today', us.traffic_used_day_mb,
                        'infinite_traffic', us.infinite_traffic,
                        'infinite_expire', us.infinite_expire,
                        'note', us.note
                    ) ORDER BY us.is_active DESC, us.id DESC
                ) AS subscriptions
            FROM user_subs us
            JOIN page ON page.id = us.user_id
            JOIN sub_plans sp ON sp.id = us.sub_plan_id
            GROUP BY us.user_id
        )
        SELECT totals.total, u.id AS user_id, u.tg_username, u.online_status, u.updated_at AS last_activity, u.registered_at,
               COALESCE(subs.subscriptions, '[]'::json) AS subscriptions
        FROM (SELECT COUNT(*) AS total FROM matched) totals
        LEFT JOIN page ON true
        LEFT JOIN users u ON u.id = page.id
        LEFT JOIN user_subscriptions subs ON subs.user_id = u.id
        ORDER BY page.rn ASC NULLS LAST
        '''
        rows = await self.conn.fetch(query, *params)
        return rows[0]['total'], [row for row in rows if row['user_id'] is not None]

    async def get_by_id(self, user_id: int):
        query_user_info = '''
        SELECT id AS user_id, tg_username, tg_id, online_status, updated_at AS last_activity, registered_at FROM users
        WHERE id = $1 AND is_deleted = false
        '''
        query_subs = '''
        SELECT us.id AS user_sub_id, us.order_id, us.b64_id, us.uuid, us.traffic_used_day_mb, us.traffic_limit_day AS traffic_limit_day, 
               us.used_mb AS traffic_used_mb, us.used_mb_limit AS traffic_limit_mb,
               us.infinite_traffic, us.expire_date, us.infinite_expire, us.is_active, us.is_limited, po.timestamp AS sub_bought_at,
               us.sub_plan_id, sp.title AS sub_plan_title, sp.is_active AS sub_plan_active, us.note
        FROM user_subs us
        JOIN sub_plans sp ON sp.id = us.sub_plan_id
        LEFT JOIN pay_orders po ON po.id = us.order_id
        WHERE us.user_id = $1
        '''  # noqa: W291

        "Инфо пользователя"
        user = await self.conn.fetchrow(query_user_info, user_id)
        if not user:
            return None, None

        "Подписки пользователя"
        user_subs = await self.conn.fetch(query_subs, user_id)
        return user, user_subs

    async def update(
        self,
        user_id: int,
        tg_username: str | None = None,
        tg_id: int | None = None,
        registered_at: datetime | None = None,
        online_status: int | None = None,
    ):
        params, updates, param_idx = [], [], 2

        if tg_id is not None:
            updates.append(f'tg_id = ${param_idx}')
            params.append(tg_id)
            param_idx += 1

        if registered_at is not None:
            updates.append(f'registered_at = ${param_idx}')
            params.append(registered_at)
            param_idx += 1

        if tg_username is not None:
            updates.append(f'tg_username = ${param_idx}')
            params.append(tg_username)
            param_idx += 1

        if online_status is not None:
            updates.append(f'online_status = ${param_idx}')
            params.append(online_status)
        if not updates:
            return 400, 'Нет полей для обновления'

        query = f'UPDATE users SET {",".join(updates)} WHERE id = $1 AND is_deleted = false RETURNING id'
        try:
            return 200, await self.conn.fetchval(query, user_id, *params)
        except UniqueViolationError as e:
            return 409, repr(e)

    async def edit_user_subs(
        self,
        user_id: int,
        upd_subs: list[UserSubUpdItem] | None,
        del_sub_ids: list[int] | None,
        add_subs: list[UserSubAddItem] | None,
    ):
        deleted_subs, add_sub_ids, upd_sub_ids = [], [], []

        query = '''
        -- 1. Вставка с возвратом. Может по уникальным индексам упасть => только часть операций в ноды пойдёт
        WITH sub_changes AS (
            {edit_query}
            -- Обязательные поля для возврата ins/del запросов
            RETURNING id AS user_sub_id, uuid, sub_plan_id, user_id, is_active, is_limited, infinite_expire, expire_date
        ),
        -- 2. Собираем outbox набор с сохранением sub_plan_id
        outbox_with_metadata AS (
            SELECT sc.uuid, sc.user_sub_id, sc.sub_plan_id, vsp.node_proto_id
            FROM sub_changes sc
            JOIN vnodes_sub_plans vsp ON vsp.sub_plan_id = sc.sub_plan_id
            JOIN nodes_protocols np ON vsp.node_proto_id = np.id AND np.reg_status = $2
            JOIN nodes n ON n.id = np.node_id AND n.is_active = true
            {outbox_filter}
        ),
        insert_outbox AS (
            INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id)
            SELECT uuid, user_sub_id, $1, node_proto_id
            FROM outbox_with_metadata
            RETURNING id AS event_id, user_sub_id, user_uuid, node_proto_id
        ),
        -- 4.1. Пре-агрегация впн-пользователей с sub_plan_id. Максимум 10 записей
        pre_agg_users AS (
            SELECT owm.node_proto_id,
                   json_agg(
                        json_build_object(
                            'event_id', io.event_id,
                            'uuid', io.user_uuid,
                            'user_sub_id', io.user_sub_id,
                            'sub_plan_id', owm.sub_plan_id
                        )
                   ) AS users
            FROM insert_outbox io
            JOIN outbox_with_metadata owm ON io.user_sub_id = owm.user_sub_id AND io.node_proto_id = owm.node_proto_id
            GROUP BY owm.node_proto_id
        )
        -- 5. Ноды для вставки пользователя (подписки, впн-пользователя)
        SELECT np.id AS node_proto_id, n.private_ip, n.api_port, np.metrics_port,
               pt.bulk_delete_script_custom_params, pt.constant_user_data_obj, pt.required_user_data_obj,
               pt.bulk_add_script_custom_params, np.constant_node_data_obj,
               pau.users
        FROM nodes_protocols np
        JOIN nodes n ON n.id = np.node_id AND n.is_active = true
        JOIN pre_agg_users pau ON pau.node_proto_id = np.id
        JOIN proto_templates pt ON np.tmp_id = pt.id 
        '''  # noqa: W291
        add_query = '''
        INSERT INTO user_subs (
            order_id, user_id, sub_plan_id, is_active, is_limited, expire_date,
            traffic_used_day_mb, infinite_traffic, uuid, b64_id, infinite_expire,
            traffic_limit_day, used_mb, used_mb_limit, note
        ) 
        SELECT order_id, $17 AS user_id, sub_plan_id, is_active, is_limited, expire_date,
            traffic_used_day_mb, infinite_traffic, uuid, b64_id, infinite_expire,
            traffic_limit_day, used_mb, used_mb_limit, note
        FROM UNNEST(
            $3::bigint[], $4::integer[], $5::boolean[], $6::boolean[], $7::timestamptz[],
            $8::bigint[], $9::boolean[], $10::varchar[], $11::varchar[], $12::boolean[],
            $13::bigint[], $14::bigint[], $15::bigint[], $16::varchar[]
        ) AS t(
            order_id, sub_plan_id, is_active, is_limited, expire_date,
            traffic_used_day_mb, infinite_traffic, b64_id, uuid, infinite_expire,
            traffic_limit_day, used_mb, used_mb_limit, note
        )
        ON CONFLICT DO NOTHING
        '''  # noqa: W291

        del_query = '''
        DELETE FROM user_subs WHERE user_id = $3 AND id = ANY($4)
        '''

        async with self.conn.transaction():
            "Удаление (выполняется первым, чтобы освободить constraint UNIQUE (user_id, sub_plan_id))"
            if del_sub_ids:
                deleted_subs = await self.conn.fetch(
                    query.format(edit_query=del_query, outbox_filter=''),
                    CoreProtoActions.delete,
                    VnodeRegStatuses.success,
                    user_id,
                    del_sub_ids,
                )
                log_event(
                    f'Удалили подписки пользователя | user_sub_ids: \033[31m{del_sub_ids}\033[0m; user_id: \033[35m{user_id}\033[0m',
                    level='WARNING',
                )

            "Обновление"
            if upd_subs:
                for item in upd_subs:
                    updates: list[str] = []
                    params: list[object] = []
                    param_idx = 3

                    if item.b64_id is not None:
                        updates.append(f'b64_id = ${param_idx}')
                        params.append(item.b64_id)
                        param_idx += 1

                    if item.traffic_used_mb is not None:
                        updates.append(f'used_mb = ${param_idx}')
                        params.append(item.traffic_used_mb)
                        param_idx += 1

                    if item.traffic_used_day_mb is not None:
                        updates.append(f'traffic_used_day_mb = ${param_idx}')
                        params.append(item.traffic_used_day_mb)
                        param_idx += 1

                    if item.traffic_limit_day_mb != 0:
                        updates.append(f'traffic_limit_day = ${param_idx}')
                        params.append(item.traffic_limit_day_mb)
                        param_idx += 1

                    if item.traffic_limit_mb != 0:
                        updates.append(f'used_mb_limit = ${param_idx}')
                        params.append(item.traffic_limit_mb)
                        param_idx += 1

                    if item.infinite_traffic is not None:
                        updates.append(f'infinite_traffic = ${param_idx}')
                        params.append(item.infinite_traffic)
                        param_idx += 1

                    if item.expire_date is not None:
                        updates.append(f'expire_date = ${param_idx}')
                        params.append(item.expire_date)
                        param_idx += 1

                    if item.infinite_expire is not None:
                        updates.append(f'infinite_expire = ${param_idx}')
                        params.append(item.infinite_expire)
                        param_idx += 1

                    if item.order_id != 0:
                        updates.append(f'order_id = ${param_idx}')
                        params.append(item.order_id)
                        param_idx += 1

                    if 'note' in item.model_fields_set:
                        updates.append(f'note = ${param_idx}')
                        params.append(item.note)
                        param_idx += 1

                    upd_query = f'''
                    UPDATE user_subs SET {', '.join(updates)}
                    WHERE user_id = $1 AND id = $2
                    RETURNING id
                    '''
                    if params:
                        sub_upd_id = await self.conn.fetchval(upd_query, user_id, item.user_sub_id, *params)
                        upd_sub_ids.append(sub_upd_id)
                        log_event(
                            f'Обновили параметры подписки пользователя | user_sub_id: \033[33m{item.user_sub_id}\033[0m; upd_params: \033[34m{list(zip(updates, params))}\033[0m'
                        )

            "Вставка (выполняется последней, после освобождения constraint через DELETE)"
            if add_subs:
                requested_plan_ids = sorted({item.sub_plan_id for item in add_subs})
                available_rows = await self.conn.fetch(
                    'SELECT id FROM sub_plans WHERE id = ANY($1::integer[]) AND NOT is_deleted ORDER BY id FOR SHARE',
                    requested_plan_ids,
                )
                available_ids = {row['id'] for row in available_rows}
                missing_ids = [pid for pid in requested_plan_ids if pid not in available_ids]
                if missing_ids:
                    raise LookupError(f'Тарифный план не найден или архивирован: {missing_ids}')

                log_event(f'\033[34m{add_subs[0].model_dump()}\033[0m', level='DEBUG')
                "Явная распаковка полей для соответствия порядку в UNNEST"
                (
                    order_ids,
                    sub_plan_ids,
                    is_actives,
                    is_limiteds,
                    exp_dates,
                    traf_ud_mb,
                    inf_traf,
                    b64_ids,
                    uuids,
                    inf_exp,
                    traf_ld_mb,
                    traf_u_mb,
                    traf_l_mb,
                    notes,
                ) = zip(
                    *[
                        (
                            item.order_id,
                            item.sub_plan_id,
                            item.is_active,
                            item.is_limited,
                            item.expire_date,
                            item.traffic_used_day_mb,
                            item.infinite_traffic,
                            item.b64_id,
                            item.uuid,
                            item.infinite_expire,
                            item.traffic_limit_day_mb,
                            item.traffic_used_mb,
                            item.traffic_limit_mb,
                            item.note,
                        )
                        for item in add_subs
                    ]
                )
                add_outbox_filter = '''
                JOIN users u ON u.id = sc.user_id
                WHERE sc.is_active = true
                  AND NOT sc.is_limited
                  AND NOT u.is_deleted
                  AND (sc.infinite_expire OR sc.expire_date > now())
                '''
                add_sub_ids = await self.conn.fetch(
                    query.format(edit_query=add_query, outbox_filter=add_outbox_filter),
                    CoreProtoActions.add,
                    VnodeRegStatuses.success,
                    order_ids,
                    sub_plan_ids,
                    is_actives,
                    is_limiteds,
                    exp_dates,
                    traf_ud_mb,
                    inf_traf,
                    b64_ids,
                    uuids,
                    inf_exp,
                    traf_ld_mb,
                    traf_u_mb,
                    traf_l_mb,
                    notes,
                    user_id,
                )
                # Извлекаем user_sub_id из JSON поля 'users' (массив пользователей на нодах)
                added_user_sub_ids = set([user['user_sub_id'] for node in add_sub_ids for user in node['users']])
                log_event(
                    f'Добавили новую подписку пользователю | user_sub_ids: \033[34m{added_user_sub_ids}\033[0m; user_id: \033[32m{user_id}\033[0m'
                )

        return deleted_subs, add_sub_ids, upd_sub_ids
