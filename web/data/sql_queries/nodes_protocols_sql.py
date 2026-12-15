from typing import Literal

from asyncpg import Connection, ForeignKeyViolationError, UniqueViolationError

from web.utils.anything import CoreProtoActions, VnodeRegStatuses


class NodesProtocolsQueries:
    """Запросы для работы с виртуальными нодами (протоколы на физических нодах)"""

    def __init__(self, conn: Connection):
        self.conn = conn

    async def get_all_protocols(
        self,
        node_id: int | None,
        tmp_id: int | None,
        reg_status: int | None,
        user_visible: bool | None,
        is_active: bool | None,
    ):
        """Вернуть виртуальные ноды всех серверов с признаком наличия конфиг-ссылки."""
        query = """
        SELECT np.id AS node_proto_id, np.node_id, n.title AS node_title,
               n.ip AS node_ip, n.private_ip AS node_private_ip, n.api_port,
               n.is_active AS node_is_active, np.tmp_id, pt.title AS template_title,
               np.title, np.proto_port, np.metrics_port, np.reg_status, np.user_visible,
               NULLIF(BTRIM(np.config_link), '') IS NOT NULL AS has_config_link
        FROM nodes_protocols np
        JOIN nodes n ON n.id = np.node_id
        LEFT JOIN proto_templates pt ON pt.id = np.tmp_id
        WHERE ($1::int IS NULL OR np.node_id = $1)
          AND ($2::int IS NULL OR np.tmp_id = $2)
          AND ($3::int IS NULL OR np.reg_status = $3)
          AND ($4::boolean IS NULL OR np.user_visible = $4)
          AND ($5::boolean IS NULL OR n.is_active = $5)
        ORDER BY np.node_id, np.id
        """
        return await self.conn.fetch(query, node_id, tmp_id, reg_status, user_visible, is_active)

    async def get_node_protocol(self, np_id: int):
        """Получить виртуальную ноду по ID"""
        query = """
        SELECT
            np.node_id, n.ip, n.private_ip, n.api_port, np.sub_node_address, np.proto_port,
            np.metrics_port, n.is_active, np.user_visible, np.title, np.config_link, np.config_path, n.title as node_title,
            np.created_at, np.constant_node_data_obj, np.reload_core_command,
            np.id AS node_proto_id, np.tmp_id, pt.title AS template_title, np.reg_status,
            np.metrics_command, np.service_name, np.updated_at
        FROM nodes_protocols np
        JOIN nodes n ON np.node_id = n.id
        LEFT JOIN proto_templates pt ON pt.id = np.tmp_id
        WHERE np.id = $1
        """
        return await self.conn.fetchrow(query, np_id)

    async def update_node_protocol(
        self,
        np_id: int,
        config_path: str | None = None,
        title: str | None = None,
        metrics_port: int | None = None,
        proto_port: int | None = None,
        sub_node_address: str | None | int = None,
        user_visible: bool | None = None,
        constant_node_data_obj: dict | None = None,
        reload_core_command: str | int | None = None,
        metrics_command: str | int | None = 0,
    ) -> tuple[int, str]:
        """
        Универсальное обновление виртуальной ноды

        Returns:
            tuple[status_code, message]
            - 200, 'Нода обновлена' - успех
            - 409, 'Конфликт портов...' - нарушение уникального индекса
            - 404, 'Виртуальная нода не найдена' - нода не существует
        """
        updates = []
        params: list[object] = []
        param_idx = 1

        if config_path is not None:
            updates.append(f"config_path = ${param_idx}")
            params.append(config_path)
            param_idx += 1

        if title is not None:
            updates.append(f"title = ${param_idx}")
            params.append(title)
            param_idx += 1

        if metrics_port is not None:
            updates.append(f"metrics_port = ${param_idx}")
            params.append(metrics_port)
            param_idx += 1

        if proto_port is not None:
            updates.append(f"proto_port = ${param_idx}")
            params.append(proto_port)
            param_idx += 1

        if sub_node_address != 0:
            updates.append(f"sub_node_address = ${param_idx}")
            params.append(sub_node_address)
            param_idx += 1

        if user_visible is not None:
            updates.append(f"user_visible = ${param_idx}")
            params.append(user_visible)
            param_idx += 1

        if constant_node_data_obj is not None:
            updates.append(f"constant_node_data_obj = ${param_idx}")
            params.append(constant_node_data_obj)
            param_idx += 1

        if reload_core_command != 0:
            updates.append(f"reload_core_command = ${param_idx}")
            params.append(reload_core_command)
            param_idx += 1

        if metrics_command != 0:
            updates.append(f"metrics_command = ${param_idx}")
            params.append(metrics_command)
            param_idx += 1

        if not updates:
            return 200, 'Нет полей для обновления'

        # Всегда обновляем updated_at
        updates.append("updated_at = NOW()")

        query = f"""
        UPDATE nodes_protocols SET {', '.join(updates)}
        WHERE id = ${param_idx}
        RETURNING id
        """
        params.append(np_id)

        try:
            result = await self.conn.fetchval(query, *params)
            if not result:
                return 404, 'Виртуальная нода не найдена'

            return 200, 'Виртуальная нода обновлена'

        except UniqueViolationError:
            return 409, 'Конфликт портов: какой-то из (metrics_port, proto_port) уже занят на этом сервере'

    async def delete_node_protocol(self, np_id: int):
        """Удалить протокол с ноды"""
        query = "DELETE FROM nodes_protocols WHERE id = $1"
        await self.conn.execute(query, np_id)

    async def get_node_for_file_edit(self, node_proto_id: int):
        query = '''
        SELECT n.node_name, np.title, n.ip, n.private_ip, n.api_port, n.is_active, np.user_visible, np.metrics_port, 
               np.proto_port, np.config_path, np.constant_node_data_obj,
               pt.config2json_script, pt.json2config_script, pt.conf_converter_libs, pt.url_tmp
        FROM nodes_protocols np 
        JOIN nodes n ON np.node_id = n.id
        JOIN proto_templates pt ON np.tmp_id = pt.id
        WHERE np.id = $1
        '''  # noqa: W291
        return await self.conn.fetchrow(query, node_proto_id)

    async def get_node_for_config_file(self, node_proto_id: int):
        query = '''
        SELECT n.node_name, np.title, n.ip, n.private_ip, n.api_port, n.is_active,
               np.config_path, pt.url_tmp
        FROM nodes_protocols np
        JOIN nodes n ON np.node_id = n.id
        JOIN proto_templates pt ON np.tmp_id = pt.id
        WHERE np.id = $1
        '''
        return await self.conn.fetchrow(query, node_proto_id)

    async def update_config_link(self, node_proto_id: int, sub_ready_link: str):
        query = 'UPDATE nodes_protocols SET updated_at = NOW(), config_link = $2 WHERE id = $1'
        await self.conn.execute(query, node_proto_id, sub_ready_link)

    async def get_core_proto_deps_by_user_sub(
        self, user_uuid: str, user_sub_id: int, node_proto_id: int, operation: Literal['add', 'delete']
    ):
        query = '''
        WITH outbox_insert AS (
            INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id) 
            SELECT $1, $2, $3, np.id
            FROM nodes_protocols np
            JOIN nodes n ON n.id = np.node_id AND n.is_active = true
            JOIN user_subs us ON us.id = $2
            WHERE np.id = $4 AND np.reg_status = $5
            RETURNING id, node_proto_id
        )
        SELECT np.id AS node_proto_id, n.private_ip, n.api_port, np.metrics_port,
               pt.required_user_data_obj, pt.constant_user_data_obj,
               pt.bulk_delete_script_custom_params, pt.bulk_add_script_custom_params,
               oi.id AS event_id, np.constant_node_data_obj
        FROM nodes_protocols np
        JOIN nodes n ON np.node_id = n.id AND n.is_active = true
        JOIN proto_templates pt ON np.tmp_id = pt.id
        JOIN outbox_insert oi ON oi.node_proto_id = np.id
        WHERE np.id = $4 AND np.reg_status = $5
        '''  # noqa: W291
        return await self.conn.fetchrow(
            query, user_uuid, user_sub_id, CoreProtoActions.name2id[operation], node_proto_id, VnodeRegStatuses.success
        )

    async def reserve_place(
        self,
        peer: str,
        tmp_id,
        node_id,
        title,
        metrics_port,
        proto_port,
        config_path,
        constant_node_data_obj,
        sub_node_address,
        metrics_command,
        reload_core_command,
    ):
        if constant_node_data_obj is None:
            constant_node_data_obj = {}

        query = '''
        INSERT INTO nodes_protocols (tmp_id, node_id, title, config_path, metrics_port, proto_port, sub_node_address, reload_core_command, metrics_command, constant_node_data_obj)
        SELECT $1, n.id, $3, $4, $5, $6, $7, $8, $9, $10
        FROM nodes n WHERE n.id=$2 AND n.private_ip=$11 FOR SHARE
        RETURNING id, title
        '''
        try:
            vnode = await self.conn.fetchrow(
                query,
                tmp_id,
                node_id,
                title,
                config_path,
                metrics_port,
                proto_port,
                sub_node_address,
                reload_core_command,
                metrics_command,
                constant_node_data_obj,
                peer,
            )
            return vnode is not None, vnode
        except ForeignKeyViolationError:
            return False, None

    async def confirm_place(
        self,
        peer: str,
        node_proto_id: int,
        status: int,
        title: str | None,
        constant_node_data_obj: dict | None | int,
        reload_core_command: str | None,
        metrics_command: str | None,
        config_path: str | None,
        service_name: str | None,
    ):
        if constant_node_data_obj is None:
            constant_node_data_obj = {}

        updates = []
        params = []
        param_idx = 1

        if config_path is not None:
            updates.append(f"config_path = ${param_idx}")
            params.append(config_path)
            param_idx += 1

        if status is not None:
            updates.append(f"reg_status = ${param_idx}")
            params.append(status)
            param_idx += 1

        if title is not None:
            updates.append(f"title = ${param_idx}")
            params.append(title)
            param_idx += 1

        if reload_core_command is not None:
            updates.append(f"reload_core_command = ${param_idx}")
            params.append(reload_core_command)
            param_idx += 1

        if metrics_command is not None:
            updates.append(f"metrics_command = ${param_idx}")
            params.append(metrics_command)
            param_idx += 1

        if service_name is not None:
            updates.append(f"service_name = ${param_idx}")
            params.append(service_name)
            param_idx += 1

        if constant_node_data_obj != 0:
            updates.append(f"constant_node_data_obj = ${param_idx}")
            params.append(constant_node_data_obj)
            param_idx += 1

        updates.append("updated_at = NOW()")
        query = f"""
        UPDATE nodes_protocols SET {', '.join(updates)}
        WHERE id = ${param_idx}
          AND node_id = (SELECT id FROM nodes WHERE private_ip = ${param_idx + 1} FOR SHARE)
        RETURNING id
        """
        params.append(node_proto_id)
        params.append(peer)

        vnode = await self.conn.fetchval(query, *params)
        return vnode
