from fastapi import APIRouter  # noqa: I001

from web.api.cores_api import router as cores_router
from web.api.dashboard_api import router as dashboard_router
from web.api.auth_panel_api import router as auth_panel_router
from web.api.whitelist_api import router as whitelist_router
from web.api.nodes import nodes_router
from web.api.node_commander.node_commander_api import router as node_commander_router
from web.api.users.users_api import router as users_router
from web.api.sub_plans_api import router as subscriptions_router
from web.api.node_commander.execute_history import router as remote_execute_history_router
from web.api.search_api import router as search_router
from web.api.templates.templates_api import router as templates_router

main_router = APIRouter(prefix="/api/v1")


main_router.include_router(auth_panel_router)
main_router.include_router(cores_router)
main_router.include_router(dashboard_router)
main_router.include_router(nodes_router)
main_router.include_router(node_commander_router)
main_router.include_router(whitelist_router)
main_router.include_router(remote_execute_history_router)
main_router.include_router(users_router)
main_router.include_router(subscriptions_router)
main_router.include_router(templates_router)
main_router.include_router(search_router)


@main_router.get('/healthcheck')
async def healthcheck():
    return {"status": True, "service": 'web-panel', "version": '0.1'}
