"""TDD-тесты на исправления #4, #8, #10, #12, #14 в сервисе bot."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.types import CallbackQuery, Chat, Message
from aiogram.types import User as TgUser

from bot.config_dir.config import env
from bot.core.handlers.admin_commands import MiddlewareAdmin, flush_shop_cache, reset_req_limit
from bot.core.handlers.callback_center import callback_factory
from bot.core.handlers.subscriptions_shop import ShopSubscriptions, UserSubscriptions
from bot.core.utils.placeholders import PlaceholderResolver
from bot.core.utils.schemas import ShopSubSchema, UserSubSchema


def _make_user_sub_raw(**overrides) -> dict:
    base = {
        'user_sub_id': 1,
        'b64_id': 'test_b64_token',
        'sub_plan_id': 2,
        'title': 'Basic Plan',
        'is_active': True,
        'is_limited': False,
        'traffic_used_day_mb': 1024,
        'traffic_limit_day': 10240,
        'used_mb': 5120,
        'used_mb_limit': 102400,
        'infinite_expire': False,
        'infinite_traffic': False,
        'expire_date': '2026-12-31T23:59:59.000000+00:00',
        'created_at': '2026-01-01T10:00:00.000000+00:00',
        'sub_nodes_count': 4,
        'offer_prices': [],
    }
    base.update(overrides)
    return base


# === #4: Обход MiddlewareAdmin через @bot_username и defense-in-depth ===


@pytest.mark.asyncio
@pytest.mark.parametrize('cmd', ['/flush_shop_cache@my_vpn_bot', '/reset_req_limit@my_vpn_bot 12345'])
async def test_middleware_blocks_admin_command_with_bot_mention(cmd):
    """#4: MiddlewareAdmin отсекает @mention и блокирует команду от не-админа."""
    middleware = MiddlewareAdmin()
    handler = AsyncMock(return_value='should_not_run')
    user = TgUser(id=env.admin_tg_id + 1, username='attacker', first_name='Attacker', is_bot=False)
    message = Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=user.id, type='private'),
        from_user=user,
        text=cmd,
    )
    with patch.object(Message, 'answer', new_callable=AsyncMock) as mock_answer:
        result = await middleware(handler, message, {})

    handler.assert_not_called()
    mock_answer.assert_called_once()
    assert result is None


@pytest.mark.asyncio
async def test_middleware_handles_none_text():
    """#4: MiddlewareAdmin не падает на сообщениях без текста (фото/стикеры)."""
    middleware = MiddlewareAdmin()
    handler = AsyncMock(return_value='ok')
    user = TgUser(id=12345, username='user', first_name='User', is_bot=False)
    message = Message(
        message_id=2,
        date=datetime.now(UTC),
        chat=Chat(id=12345, type='private'),
        from_user=user,
        text=None,
    )
    result = await middleware(handler, message, {})
    handler.assert_called_once_with(message, {})
    assert result == 'ok'


@pytest.mark.asyncio
async def test_admin_handlers_reject_non_admin_directly():
    """#4: админские хэндлеры сами проверяют from_user.id == env.admin_tg_id (defense-in-depth)."""
    non_admin = TgUser(id=env.admin_tg_id + 99, username='hacker', first_name='Hacker', is_bot=False)
    redis_mock = AsyncMock()

    msg1 = Message(
        message_id=10,
        date=datetime.now(UTC),
        chat=Chat(id=non_admin.id, type='private'),
        from_user=non_admin,
        text='/reset_req_limit 123',
    )
    msg2 = Message(
        message_id=11,
        date=datetime.now(UTC),
        chat=Chat(id=non_admin.id, type='private'),
        from_user=non_admin,
        text='/flush_shop_cache',
    )

    with patch.object(Message, 'answer', new_callable=AsyncMock) as mock_answer:
        await reset_req_limit(msg1, redis_mock)
        await flush_shop_cache(msg2, redis_mock)

    redis_mock.delete.assert_not_called()
    assert mock_answer.call_count == 2


# === #8: UserSubSchema.expire_date и ShopSubSchema.description ===


@pytest.mark.unit
def test_user_sub_schema_expire_date_variants():
    """#8: expire_date принимает None, datetime и ISO-строку без микросекунд."""
    dt = datetime(2026, 6, 15, 12, 30, tzinfo=UTC)

    sub_none_inf = UserSubSchema.fast_create(_make_user_sub_raw(infinite_expire=True, expire_date=None))
    assert sub_none_inf.expire_date == '♾️'

    sub_none_fin = UserSubSchema.fast_create(_make_user_sub_raw(infinite_expire=False, expire_date=None))
    assert sub_none_fin.expire_date == '-'

    sub_dt = UserSubSchema.fast_create(_make_user_sub_raw(infinite_expire=False, expire_date=dt))
    assert sub_dt.expire_date == dt

    sub_iso_no_ms = UserSubSchema.fast_create(
        _make_user_sub_raw(infinite_expire=False, expire_date='2026-06-15T12:30:00+00:00')
    )
    assert sub_iso_no_ms.expire_date == dt


