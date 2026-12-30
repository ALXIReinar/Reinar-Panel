from asyncpg import Connection, UniqueViolationError


class NodesCoresQueries:
    """Запросы справочника VPN-ядер (nodes_cores)."""

    def __init__(self, conn: Connection):
        self.conn = conn

    async def get_all(self):
        """Список всех VPN-ядер: сначала системные, затем пользовательские."""
        query = """
        SELECT id, slug, title, is_system
        FROM nodes_cores
        ORDER BY is_system DESC, id ASC
        """
        return await self.conn.fetch(query)

    async def create(self, slug: str, title: str):
        """Создать пользовательское VPN-ядро; None при конфликте slug."""
        query = """
        INSERT INTO nodes_cores (slug, title, is_system)
        VALUES ($1, $2, false)
        RETURNING id, slug, title, is_system
        """
        try:
            return await self.conn.fetchrow(query, slug, title)
        except UniqueViolationError:
            return None
