from asyncpg import Connection, ForeignKeyViolationError

from web.schemas.sub_plan_schema import OfferCreate, SubPlanUpdateSchema
from web.utils.anything import CoreProtoActions, VnodeRegStatuses
from web.utils.logger_config import log_event


class OfferNotFoundError(Exception):
    """Оффер отсутствует в указанном плане."""


class SubPlansQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def create(self, title: str):
        """Создание группы подписок"""
        query = """
        INSERT INTO sub_plans (title, position) 
        VALUES ($1, COALESCE((SELECT MAX(position) FROM sub_plans), 0) + 1) 
        ON CONFLICT DO NOTHING 
        RETURNING id
        """  # noqa: W291
        return await self.conn.fetchval(query, title)

    async def create_offer(self, plan_id: int, offer: OfferCreate) -> int:
        """Создаёт оффер и возвращает его идентификатор."""
        query = """
        INSERT INTO sub_plan_offers (sub_plan_id, ttl_days, cost, traffic_limit_day_mb, traffic_limit_mb,
                                     infinite_traffic, infinite_expire, is_active, position)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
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
        DELETE FROM sub_plan_offers WHERE sub_plan_id = $1 AND id = $2 RETURNING id
        """
        return await self.conn.fetchval(query, plan_id, offer_id) is not None

    async def update(self, plan_id: int, body: SubPlanUpdateSchema) -> int | None:
        """Атомарно меняет план и офферы. Возвращает число обновлений или None для отсутствующего плана."""
        async with self.conn.transaction():
            fields = body.model_dump(exclude={"offers"}, exclude_none=True)
            if fields:
                assignments = ", ".join(f"{key} = ${i}" for i, key in enumerate(fields, 2))
                query = f"UPDATE sub_plans SET {assignments} WHERE id = $1 RETURNING id"
            else:
                query = "SELECT id FROM sub_plans WHERE id = $1 FOR UPDATE"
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

    async def attach_vnodes(self, sub_plan_id: int, node_proto_ids: list[int]):
        """Привязать виртуальные ноды к группе"""
        if not node_proto_ids:
            return 0

        query = """
        INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id)
        SELECT $1, UNNEST($2::integer[])
        ON CONFLICT (sub_plan_id, node_proto_id) DO NOTHING
        RETURNING id
        """
        try:
            result = await self.conn.fetch(query, sub_plan_id, node_proto_ids)
            return 200, f"Успешно прикрепили {len(result)} нод к тарифному плану"
        except ForeignKeyViolationError as e:
            return 404, f"Некоторые ноды не существуют: {e}"

    async def detach_vnodes(self, sub_plan_id: int, node_proto_ids: list[int]):
        """Отвязать виртуальные ноды от группы"""
        if not node_proto_ids:
            return 0

        query = (
            "DELETE FROM vnodes_sub_plans WHERE sub_plan_id = $1 AND node_proto_id = ANY($2) RETURNING node_proto_id"
        )
        result = await self.conn.fetch(query, sub_plan_id, node_proto_ids)

        inp_nodes_len = len(node_proto_ids)
        if len(result) != inp_nodes_len:
            return (
                409,
                f"Некоторые ноды не были откреплены. successful_detache: {[rec['node_proto_id'] for rec in result]}",
            )
        return 200, f'Успешно открепили ноды ({inp_nodes_len})'

    async def delete(self, plan_id: int):
        """Удаление группы подписок (CASCADE удалит связи в vnodes_sub_plans)"""
        query = "DELETE FROM sub_plans WHERE id = $1"
        await self.conn.execute(query, plan_id)

    async def all(self, limit: int, offset: int):
        """Получить список всех групп подписок"""
        query = """
        SELECT sp.id, sp.title, sp.is_active,
               COUNT(DISTINCT vsp.id) AS sub_nodes_count, COUNT(DISTINCT spo.id) AS offers_count
        FROM sub_plans sp
        LEFT JOIN vnodes_sub_plans vsp ON vsp.sub_plan_id = sp.id 
        LEFT JOIN sub_plan_offers spo ON sp.id = spo.sub_plan_id
        GROUP BY sp.id
        LIMIT $1 OFFSET $2
        """  # noqa: W291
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
            COALESCE(pv.vnodes_json, '[]'::json) AS vnodes,
            COALESCE(po.offers_json, '[]'::json) AS offers
        FROM sub_plans sp
        LEFT JOIN plan_vnodes pv ON pv.sub_plan_id = sp.id
        LEFT JOIN plan_offers po ON po.sub_plan_id = sp.id
        WHERE sp.id = $1
        """  # noqa: W291
        return await self.conn.fetchrow(query, plan_id)

    async def edit_vnodes_set(self, sub_plan_id: int, add_vnodes, remove_vnodes) -> tuple[list[int], list[int]]:
        """
        Сначала обновление связей, затем оутбокс для удаления
        """
        query = """
        WITH locations_edit AS (
            {edit_query}
            RETURNING sub_plan_id, node_proto_id
        )
        INSERT INTO sub_nodes_outbox (user_uuid, operation, user_sub_id, node_proto_id)
        SELECT us.uuid, $3, us.id, le.node_proto_id
        FROM user_subs us
        JOIN locations_edit le ON le.sub_plan_id = us.sub_plan_id
        JOIN nodes_protocols np ON np.id = le.node_proto_id AND np.reg_status = $4
        JOIN nodes n ON n.id = np.node_id AND n.is_active = true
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