@pytest.mark.unit
def test_shop_sub_schema_description_none():
    """#8: ShopSubSchema принимает description=None, а плейсхолдер рендерит пустую строку."""
    shop = ShopSubSchema.fast_create(
        {'id': 1, 'title': 'Plan', 'description': None, 'sub_nodes_count': 2, 'offer_prices': []}
    )
    assert shop.description is None or shop.description == ''
    resolver = PlaceholderResolver().add_shop_plan(shop)
    assert resolver.resolve('{SUB_DESCRIPTION}') == ''


# === #10: Публичный URL подписки вместо приватного SUB_SERVICE_URL ===


@pytest.mark.unit
def test_user_sub_link_uses_public_url(monkeypatch):
    """#10: USER_SUB_LINK формируется из SUB_PUBLIC_URL, а не из приватного SUB_SERVICE_URL."""
    monkeypatch.setenv('SUB_SERVICE_URL', 'http://10.0.0.2:8080')
    monkeypatch.setenv('SUB_PUBLIC_URL', 'https://sub.example.com/')
    sub = UserSubSchema.fast_create(_make_user_sub_raw(b64_id='abc123'))
    assert sub.sub_link == 'https://sub.example.com/sub/abc123'


# === #12: Единицы трафика (МБ -> ГБ) и None от @rate_limit в callback_center ===


@pytest.mark.unit
def test_user_sub_traffic_used_converted_to_gb():
    """#12: traffic_used_day и traffic_used переводятся из МБ в ГБ."""
    sub = UserSubSchema.fast_create(_make_user_sub_raw(traffic_used_day_mb=512, used_mb=5120))
    assert sub.traffic_used_day == 0.5
    assert sub.traffic_used == 5.0


@pytest.mark.asyncio
async def test_callback_factory_handles_rate_limit_none():
    """#12: callback_factory не падает с TypeError, когда @rate_limit возвращает None."""
    user = TgUser(id=12345, username='user', first_name='User', is_bot=False)
    msg = Message(message_id=1, date=datetime.now(UTC), chat=Chat(id=12345, type='private'), from_user=user)
    call_shop = CallbackQuery(id='cb1', from_user=user, chat_instance='ci', message=msg, data='subs-shop-offer-id_0_1')
    call_user = CallbackQuery(id='cb2', from_user=user, chat_instance='ci', message=msg, data='subs-user-offer-id_0_1')

    redis_mock = AsyncMock()
    state_mock = AsyncMock()
    aio_mock = MagicMock()

    with (
        patch.object(ShopSubscriptions, 'give_issued_payment', new=AsyncMock(return_value=None)),
        patch.object(UserSubscriptions, 'give_issued_payment', new=AsyncMock(return_value=None)),
        patch.object(CallbackQuery, 'answer', new_callable=AsyncMock),
    ):
        await callback_factory(call_shop, redis_mock, state_mock, aio_mock)
        await callback_factory(call_user, redis_mock, state_mock, aio_mock)


# === #14: Экранирование HTML и опечатка SUB_NODES_COUNT ===


@pytest.mark.unit
def test_placeholders_escape_html_and_fix_sub_nodes_count():
    """#14: пользовательские поля экранируются через html.escape, а SUB_NODES_COUNT задаётся без опечатки."""
    user = TgUser(
        id=100,
        username='evil<script>',
        first_name='<b>Alice</b>',
        last_name='O&Malley',
        is_bot=False,
    )
    message = Message(message_id=1, date=datetime.now(UTC), chat=Chat(id=100, type='private'), from_user=user)
    sub = UserSubSchema.fast_create(_make_user_sub_raw(title='VIP <Pro> & Co', sub_nodes_count=7))
    shop = ShopSubSchema.fast_create(
        {'id': 1, 'title': 'Shop <1>', 'description': 'Desc <b>x</b>', 'sub_nodes_count': 5, 'offer_prices': []}
    )

    resolver = PlaceholderResolver().add_message(message).add_user_sub(sub)
    assert resolver.resolve('{USER_TG_FIRST_NAME}') == '&lt;b&gt;Alice&lt;/b&gt;'
    assert resolver.resolve('{USER_TG_LAST_NAME}') == 'O&amp;Malley'
    assert resolver.resolve('{USER_TG_USERNAME}') == 'evil&lt;script&gt;'
    assert resolver.resolve('{USER_SUB_TITLE}') == 'VIP &lt;Pro&gt; &amp; Co'
    assert resolver.resolve('{SUB_NODES_COUNT}') == '7'

    shop_resolver = PlaceholderResolver().add_shop_plan(shop)
    assert shop_resolver.resolve('{SUB_TITLE}|{SUB_DESCRIPTION}') == 'Shop &lt;1&gt;|Desc &lt;b&gt;x&lt;/b&gt;'
