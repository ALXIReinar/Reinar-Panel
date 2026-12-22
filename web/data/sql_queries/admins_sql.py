from asyncpg import Connection

from web.config_dir.config import encryption


class AdminsQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def reg_admin(self, login: str, passw: str):
        query = '''
        INSERT INTO admins (login, passw)
        VALUES($1, $2)
        ON CONFLICT (login) DO NOTHING 
        RETURNING id
        '''  # noqa: W291
        hashed = encryption.hash(passw)
        res = await self.conn.fetchrow(query, login, hashed)
        return res

    async def select_admin(self, login: str):
        query = 'SELECT id, passw FROM admins WHERE login = $1'
        res = await self.conn.fetchrow(query, login)
        return res

    async def set_new_passw(self, admin_id: int, passw: str):
        query = 'UPDATE admins SET passw = $1 WHERE id = $2 RETURNING id'
        return await self.conn.fetchval(query, passw, admin_id)

    async def admin_info(self, admin_id: int):
        query = 'SELECT login, date_register FROM admins WHERE id = $1'
        return await self.conn.fetchrow(query, admin_id)


class AuthQueries:
    def __init__(self, conn: Connection):
        self.conn = conn

    async def make_session(
        self,
        session_id: str,
        admin_id: int,
        iat,
        exp,
        user_agent: str,
        ip: str,
        hashed_rT: str,
        device_id: str | None = None,
        device_label: str | None = None,
    ):
        query = '''
        INSERT INTO sessions_admins (session_id, admin_id, iat, exp, refresh_token, user_agent, ip, device_id, device_label)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
        ON CONFLICT (session_id) DO UPDATE
        SET iat = $3, exp = $4, refresh_token = $5, user_agent = $6, ip = $7,
            device_id = COALESCE($8, sessions_admins.device_id),
            device_label = COALESCE($9, sessions_admins.device_label)
        '''
        await self.conn.execute(
            query, session_id, admin_id, iat, exp, hashed_rT, user_agent, ip, device_id, device_label
        )

    async def get_actual_rt(self, admin_id: int, session_id: str):
        query = '''
        SELECT refresh_token FROM sessions_admins
        WHERE admin_id = $1 AND session_id = $2 AND "exp" > now()
        '''
        res = await self.conn.fetchrow(query, admin_id, session_id)
        return res

    async def get_session_by_rt(self, refresh_token: str):
        """Найти активный сеанс по уникальному refresh_token (когда кука access_token удалена браузером)."""
        query = '''
        SELECT session_id, admin_id, refresh_token
        FROM sessions_admins
        WHERE refresh_token = $1 AND "exp" > now()
        '''
        return await self.conn.fetchrow(query, refresh_token)

    async def all_seances_user(self, admin_id: int, session_id: str):
        query = """
        SELECT session_id, user_agent, ip, iat, exp, session_id = $2 AS is_current, device_id, device_label
        FROM sessions_admins WHERE admin_id = $1 AND exp > now()
        ORDER BY is_current DESC, iat DESC, session_id
        """
        res = await self.conn.fetch(query, admin_id, session_id)
        return res

    async def check_exist_session(self, admin_id: int, user_agent: str, device_id: str | None = None):
        if device_id:
            query = '''
            SELECT session_id FROM sessions_admins
            WHERE admin_id = $1 AND device_id = $2
            ORDER BY iat DESC
            LIMIT 1
            '''
            res = await self.conn.fetchrow(query, admin_id, device_id)
            if res:
                return res
        query = '''
        SELECT session_id FROM sessions_admins WHERE admin_id = $1 AND user_agent = $2
        '''
        return await self.conn.fetchrow(query, admin_id, user_agent)

    async def is_session_active(self, admin_id: int, session_id: str) -> bool:
        """Проверить, что сеанс владельца JWT ещё действует."""
        query = """
        SELECT EXISTS (
            SELECT 1 FROM sessions_admins
            WHERE admin_id = $1 AND session_id = $2 AND exp > now()
        )
        """
        return await self.conn.fetchval(query, admin_id, session_id)

    async def session_termination(self, admin_id: int, session_id: str):
        """Отозвать активный сеанс администратора и вернуть его идентификатор."""
        query = """
        DELETE FROM sessions_admins
        WHERE admin_id = $1 AND session_id = $2 AND exp > now()
        RETURNING session_id
        """
        return await self.conn.fetchval(query, admin_id, session_id)
