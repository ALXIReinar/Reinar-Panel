from asyncpg import Connection


class WhitelistQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def get_all(self):
        query = 'SELECT id, command, is_active, category FROM whitelist_commands ORDER BY category, id'
        return await self.conn.fetch(query)

    async def bulk_update(
        self,
        set_as_active: list[int],
        set_as_inactive: list[int],
        set_categories: dict[int, str] | None = None,
    ) -> tuple[int, int, int]:
        active_count, inactive_count, category_count = 0, 0, 0

        "Активация"
        if set_as_active:
            query = 'UPDATE whitelist_commands SET is_active = true WHERE id = ANY($1) RETURNING id'
            result = await self.conn.fetch(query, set_as_active)
            active_count = len(result)

        "Деактивация"
        if set_as_inactive:
            query = 'UPDATE whitelist_commands SET is_active = false WHERE id = ANY($1) RETURNING id'
            result = await self.conn.fetch(query, set_as_inactive)
            inactive_count = len(result)

        "Смена категорий"
        if set_categories:
            cmd_ids = list(set_categories.keys())
            cats = [set_categories[cid] for cid in cmd_ids]
            query = """
            UPDATE whitelist_commands wc
            SET category = t.cat
            FROM UNNEST($1::int[], $2::varchar[]) AS t(cid, cat)
            WHERE wc.id = t.cid
            RETURNING wc.id
            """
            result = await self.conn.fetch(query, cmd_ids, cats)
            category_count = len(result)

        return active_count, inactive_count, category_count

    async def bulk_add(self, commands: list[tuple[str, str]]):
        if not commands:
            return []
        cmds = [cmd for cmd, _ in commands]
        cats = [cat for _, cat in commands]
        query = """
        INSERT INTO whitelist_commands (command, category)
        SELECT t.cmd, t.cat FROM UNNEST($1::text[], $2::varchar[]) AS t(cmd, cat)
        ON CONFLICT (command) DO NOTHING RETURNING id
        """
        result = await self.conn.fetch(query, cmds, cats)
        return [rec['id'] for rec in result]

    async def bulk_delete(self, ids: list[int]):
        query = "DELETE FROM whitelist_commands WHERE id = ANY($1)"
        await self.conn.execute(query, ids)
