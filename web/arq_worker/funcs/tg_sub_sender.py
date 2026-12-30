import re

from aiohttp import ClientSession, ClientTimeout
from arq import Retry

from web.arq_worker.config import env
from web.arq_worker.data.postgres import PgSql
from web.arq_worker.depends_fabric import pg_sql_dep, tg_http_dep
from web.arq_worker.utils.anything import TgBotApi
from web.arq_worker.utils.arq_logger_config import log_event

TG_RETRY_DELAYS = (10, 30, 60, 300)
_BOT_TOKEN_RE = re.compile(r'/bot[^/\s]+/')


def _sanitize_tg_text(text: str) -> str:
    """Маскирует токен Telegram Bot API в тексте ошибок/URL."""
    return _BOT_TOKEN_RE.sub('/bot<REDACTED>/', text)


@pg_sql_dep
@tg_http_dep
async def send_sub_link_tg_user(
    ctx: dict, user_id: int, user_sub_id: int, db: PgSql | None = None, tg_http: ClientSession | None = None
):
    if db is None or tg_http is None:
        raise RuntimeError('Зависимости db и tg_http не внедрены')
    user = await db.get_user_tg_notify(user_id, user_sub_id)
    if not user or not user['tg_id']:
        log_event(
            f'\033[34m[Tg Notify]\033[0m Пользователь или подписка не найдены | user_id: {user_id}; user_sub_id: {user_sub_id}',
            level='WARNING',
        )
        return {'success': False, 'message': 'Пользователь или подписка не найдены'}

    job_try = int(ctx.get('job_try', 1))
    timeout = ClientTimeout(total=10)

    try:
        async with tg_http.post(
            TgBotApi.send_message.format(env.tg_bot_token),
            json={
                'chat_id': user['tg_id'],
                'parse_mode': 'HTML',
                'text': f'🚀Оплата прошла успешно!\n🌀Ссылка для подключения в <b>Happ</b>\n\n<code>{env.sub_service_domain}/sub/{user["b64_id"]}</code>',
            },
            timeout=timeout,
        ) as resp:
            status_code = resp.status
            resp.release()
    except Exception as e:
        safe_err = _sanitize_tg_text(str(e))
        log_event(
            f'\033[34m[Tg Notify]\033[0m Не удалось подключиться к API Telegram | err_type: {type(e).__name__}; err: {safe_err}',
            level='WARNING',
        )
        if job_try <= len(TG_RETRY_DELAYS):
            raise Retry(defer=TG_RETRY_DELAYS[job_try - 1]) from e
        return {'success': False, 'message': 'Апи телеграма недоступен'}

    if 200 <= status_code < 300:
        log_event(f'\033[34m[Tg Notify]\033[0m Отправили ссылку на подписку пользователю | status_code: {status_code}')
        return {'success': True, 'message': 'Пользователь в тг уведомлён', 'status_code': status_code}

    if status_code in (400, 403):
        log_event(
            f'\033[34m[Tg Notify]\033[0m Telegram отклонил отправку (бот заблокирован или неверный чат) | user_id: {user_id}; status_code: {status_code}',
            level='WARNING',
        )
        return {'success': False, 'message': 'Пользователь недоступен в Telegram', 'status_code': status_code}

    if status_code == 429 or status_code >= 500:
        log_event(
            f'\033[34m[Tg Notify]\033[0m Временная ошибка API Telegram | user_id: {user_id}; status_code: {status_code}; try: {job_try}',
            level='WARNING',
        )
        if job_try <= len(TG_RETRY_DELAYS):
            raise Retry(defer=TG_RETRY_DELAYS[job_try - 1])
        return {'success': False, 'message': 'Апи телеграма недоступен', 'status_code': status_code}

    log_event(
        f'\033[34m[Tg Notify]\033[0m Неожиданный статус API Telegram | user_id: {user_id}; status_code: {status_code}',
        level='WARNING',
    )
    return {'success': False, 'message': f'Ошибка API Telegram: {status_code}', 'status_code': status_code}
