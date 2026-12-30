"""Unit-тесты безопасности Stream 4 (#7, #6, #25, #29, #35)."""

import hashlib
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from web.config_dir.config import env
from web.data.redis_storage import CommandWhitelistCache
from web.schemas.admins_schema import TokenPayloadSchema
from web.schemas.node_commander_schema import ExecCMDNodeSchema
from web.schemas.node_schema import NodeCreateSchema, NodeUpdateSchema
from web.utils.config_renderer import generate_config_link_from_raw_content
from web.utils.jwt_factory import issue_token, reissue_aT, reissue_aT_by_rt


class TestWhitelistFailClosed:
    """#7: CommandWhitelistCache.is_whitelisted должен отказывать (fail-closed) при сбое Redis/БД или пустом списке."""

    @pytest.mark.asyncio
    async def test_redis_error_fails_closed(self):
        CommandWhitelistCache.whitelist_mode = None
        broken_redis = AsyncMock()
        broken_redis.get.side_effect = ConnectionError("redis down")
        broken_redis.set.side_effect = ConnectionError("redis down")

        db = AsyncMock()
        db.whitelist_cmd.get_all.return_value = [{"id": 1, "command": "ls", "is_active": True, "category": "general"}]

        allowed = await CommandWhitelistCache.is_whitelisted("ls -la", broken_redis, db)
        assert allowed is False

    @pytest.mark.asyncio
    async def test_active_mode_with_all_inactive_commands_fails_closed(self):
        """Если в БД есть команды, но все is_active=False — whitelist включён и ни одна команда не разрешена."""
        CommandWhitelistCache.whitelist_mode = None
        store: dict[str, str] = {}
        fake_redis = AsyncMock()
        fake_redis.get.side_effect = lambda k: store.get(k)
        fake_redis.set.side_effect = lambda k, v: store.__setitem__(k, v)

        db = AsyncMock()
        db.whitelist_cmd.get_all.return_value = [{"id": 1, "command": "ls", "is_active": False, "category": "general"}]

        allowed = await CommandWhitelistCache.is_whitelisted("ls -la", fake_redis, db)
        assert allowed is False

    @pytest.mark.asyncio
    async def test_uninitialized_mode_fails_closed_when_db_errors(self):
        CommandWhitelistCache.whitelist_mode = None
        fake_redis = AsyncMock()
        fake_redis.get.return_value = None
        db = AsyncMock()
        db.whitelist_cmd.get_all.side_effect = RuntimeError("db down")

        allowed = await CommandWhitelistCache.is_whitelisted("ls", fake_redis, db)
        assert allowed is False


class TestExecCmdRedirects:
    """#7: ExecCMDNodeSchema запрещает любые перенаправления > и <."""

    @pytest.mark.parametrize(
        "cmd",
        [
            "echo pwn > /tmp/pwn.sh",
            "echo pwn >> /var/tmp/x",
            "cat < /etc/passwd",
            "ls 2> /tmp/err",
        ],
    )
    def test_block_any_redirection(self, cmd: str):
        with pytest.raises(ValidationError):
            ExecCMDNodeSchema(node_proto_id=1, cmd=cmd)


class TestNodePrivateIpSSRF:
    """#7: NodeCreateSchema и NodeUpdateSchema валидируют private_ip в пределах NODES_PRIVATE_NETWORK без loopback."""

    @pytest.mark.parametrize("bad_ip", ["127.0.0.1", "169.254.169.254", "8.8.8.8", "0.0.0.0", "evil.local"])
    def test_create_rejects_disallowed_private_ip(self, bad_ip: str):
        with pytest.raises(ValidationError):
            NodeCreateSchema(ip="203.0.113.10", private_ip=bad_ip, api_port=8100, title="Node1")

    @pytest.mark.parametrize("bad_ip", ["127.0.0.1", "169.254.169.254", "8.8.8.8", "evil.local"])
    def test_update_rejects_disallowed_private_ip(self, bad_ip: str):
        with pytest.raises(ValidationError):
            NodeUpdateSchema(private_ip=bad_ip)

    def test_create_and_update_accept_network_private_ip(self):
        c = NodeCreateSchema(ip="203.0.113.10", private_ip="10.0.0.55", api_port=8100, title="Node1")
        assert c.private_ip == "10.0.0.55"
        u = NodeUpdateSchema(private_ip="10.0.0.56")
        assert u.private_ip == "10.0.0.56"


