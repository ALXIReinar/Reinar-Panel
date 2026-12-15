from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any

from asyncpg import Record
from fastapi import Depends, HTTPException
from pydantic import BeforeValidator
from starlette.requests import Request

from web.sub.config_dir.config import env


@dataclass
class RobokassaUrls:
    create_payment = (
        'https://auth.robokassa.ru/Merchant/Index.aspx'  # Пользователь перейдёт на страницу робокассы для оплаты
    )


@dataclass
class PayStatuses:
    pending: int = 1
    success: int = 2
    expired: int = 3


@dataclass
class DeleteReasons:
    sub_revoke: str = 'sub_revoke'
    admin_bulk_delete: str = 'admin_bulk_delete'


@dataclass
class AddReasons: ...


class CoreProtoActions:
    reason_del: DeleteReasons = DeleteReasons
    reason_add: AddReasons = AddReasons

    add: int = 1
    delete: int = 2

    word_add: str = 'add'
    word_delete: str = 'delete'

    name2id: dict[str, int] = {
        'add': 1,
        'delete': 2,
    }
    id2name: dict[str, str] = {id: name for name, id in name2id.items()}


@dataclass
class UserStatuses:
    not_connect: int = 1
    offline: int = 2
    online: int = 3


def tg_routing_is_tg_bot_access(request: Request):
    """
    Обработка X-Forwarded-For не нужна, т.к. микросервисы состоят в приватно сети WireGuard
    """
    if (
        not request.client
        or request.client.host not in env.tg_bot_service_private_ip
        or any(h in ('forwarded', 'x-real-ip') or h.startswith('x-forwarded-') for h in request.headers)
    ):
        raise HTTPException(status_code=403, detail='Forbidden')


TgRoutingAccessDep = Annotated[None, Depends(tg_routing_is_tg_bot_access)]


@dataclass
class VnodeRegStatuses:
    """Статусы регистрации виртуальных нод"""

    pending: int = 1
    success: int = 2
    failed: int = 3


def _record_to_dict(value: Any) -> Any:
    """Преобразует asyncpg.Record или Mapping в dict для валидации в Pydantic v2."""
    if isinstance(value, dict):
        return value
    if isinstance(value, (Record, Mapping)):
        return dict(value)
    return value


RecordDict = Annotated[dict[str, Any], BeforeValidator(_record_to_dict)]
