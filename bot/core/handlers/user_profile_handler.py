from aiogram.types import Message
from redis.asyncio import Redis

from bot.config_dir.config import env
from bot.config_dir.logger_config import log_event
from bot.core.api.aiohttp_conn import SubServiceConn
from bot.core.utils.keyboards import profile_kb
from bot.core.utils.rate_limiter import rate_limit
from bot.core.utils.schemas import UserSchema


@rate_limit(env.user_req_limit, env.user_req_window_seconds)
async def show_user_profile(message: Message, redis: Redis, aio_http: SubServiceConn):
    if not message.from_user:
        return
    ok, user_info = await aio_http.users.get_user_info(message.from_user.id)
    if not ok or not user_info:
        log_event(
            f'Не удалось получить профиль пользователя | tg_id: \033[33m{message.from_user.id}\033[0m',
            level='WARNING',
        )
        await message.answer('⚒️ Не удалось загрузить профиль. Попробуйте позже')
        return

    user_preview = UserSchema.fast_create(user_info)
    text = env.message_templates.render('message_profile', message, user=user_preview)
    await message.answer(text, reply_markup=profile_kb())