class TestRefreshTokenHashing:
    """#25: в БД хранится SHA-256 хэш refresh_token, а клиенту отдаётся сырой токен; None не даёт TypeError."""

    @pytest.mark.asyncio
    async def test_issue_stores_hash_and_returns_raw(self):
        stored: dict[str, str] = {}

        class FakeAuth:
            async def make_session(self, sid, sub, iat, exp, ua, ip, rt_hash, device_id=None, device_label=None):
                stored["rt_hash"] = rt_hash

            async def get_actual_rt(self, sub, sid):
                return {"refresh_token": stored["rt_hash"]}

            async def get_session_by_rt(self, rt_hash):
                if rt_hash == stored["rt_hash"]:
                    return {"session_id": "s1", "admin_id": 1, "refresh_token": stored["rt_hash"]}
                return None

        db = type("DB", (), {"auth": FakeAuth()})()
        client = type("C", (), {"user_agent": "ua", "ip": "127.0.0.1", "device_id": None, "device_label": None})()

        raw_rt = await issue_token({"sub": "1"}, "refresh_token", db=db, session_id="s1", client=client)
        assert raw_rt != stored["rt_hash"]
        assert stored["rt_hash"] == hashlib.sha256(raw_rt.encode("utf-8")).hexdigest()

        # Проверка перевыпуска по сырому токену проходит, а по хэшу из БД — нет
        new_at = await reissue_aT({"sub": "1", "s_id": "s1"}, raw_rt, db)
        assert isinstance(new_at, str)
        assert await reissue_aT({"sub": "1", "s_id": "s1"}, stored["rt_hash"], db) == 401

        reissued = await reissue_aT_by_rt(raw_rt, db)
        assert isinstance(reissued, tuple) and reissued[1] == 1
        assert await reissue_aT_by_rt(stored["rt_hash"], db) == 401

    @pytest.mark.asyncio
    async def test_reissue_at_with_none_refresh_returns_401(self):
        db = AsyncMock()
        res = await reissue_aT({"sub": "1", "s_id": "s1"}, None, db)
        assert res == 401


class TestConfigRendererNoneValue:
    """#29: None в конфиге подставляется как пустая строка, а не 'None'."""

    @pytest.mark.asyncio
    async def test_none_value_renders_empty_string(self):
        result = await generate_config_link_from_raw_content(
            '{"tls": {"sni": null, "port": 443}}',
            "vless://host:{{ tls___port }}?sni={{ tls___sni }}",
        )
        assert result == "vless://host:443?sni="


class TestUserAgentTruncation:
    """#35: User-Agent длиннее 200 символов обрезается в mode='before' и не роняет логин."""

    def test_long_user_agent_is_truncated_to_200(self):
        ua = "Mozilla/5.0 " + "A" * 500
        schema = TokenPayloadSchema(id=1, user_agent=ua, ip="127.0.0.1")
        assert len(schema.user_agent) == 200

    def test_long_user_agent_with_html_stays_within_200(self):
        ua = "<script>" * 50
        schema = TokenPayloadSchema(id=1, user_agent=ua, ip="127.0.0.1")
        assert len(schema.user_agent) <= 200
        assert "<script>" not in schema.user_agent


class TestNodeClientSecretConfig:
    """#6: env.node_client_secret существует и по умолчанию пустая строка."""

    def test_env_has_node_client_secret(self):
        assert hasattr(env, "node_client_secret")
        assert isinstance(env.node_client_secret, str)
