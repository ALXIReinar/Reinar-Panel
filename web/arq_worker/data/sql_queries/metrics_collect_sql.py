from asyncpg import Connection

from web.arq_worker.utils.anything import CoreProtoActions, UserStatuses, VnodeRegStatuses


class MetricsQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def get_all_nodes_for_metrics_cron(self):
        query = '''
        SELECT np.id, n.ip, n.private_ip, n.api_port, np.metrics_port
        FROM nodes n
        JOIN nodes_protocols np ON np.node_id = n.id AND np.reg_status = $1
        WHERE n.is_active = true AND np.metrics_port IS NOT NULL
        '''
        return await self.conn.fetch(query, VnodeRegStatuses.success)

    async def last_ack(self, node_id: int) -> str | None:
        """Последняя порция, зафиксированная вместе с начислением."""
        return await self.conn.fetchval('SELECT metrics_ack FROM nodes_protocols WHERE id=$1', node_id)

    async def accept_batch(self, node_id: int, previous_ack: str | None, batch_id: str, traffic: list[dict]):
        """Только один опрос может продвинуть один и тот же ACK, в том числе для пустой порции."""
        # PostgreSQL 16. FOR UPDATE возвращает актуальную версию после ожидания
        # конкурента. Сохраняем прежний флаг отдельно для RETURNING единственного UPDATE.
        query = """
        WITH accepted AS (
            UPDATE nodes_protocols SET metrics_ack=$3
            WHERE id=$1 AND metrics_ack IS NOT DISTINCT FROM $2 AND metrics_ack IS DISTINCT FROM $3
            RETURNING id
        ), deltas AS (
            SELECT t.user_sub_id, SUM(t.total_mb_used)::bigint AS mb
            FROM accepted CROSS JOIN jsonb_to_recordset($4::jsonb) AS t(user_sub_id bigint, total_mb_used bigint)
            WHERE t.total_mb_used > 0
            GROUP BY t.user_sub_id
        ), locked AS MATERIALIZED (
            SELECT s.id, s.is_limited AS was_limited, s.used_mb+d.mb AS total_mb,
                   s.traffic_used_day_mb+d.mb AS day_mb
            FROM deltas d JOIN user_subs s ON s.id=d.user_sub_id
            WHERE s.is_active
            ORDER BY s.id FOR UPDATE OF s
        ), metered AS (
            UPDATE user_subs s
            SET used_mb=l.total_mb, traffic_used_day_mb=l.day_mb,
                is_limited=CASE WHEN NOT l.was_limited AND NOT u.is_deleted AND NOT s.infinite_traffic
                    AND (l.total_mb >= s.used_mb_limit OR l.day_mb >= s.traffic_limit_day)
                    THEN true ELSE l.was_limited END
            FROM locked l, users u
            WHERE s.id=l.id AND u.id=s.user_id
            RETURNING s.id, s.user_id, s.uuid, s.sub_plan_id, s.is_limited AND NOT l.was_limited AS blocked
        ), online AS (
            UPDATE users SET online_status=$5, updated_at=NOW()
            WHERE id IN (SELECT user_id FROM metered)
        )
        INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id)
        SELECT m.uuid, m.id, $6, v.node_proto_id
        FROM metered m JOIN vnodes_sub_plans v ON v.sub_plan_id=m.sub_plan_id
        JOIN nodes_protocols np ON np.id=v.node_proto_id AND np.reg_status=$7
        JOIN nodes n ON n.id=np.node_id AND n.is_active=true
        WHERE m.blocked
        RETURNING id
        """
        return await self.conn.fetch(
            query,
            node_id,
            previous_ack,
            batch_id,
            traffic,
            UserStatuses.online,
            CoreProtoActions.delete,
            VnodeRegStatuses.success,
        )

    async def mark_stale_users_offline(self, threshold_minutes: int) -> int:
        """Переводит пользователей без свежего трафика из online в offline."""
        query = """
        WITH updated AS (
            UPDATE users
            SET online_status = $1
            WHERE online_status = $2
              AND updated_at < NOW() - make_interval(mins => $3)
            RETURNING id
        )
        SELECT COUNT(*)::int FROM updated
        """
        return await self.conn.fetchval(query, UserStatuses.offline, UserStatuses.online, threshold_minutes)
