import secrets  # noqa: I001
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Form
from fastapi.responses import PlainTextResponse
from starlette.requests import Request

from web.sub.anything import RobokassaUrls, CoreProtoActions, PayStatuses, TgRoutingAccessDep
from web.sub.api.robo_payment.handlers import (
    create_signature,
    crypt_strategy,
    payment_meta4signature_string,
)
from web.sub.config_dir.config import env, ArqDep
from web.sub.config_dir.env_modes import PayMode
from web.sub.config_dir.logger_config import log_event
from web.sub.data.postgres import PgSqlDep
from web.sub.schemas.sub_robo_schema import CreateRoboPayLinkSchema, WebhookRoboPayload

router = APIRouter(prefix='/api/v1', tags=['🤖 RoboKassa Payment'])


@router.post('/tg-bot/robokassa/get_pay_link')
async def create_payment_give_link(
    body: CreateRoboPayLinkSchema,
    request: Request,
    db: PgSqlDep,
    _: TgRoutingAccessDep,
):
    """Создать заказ по Telegram ID от доверенного бота."""
    order = await db.users_subs.order_subscription(body.tg_id, body.sub_plan_id, body.offer_id)
    if order is None:
        log_event(
            f'\033[37m[Robokassa]\033[0m Были переданы несуществующие ID, не удалось выдать подписку | sub_plan_id: \033[33m{body.sub_plan_id}\033[0m | tg_id: \033[34m{body.tg_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=404,
            detail={'success': False, 'message': 'Такого тарифного плана или пользователя не существует'},
        )

    "Метаданные. Для наших потребностей. Должны начинаться с 'Shp_'"
    order_id, user_id, amount = order['id'], order['user_id'], Decimal(order['cost']) / Decimal('100')
    payment_meta = {
        'Shp_user_id': user_id,
        'Shp_sub_plan_id': body.sub_plan_id,
        'Shp_offer_id': body.offer_id,
    }

    "Составляем сигнатуру для платежа"
    signature_string = create_signature(
        env.robo_passw_1,
        amount,
        order_id,
        payment_meta4signature_string(payment_meta),
        merchant_login=env.robo_shop_login,
    )
    signature = crypt_strategy[env.robo_crypt_algorithm](signature_string.encode('utf-8')).hexdigest()

    "Отдаём готовую ссылку"
    payment_params = {
        "MerchantLogin": env.robo_shop_login,
        "OutSum": str(amount),
        "InvId": order_id,
        "Description": body.description,
        "SignatureValue": signature,
        "IsTest": 0 if env.pay_mode == PayMode.PROD else 1,
        "ExpirationDate": (datetime.now(UTC) + timedelta(seconds=900)).strftime('%Y-%m-%dT%H:%M:%SZ'),
        **payment_meta,
    }
    payment_url = f'{RobokassaUrls.create_payment}?{urlencode(payment_params)}'
    log_event(
        f'\033[37m[Robokassa]\033[0m Выдали ссылку на оплату | user_id: \033[32m{user_id}\033[0m; tg_id: \033[33m{body.tg_id}\033[0m; cost: \033[35m{amount}\033[0m; order_id: \033[36m{order_id}\033[0m',
        request=request,
    )
    return {'success': True, 'message': 'Ссылка на оплату', 'payment_url': payment_url}


