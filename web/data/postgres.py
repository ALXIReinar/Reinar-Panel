from typing import Annotated  # noqa: I001

from asyncpg import Connection, Pool
from fastapi.params import Depends
from starlette.requests import Request

from web.data.sql_queries.dashboard_sql import DashboardQueries
from web.data.sql_queries.admins_sql import AdminsQueries, AuthQueries
from web.data.sql_queries.nodes_cores_sql import NodesCoresQueries
from web.data.sql_queries.nodes_protocols_sql import NodesProtocolsQueries
from web.data.sql_queries.nodes_sql import NodesQueries
from web.data.sql_queries.whitelist_sql import WhitelistQueries
from web.data.sql_queries.users_sql import UsersQueries
from web.data.sql_queries.sub_plans_sql import SubPlansQueries
from web.data.sql_queries.proto_templates_sql import ProtoTemplatesQueries
from web.data.sql_queries.remote_execute_history_sql import RemoteCommandHistoryQueries
from web.data.sql_queries.search_sql import SearchQueries


class PgSql:
    def __init__(self, conn: Connection):
        self.conn = conn
        self.dashboard = DashboardQueries(conn)
        self.admins = AdminsQueries(conn)
        self.auth = AuthQueries(conn)

        self.nodes = NodesQueries(conn)
        self.nodes_cores = NodesCoresQueries(conn)
        self.nodes_protocols = NodesProtocolsQueries(conn)
        self.whitelist_cmd = WhitelistQueries(conn)
        self.remote_command_history = RemoteCommandHistoryQueries(conn)

        self.proto_templates = ProtoTemplatesQueries(conn)

        self.users = UsersQueries(conn)
        self.sub_plans = SubPlansQueries(conn)
        self.search = SearchQueries(conn)


async def get_pg_pool(request: Request):
    async with request.app.state.pg_pool.acquire() as conn:
        yield conn


def get_raw_pg_pool(request: Request) -> Pool:
    return request.app.state.pg_pool


def get_custom_pgsql(conn: Annotated[Connection, Depends(get_pg_pool)]):
    return PgSql(conn)


PgSqlDep = Annotated[PgSql, Depends(get_custom_pgsql)]
PgPoolDep = Annotated[Pool, Depends(get_raw_pg_pool)]
