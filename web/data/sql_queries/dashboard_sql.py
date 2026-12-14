from asyncpg import Connection


class DashboardQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def summary(self):
        """Сводка по независимым агрегатам в одном снимке БД."""
        return await self.conn.fetchrow("""
            SELECT
              (SELECT json_build_object('total', count(*), 'active', count(*) FILTER (WHERE is_active))
               FROM nodes) AS nodes,
              (SELECT json_build_object('total', count(*), 'registered', count(*) FILTER (WHERE reg_status = 2),
                       'failed', count(*) FILTER (WHERE reg_status = 3), 'pending', count(*) FILTER (WHERE reg_status = 1))
               FROM nodes_protocols) AS vnodes,
              json_build_object('total', people.total, 'online', people.online,
                                'active_subs', subs.active, 'limited_subs', subs.limited) AS users,
              json_build_object('total_used_mb', subs.used, 'day_used_mb', subs.today) AS traffic,
              (SELECT json_build_object('pending_count', count(*), 'oldest_pending_at', min(created_at))
               FROM sub_nodes_outbox) AS outbox,
              (SELECT json_build_object('paid_24h', count(*), 'revenue_24h_kopecks', coalesce(sum(cost), 0))
               FROM pay_orders WHERE status = 2 AND timestamp BETWEEN now() - interval '24 hours' AND now()) AS orders
            FROM (SELECT count(*) AS total, count(*) FILTER (WHERE online_status = 3) AS online
                  FROM users WHERE NOT is_deleted) people
            CROSS JOIN (
                SELECT count(*) FILTER (WHERE s.is_active) AS active,
                       count(*) FILTER (WHERE s.is_limited) AS limited,
                       coalesce(sum(s.used_mb), 0) AS used, coalesce(sum(s.traffic_used_day_mb), 0) AS today
                FROM user_subs s JOIN users u ON u.id = s.user_id WHERE NOT u.is_deleted
            ) subs
        """)

    async def orders(self, last_id: int | None, limit: int):
        """Страница заказов от новых к старым."""
        return await self.conn.fetch(
            """
            SELECT id, user_id, status, cost, timestamp, ttl_days, traffic_limit_mb,
                   traffic_limit_day_mb, infinite_expire, infinite_traffic
            FROM pay_orders WHERE $1::bigint IS NULL OR id < $1
            ORDER BY id DESC LIMIT $2
        """,
            last_id,
            limit,
        )

    async def outbox(self, last_id: int | None, limit: int):
        """Необработанные события, начиная с самых старых."""
        return await self.conn.fetch(
            """
            SELECT id, user_sub_id, node_proto_id, operation, is_retried, created_at
            FROM sub_nodes_outbox WHERE $1::bigint IS NULL OR id > $1
            ORDER BY id LIMIT $2
        """,
            last_id,
            limit,
        )