@router.post('/robokassa/webhook', response_class=PlainTextResponse)
async def processing_pay_result(
    form: Annotated[WebhookRoboPayload, Form()], request: Request, db: PgSqlDep, arq: ArqDep
):
    """Обработка вебхука после оплаты пользователем"""

    "1. Проверяем сигнатуру"
    payment_meta = {k: v for k, v in form.model_dump().items() if k.startswith('Shp_')}
    expected_signature = create_signature(
        env.robo_passw_2, form.OutSum, form.InvId, payment_meta4signature_string(payment_meta)
    )
    expected_hash = crypt_strategy[env.robo_crypt_algorithm](expected_signature.encode('utf-8')).hexdigest()
    if not secrets.compare_digest(expected_hash.lower().encode(), form.SignatureValue.lower().encode()):
        log_event(
            f'[Robokassa] Попытка подмены сигнатуры | order_id: \033[31m{form.InvId}\033[0m',
            request=request,
        )
        raise HTTPException(status_code=400, detail="Signature verification failed")

    async with db.conn.transaction():
        order = await db.users_subs.lock_order(form.InvId)
        if (
            not order
            or order['user_id'] != form.Shp_user_id
            or not re.fullmatch(r'[0-9]{1,19}(?:\.[0-9]{1,10})?', form.OutSum)
            or Decimal(form.OutSum) != Decimal(order['cost']) / 100
            or order['sub_plan_id'] != form.Shp_sub_plan_id
            or order['offer_id'] != form.Shp_offer_id
        ):
            log_event('Коллбек не соответствует заказу', request=request, level='WARNING')
            raise HTTPException(status_code=400, detail={'success': False, 'message': 'Данные оплаты не совпадают'})
        if order['status'] == PayStatuses.success:
            return f'OK{form.InvId}'
        if order['status'] not in (PayStatuses.pending, PayStatuses.expired) or (
            not order['infinite_expire'] and not order['ttl_days']
        ):
            log_event('Заказ требует ручной сверки', request=request, level='ERROR')
            raise HTTPException(status_code=409, detail={'success': False, 'message': 'Требуется сверка заказа'})
        if order['status'] == PayStatuses.expired:
            log_event(
                f'[Robokassa] Активация опоздавшего вебхука | order_id: \033[33m{form.InvId}\033[0m; user_id: \033[36m{form.Shp_user_id}\033[0m',
                request=request,
                level='WARNING',
            )
        user_sub = await db.users_subs.activate_subscription(
            form.InvId, form.Shp_user_id, form.Shp_sub_plan_id, form.Shp_offer_id
        )
        if not user_sub:
            raise HTTPException(status_code=409, detail={'success': False, 'message': 'Заказ не активирован'})
        sub_nodes = await db.sub.get_core_proto_deps_by_user_id(user_sub['id'], CoreProtoActions.add)
    log_event(
        f'Активировали подписку | user_id: \033[32m{form.Shp_user_id}\033[0m; order_id: \033[33m{form.InvId}\033[0m; user_sub_id: \033[34m{user_sub["id"]}\033[0m',
        request=request,
    )

    "3.2. Запускаем в фон таску на добавление пользователя в ядра нод, указанных в подписке"
    # Преобразуем asyncpg.Record в dict для сериализации
    sub_nodes_serializable = [dict(node) for node in sub_nodes]
    try:
        job = await arq.enqueue_job(
            'action_on_core_proto_by_sub_plan',
            user_sub['uuid'],
            user_sub['id'],
            sub_nodes_serializable,
            CoreProtoActions.word_add,
        )
        if job is None:
            log_event('Постановка задачи не подтверждена, доставка через outbox', request=request, level='WARNING')
        else:
            log_event(
                f'Кинули добавление пользователя на впн-ноды в Arq | job_id: \033[33m{job.job_id}\033[0m; user_id: \033[31m{form.Shp_user_id}\033[0m; user_sub_id: \033[34m{user_sub["id"]}\033[0m; user_uuid: \033[35m{user_sub["uuid"]}\033[0m; order_id: \033[33m{form.InvId}\033[0m',
                request=request,
            )
    except Exception:
        log_event(
            f'Заказ зафиксирован, доставка через outbox | order_id: \033[33m{form.InvId}\033[0m',
            request=request,
            level='ERROR',
        )

    "4. Кидаем в фон отправку сообщения с ссылкой для подключения в телеграмм"
    if env.tg_bot_token:
        try:
            await arq.enqueue_job('send_sub_link_tg_user', form.Shp_user_id, user_sub['id'])
        except Exception:
            log_event(
                f'Не удалось поставить отправку ссылки в Telegram | order_id: \033[33m{form.InvId}\033[0m; user_id: \033[31m{form.Shp_user_id}\033[0m',
                request=request,
                level='ERROR',
            )
    return f"OK{form.InvId}"
