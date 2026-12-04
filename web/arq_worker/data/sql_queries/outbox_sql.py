from asyncpg import Connection

from web.arq_worker.utils.anything import VnodeRegStatuses


class OutboxQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def get_current_events(self, event_ids: list[int]):
        """Возвращает незакрытые актуальные события и удаляет перечисленные устаревшие."""
        if not event_ids:
            return []
        query = '''
        WITH superseded AS (
            DELETE FROM sub_nodes_outbox o
            USING sub_node_operation_revisions r
            WHERE o.id = ANY($1)
              AND (r.node_proto_id, r.user_sub_id) = (o.node_proto_id, o.user_sub_id)
              AND r.event_id <> o.id
        )
        SELECT o.id AS event_id, o.node_proto_id, o.user_sub_id, o.user_uuid, o.operation, r.revision
        FROM sub_nodes_outbox o
        JOIN sub_node_operation_revisions r
          ON (r.node_proto_id, r.user_sub_id, r.event_id) = (o.node_proto_id, o.user_sub_id, o.id)
        WHERE o.id = ANY($1)
        '''
        return await self.conn.fetch(query, event_ids)

    async def get_stuck_actions_by_chronology(self):
        query = '''
        WITH superseded AS (
            DELETE FROM sub_nodes_outbox o
            USING sub_node_operation_revisions r
            WHERE (r.node_proto_id, r.user_sub_id) = (o.node_proto_id, o.user_sub_id)
              AND r.event_id <> o.id
              AND o.created_at < now() - interval '1 hour'
        ),
        retrieve_upd AS (
            UPDATE sub_nodes_outbox o
            SET is_retried = true 
            FROM sub_node_operation_revisions r
            WHERE (r.node_proto_id, r.user_sub_id, r.event_id) = (o.node_proto_id, o.user_sub_id, o.id)
              AND o.is_retried = false AND o.created_at < now() - interval '1 hour'
            RETURNING o.id AS event_id, o.user_uuid, o.user_sub_id, o.operation, o.node_proto_id
        ),
        -- Группируем ТОЛЬКО по ноде. Операции сохраняем в хронологическом порядке.
        pre_agg_events AS (
            SELECT 
                node_proto_id, 
                json_agg(
                    json_build_object(
                        'event_id', event_id,
                        'uuid', user_uuid,
                        'user_sub_id', user_sub_id,
                        'operation', operation
                    ) ORDER BY event_id ASC
                ) AS events_timeline
            FROM retrieve_upd
            GROUP BY node_proto_id
        )
        -- Финальный SELECT. 
        -- Без GROUP BY, получаем ровно 1 строку на комбинацию (Нода + Тип операции)
        SELECT pae.node_proto_id, n.private_ip, n.api_port, np.metrics_port,
               pt.required_user_data_obj, pt.constant_user_data_obj,
               pt.bulk_add_script_custom_params, pt.bulk_delete_script_custom_params,
               pae.events_timeline, np.constant_node_data_obj
        FROM pre_agg_events pae
        JOIN nodes_protocols np ON np.id = pae.node_proto_id AND np.reg_status = $1
        JOIN nodes n ON np.node_id = n.id AND n.is_active = true
        JOIN proto_templates pt ON np.tmp_id = pt.id
        '''  # noqa: W291
        return await self.conn.fetch(query, VnodeRegStatuses.success)
