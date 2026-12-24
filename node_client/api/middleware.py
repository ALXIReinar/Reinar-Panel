import secrets

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from node_client.config import env


def _extract_header(scope: Scope, target_name: bytes) -> str | None:
    for name, value in scope.get("headers", []):
        if name.lower() == target_name:
            try:
                return value.decode("latin-1")
            except UnicodeDecodeError:
                return None
    return None


class OnlyAdminAccessMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] not in {"http"}:
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_ip = client[0] if client else ""

        allowed_ips = {ip for ip in (env.admin_panel_private_ip,) if ip}
        if env.allow_localhost_access:
            allowed_ips.add("127.0.0.1")

        if client_ip not in allowed_ips:
            response = JSONResponse(status_code=403, content="Forbidden")
            await response(scope, receive, send)
            return

        expected_secret = env.node_client_secret
        provided_secret = _extract_header(scope, b"x-node-secret")
        if not expected_secret or not provided_secret or not secrets.compare_digest(provided_secret, expected_secret):
            response = JSONResponse(status_code=403, content="Forbidden")
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
