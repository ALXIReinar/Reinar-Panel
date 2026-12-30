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

    async def outbox(
        self,
        last_id: int | None,
        limit: int,
        *,
        user_sub_id: int | None = None,
        node_proto_id: int | None = None,
        operation: int | None = None,
        is_retried: bool | None = None,
        sort_dir: str = 'asc',
    ):
        """Необработанные события с серверными фильтрами и сортировкой по ID."""
        # Строгий allowlist направлений курсора и сортировки по o.id для sub_nodes_outbox.
        outbox_sort_clause: dict[str, tuple[str, str]] = {
            'asc': ('>', 'ASC'),
            'desc': ('<', 'DESC'),
        }
        cmp_op, order_dir = outbox_sort_clause.get(sort_dir, outbox_sort_clause['asc'])
        return await self.conn.fetch(
            f"""
            SELECT o.id, o.user_sub_id, us.user_id, o.node_proto_id, o.operation, o.is_retried,
                   o.retry_count, o.next_retry_at, o.last_error, o.created_at
            FROM sub_nodes_outbox o
            LEFT JOIN user_subs us ON us.id = o.user_sub_id
            WHERE ($1::bigint IS NULL OR o.id {cmp_op} $1)
              AND ($3::bigint IS NULL OR o.user_sub_id = $3)
              AND ($4::integer IS NULL OR o.node_proto_id = $4)
              AND ($5::smallint IS NULL OR o.operation = $5)
              AND ($6::boolean IS NULL OR COALESCE(o.is_retried, false) = $6)
            ORDER BY o.id {order_dir}
            LIMIT $2
        """,
            last_id,
            limit,
            user_sub_id,
            node_proto_id,
            operation,
            is_retried,
        )
