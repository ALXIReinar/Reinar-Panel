import asyncio

from asyncpg import Connection, Pool

from web.utils.anything import wildcard_to_ilike


class SearchQueries:
    """Лёгкий объединённый поиск для Command Palette (Ctrl+K)."""

    def __init__(self, conn: Connection):
        self.conn = conn

    async def search_all(self, pool: Pool, q: str, limit: int = 5) -> dict:
        like = wildcard_to_ilike(q.strip())

        async def _fetch(query: str):
            async with pool.acquire() as conn:
                return await conn.fetch(query, like, limit)

        instances_sql = """
            SELECT np.id, np.title, n.title AS node_title, np.proto_port, np.reg_status
            FROM nodes_protocols np
            JOIN nodes n ON n.id = np.node_id
            WHERE np.title ILIKE $1 ESCAPE '\\'
               OR n.title ILIKE $1 ESCAPE '\\'
               OR COALESCE(np.proto_port::text, '') ILIKE $1 ESCAPE '\\'
            ORDER BY np.id DESC
            LIMIT $2
        """
        nodes_sql = """
            SELECT id, title, ip, country_code, is_active
            FROM nodes
            WHERE title ILIKE $1 ESCAPE '\\'
               OR ip ILIKE $1 ESCAPE '\\'
               OR COALESCE(country_code, '') ILIKE $1 ESCAPE '\\'
            ORDER BY id DESC
            LIMIT $2
        """
        users_sql = """
            SELECT id, tg_username, tg_id, online_status
            FROM users
            WHERE NOT is_deleted
              AND (tg_username ILIKE $1 ESCAPE '\\' OR COALESCE(tg_id::text, '') ILIKE $1 ESCAPE '\\')
            ORDER BY id DESC
            LIMIT $2
        """
        plans_sql = """
            SELECT id, title, is_active
            FROM sub_plans
            WHERE NOT is_deleted
              AND (title ILIKE $1 ESCAPE '\\' OR COALESCE(description, '') ILIKE $1 ESCAPE '\\')
            ORDER BY position ASC NULLS LAST, id ASC
            LIMIT $2
        """
        templates_sql = """
            SELECT pt.id, pt.title, pt.core_id, nc.title AS core_title, pt.status
            FROM proto_templates pt
            JOIN nodes_cores nc ON nc.id = pt.core_id
            WHERE pt.title ILIKE $1 ESCAPE '\\' OR nc.title ILIKE $1 ESCAPE '\\'
            ORDER BY pt.id ASC
            LIMIT $2
        """

        async with asyncio.TaskGroup() as tg:
            t_instances = tg.create_task(_fetch(instances_sql))
            t_nodes = tg.create_task(_fetch(nodes_sql))
            t_users = tg.create_task(_fetch(users_sql))
            t_plans = tg.create_task(_fetch(plans_sql))
            t_templates = tg.create_task(_fetch(templates_sql))

        return {
            'instances': t_instances.result(),
            'nodes': t_nodes.result(),
            'users': t_users.result(),
            'plans': t_plans.result(),
            'templates': t_templates.result(),
        }
