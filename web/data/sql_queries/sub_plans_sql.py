from asyncpg import Connection

from web.schemas.sub_plan_schema import OfferCreate, SubPlanUpdateSchema
from web.utils.anything import CoreProtoActions, VnodeRegStatuses
from web.utils.logger_config import log_event


class OfferNotFoundError(Exception):
    """Оффер отсутствует в указанном плане."""


class SubPlansQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def create(self, title: str):
        """Создание группы подписок
        TODO: position настроить так, чтобы "имел значение" только при is_active = true, в противном случае не учитывался
        - Хотелось бы убрать конструкцию COALESCE((SELECT MAX(position) FROM sub_plans WHERE NOT is_deleted), 0) + 1)
        """
        query = """
        INSERT INTO sub_plans (title, position) 
        VALUES ($1, COALESCE((SELECT MAX(position) FROM sub_plans WHERE NOT is_deleted), 0) + 1)
        ON CONFLICT DO NOTHING 
        RETURNING id
        """  # noqa: W291
        return await self.conn.fetchval(query, title)

    async def create_offer(self, plan_id: int, offer: OfferCreate) -> int | None:
        """Создаёт оффер и возвращает его идентификатор."""
        query = """
        INSERT INTO sub_plan_offers (sub_plan_id, ttl_days, cost, traffic_limit_day_mb, traffic_limit_mb,
                                     infinite_traffic, infinite_expire, is_active, position)
        SELECT id, $2, $3, $4, $5, $6, $7, $8, $9 FROM sub_plans WHERE id=$1 AND NOT is_deleted FOR SHARE
        RETURNING id
        """
        return await self.conn.fetchval(
            query,
            plan_id,
            offer.ttl_days,
            offer.cost,
            offer.traffic_limit_day_mb,
            offer.traffic_limit_mb,
            offer.infinite_traffic,
            offer.infinite_expire,
            offer.is_active,
            offer.position,
        )

    async def delete_offer(self, plan_id: int, offer_id: int) -> bool:
        """Удаляет только оффер указанного плана и сообщает, нашлась ли строка."""
        query = """
        DELETE FROM sub_plan_offers WHERE sub_plan_id = $1 AND id = $2
        AND EXISTS (SELECT FROM sub_plans WHERE id=$1 AND NOT is_deleted FOR SHARE) RETURNING id
        """
        return await self.conn.fetchval(query, plan_id, offer_id) is not None

    async def update(self, plan_id: int, body: SubPlanUpdateSchema) -> int | None:
        """Атомарно меняет план и офферы. Возвращает число обновлений или None для отсутствующего плана."""
        async with self.conn.transaction():
            fields = body.model_dump(exclude={"offers"}, exclude_none=True)
            if fields:
                assignments = ", ".join(f"{key} = ${i}" for i, key in enumerate(fields, 2))
                query = f"UPDATE sub_plans SET {assignments} WHERE id = $1 AND NOT is_deleted RETURNING id"
            else:
                query = "SELECT id FROM sub_plans WHERE id = $1 AND NOT is_deleted FOR UPDATE"
            if await self.conn.fetchval(query, plan_id, *fields.values()) is None:
                return None

            count = 0
            for offer in body.offers:
                changes = {
                    key: value
                    for key, value in offer.model_dump(exclude_unset=True, exclude={"offer_id"}).items()
                    if value is not None or key in {"traffic_limit_day_mb", "traffic_limit_mb", "position"}
                }
                if changes:
                    assignments = ", ".join(f"{key} = ${i}" for i, key in enumerate(changes, 3))
                    query = f"""
                    UPDATE sub_plan_offers SET {assignments}
                    WHERE sub_plan_id = $1 AND id = $2 RETURNING id
                    """
                else:
                    query = "SELECT id FROM sub_plan_offers WHERE sub_plan_id = $1 AND id = $2"
                if await self.conn.fetchval(query, plan_id, offer.offer_id, *changes.values()) is None:
                    raise OfferNotFoundError(offer.offer_id)
                if changes:
                    count += 1
            return count

    async def delete(self, plan_id: int):
        """Скрываем тариф, сохраняя офферы и обслуживание подписок."""
        query = "UPDATE sub_plans SET is_deleted=true WHERE id=$1 AND NOT is_deleted"
        await self.conn.execute(query, plan_id)

    async def all(self, limit: int, offset: int, order_by: str = 'position', order_dir: str = 'asc'):
        """Получить список всех групп подписок с витринными данными (офферы, локации, активные подписки)."""
        plans_order_by: dict[tuple[str, str], tuple[str, str]] = {
            ('position', 'asc'): ('sp.position ASC NULLS LAST, sp.id ASC', 'pp.position ASC NULLS LAST, pp.id ASC'),
            ('position', 'desc'): ('sp.position DESC NULLS LAST, sp.id ASC', 'pp.position DESC NULLS LAST, pp.id ASC'),
            ('is_active', 'asc'): (
                'sp.is_active ASC, sp.position ASC NULLS LAST, sp.id ASC',
                'pp.is_active ASC, pp.position ASC NULLS LAST, pp.id ASC',
            ),
            ('is_active', 'desc'): (
                'sp.is_active DESC, sp.position ASC NULLS LAST, sp.id ASC',
                'pp.is_active DESC, pp.position ASC NULLS LAST, pp.id ASC',
            ),
            ('id', 'asc'): ('sp.id ASC', 'pp.id ASC'),
            ('id', 'desc'): ('sp.id DESC', 'pp.id DESC'),
        }

        cte_order, outer_order = plans_order_by.get(
            (order_by, order_dir),
            plans_order_by[('position', 'asc')],
        )
        query = f"""
        WITH page_plans AS (
            SELECT sp.id, sp.title, sp.description, sp.is_active, sp.position, sp.hide_config_settings
            FROM sub_plans sp
            WHERE NOT sp.is_deleted
            ORDER BY {cte_order}
            LIMIT $1 OFFSET $2
        ),
        plan_offers AS (
            SELECT spo.sub_plan_id,
                   COUNT(*)::int AS offers_count,
                   json_agg(
                       json_build_object(
                           'offer_id', spo.id,
                           'cost', spo.cost,
                           'ttl_days', spo.ttl_days,
                           'traffic_limit_day_mb', spo.traffic_limit_day_mb,
                           'traffic_limit_mb', spo.traffic_limit_mb,
                           'infinite_traffic', spo.infinite_traffic,
                           'infinite_expire', spo.infinite_expire,
                           'is_active', spo.is_active,
                           'position', spo.position
                       ) ORDER BY spo.position ASC NULLS LAST, spo.id ASC
                   ) AS offers_json
            FROM sub_plan_offers spo
            JOIN page_plans pp ON pp.id = spo.sub_plan_id
            GROUP BY spo.sub_plan_id
        ),
        plan_locations AS (
            SELECT vsp.sub_plan_id,
                   COUNT(*)::int AS sub_nodes_count,
                   json_agg(
                       json_build_object(
                           'node_proto_id', vsp.node_proto_id,
                           'title', np.title,
                           'country_code', n.country_code
                       ) ORDER BY np.id ASC
                   ) AS locations_json
            FROM vnodes_sub_plans vsp
            JOIN page_plans pp ON pp.id = vsp.sub_plan_id
            JOIN nodes_protocols np ON np.id = vsp.node_proto_id
            JOIN nodes n ON n.id = np.node_id
            GROUP BY vsp.sub_plan_id
        ),
        plan_active_subs AS (
            SELECT us.sub_plan_id, COUNT(*)::int AS active_subs_count
            FROM user_subs us
            JOIN page_plans pp ON pp.id = us.sub_plan_id
            JOIN users u ON u.id = us.user_id AND NOT u.is_deleted
            WHERE us.is_active = true
            GROUP BY us.sub_plan_id
        )
        SELECT pp.id,
               pp.title,
               pp.description,
               pp.is_active,
               pp.position,
               pp.hide_config_settings,
               COALESCE(pl.sub_nodes_count, 0) AS sub_nodes_count,
               COALESCE(po.offers_count, 0) AS offers_count,
               COALESCE(pas.active_subs_count, 0) AS active_subs_count,
               COALESCE(po.offers_json, '[]'::json) AS offers,
               COALESCE(pl.locations_json, '[]'::json) AS locations
        FROM page_plans pp
        LEFT JOIN plan_offers po ON po.sub_plan_id = pp.id
        LEFT JOIN plan_locations pl ON pl.sub_plan_id = pp.id
        LEFT JOIN plan_active_subs pas ON pas.sub_plan_id = pp.id
        ORDER BY {outer_order}
        """
        return await self.conn.fetch(query, limit, offset)

    async def get_by_id(self, plan_id: int):
        """Получить одну группу подписок с привязанными виртуальными нодами"""
        query = """
        WITH plan_vnodes AS (
            SELECT 
                vsp.sub_plan_id,
                json_agg(
                    json_build_object( 
                        'link_id', vsp.id, 
                        'node_proto_id', vsp.node_proto_id,
                        'node_id', np.node_id,
                        'proto_id', np.tmp_id,
                        'proto_title', np.title,
                        'config_link', np.config_link,
                        'node_title', n.title,
                        'node_ip', n.ip,
                        'country_code', n.country_code,
                        'constant_node_data_obj', np.constant_node_data_obj
                    )
                ) AS vnodes_json
            FROM vnodes_sub_plans vsp
            LEFT JOIN nodes_protocols np ON np.id = vsp.node_proto_id
            LEFT JOIN nodes n ON n.id = np.node_id
            WHERE vsp.sub_plan_id = $1
            GROUP BY vsp.sub_plan_id
        ),
        plan_offers AS (
            SELECT 
                spo.sub_plan_id,
                json_agg(
                    json_build_object(
                        'offer_id', spo.id,
                        'cost', spo.cost,
                        'ttl_days', spo.ttl_days,
                        'traffic_limit_day_mb', spo.traffic_limit_day_mb,
                        'traffic_limit_mb', spo.traffic_limit_mb,
                        'traffic_day_limit', spo.traffic_limit_day_mb,
                        'traffic_limit', spo.traffic_limit_mb,
                        'infinite_expire', spo.infinite_expire,
                        'infinite_traffic', spo.infinite_traffic,
                        'position', spo.position,
                        'is_active', spo.is_active
                    )
                ) AS offers_json
            FROM sub_plan_offers spo
            WHERE spo.sub_plan_id = $1
            GROUP BY spo.sub_plan_id
        )
        SELECT 
            sp.id AS sub_plan_id, 
            sp.title, 
            sp.description, 
            sp.is_active, 
            sp.position,
            sp.hide_config_settings,
            COALESCE(pv.vnodes_json, '[]'::json) AS vnodes,
            COALESCE(po.offers_json, '[]'::json) AS offers
        FROM sub_plans sp
        LEFT JOIN plan_vnodes pv ON pv.sub_plan_id = sp.id
        LEFT JOIN plan_offers po ON po.sub_plan_id = sp.id
        WHERE sp.id = $1 AND NOT sp.is_deleted
        """  # noqa: W291
        return await self.conn.fetchrow(query, plan_id)

    async def edit_vnodes_set(self, sub_plan_id: int, add_vnodes, remove_vnodes) -> tuple[list[int], list[int]] | None:
        """Блокируем доступный план на время обеих операций со связями."""
        query = """
        WITH locations_edit AS (
            {edit_query}
            RETURNING sub_plan_id, node_proto_id
        )
        INSERT INTO sub_nodes_outbox (user_uuid, operation, user_sub_id, node_proto_id)
        SELECT us.uuid, $3, us.id, le.node_proto_id
        FROM user_subs us
        JOIN users u ON u.id = us.user_id
        JOIN locations_edit le ON le.sub_plan_id = us.sub_plan_id
        JOIN nodes_protocols np ON np.id = le.node_proto_id AND np.reg_status = $4
        JOIN nodes n ON n.id = np.node_id AND n.is_active = true
        WHERE us.is_active = true
          AND NOT us.is_limited
          AND NOT u.is_deleted
          AND (us.infinite_expire OR us.expire_date > now())
        RETURNING sub_nodes_outbox.id
        """
        query_add = """
        INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) 
        SELECT $1, np_id FROM UNNEST($2::integer[]) AS t(np_id)
        ON CONFLICT DO NOTHING
        """  # noqa: W291
        query_remove = """
        DELETE FROM vnodes_sub_plans WHERE sub_plan_id = $1 AND node_proto_id = ANY($2)
        """

        async with self.conn.transaction():
            if not await self.conn.fetchval(
                'SELECT id FROM sub_plans WHERE id=$1 AND NOT is_deleted FOR UPDATE', sub_plan_id
            ):
                return None

            "Прикрепляем локации"
            add_outbox_ids = []
            if add_vnodes:
                add_outbox_ids = await self.conn.fetch(
                    query.format(edit_query=query_add),
                    sub_plan_id,
                    add_vnodes,
                    CoreProtoActions.add,
                    VnodeRegStatuses.success,
                )
                log_event(
                    f'К тарифному плану добавлены ноды | sub_plan_id: \033[34m{sub_plan_id}\033[0m; node_proto_ids: \033[33m{add_vnodes}\033[0m; total_adds: \033[32m{len(add_outbox_ids)}\033[0m'
                )

            "Открепляем локации"
            remove_outbox_ids = []
            if remove_vnodes:
                remove_outbox_ids = await self.conn.fetch(
                    query.format(edit_query=query_remove),
                    sub_plan_id,
                    remove_vnodes,
                    CoreProtoActions.delete,
                    VnodeRegStatuses.success,
                )
                log_event(
                    f'Из тарифного плана удалены ноды | sub_plan_id: \033[35m{sub_plan_id}\033[0m; node_proto_ids: \033[32m{remove_vnodes}\033[0m; total_dels: \033[31m{len(remove_outbox_ids)}\033[0m'
                )

            return [rec['id'] for rec in add_outbox_ids], [rec['id'] for rec in remove_outbox_ids]
