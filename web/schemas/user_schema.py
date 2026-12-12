from datetime import datetime  # noqa: I001

from pydantic import BaseModel, Field
from typing import Literal

from web.utils.anything import RecordDict


class UserCreateItem(BaseModel):
    """Один пользователь для bulk insert"""

    tg_username: str = Field(..., max_length=32, description="Уникальный ник пользователя в ТГ")
    tg_id: int | None = Field(None, description="Telegram ID (опционально)")


class UserBulkCreateSchema(BaseModel):
    """Схема для bulk insert пользователей"""

    users: list[UserCreateItem]


class UserBulkUpdateSchema(BaseModel):
    """Схема для bulk update пользователей"""

    user_ids: list[int] = Field(..., description="ID пользователей для операции")
    action: Literal['activate', 'deactivate', 'reset_traffic'] = Field(
        ..., description="Действие: activate | deactivate | reset_traffic"
    )


class UserBulkDeleteSchema(BaseModel):
    """Схема для bulk delete пользователей"""

    user_ids: list[int]


class UserUpdateSchema(BaseModel):
    tg_username: str | None = Field(None, max_length=32, min_length=5, description="Telegram username")
    tg_id: int | None = Field(None, gt=0)
    online_status: int | None = Field(
        None, ge=1, le=3, description="Online status: 1 - Not connect yet, 2 - Offline, 3 - Online"
    )
    registered_at: datetime | None = None


class UserSubUpdItem(BaseModel):
    """
    Такие поля как ... Не принимаются т.к.
    - sub_plan_id -
        смена sub_plan_id означает одновременное удаление и вставку новой подписки,
        но с тем же user_sub_id. По факту это миграция впн пользователей с одних нод на другие
        Слишком сложно и неприятно. Куда надёжнее и проще будет удалить и добавить подписку с другим sub_plan_id
        через add,delete функционал. Требует возни с arq - не задумано для операции обновления
    - uuid - его изменение в созданной подписке - потеря связи с впн-ядрами. Они не разберут, кто это. Это primary_key для впн-ядер
    - is_active, is_limited - та же ерунда. Возня с арком, функционал для изменения этих флагов есть
    """

    user_sub_id: int
    b64_id: str | None = Field(None, max_length=90, min_length=10)
    order_id: int | None = Field(0, ge=0)
    traffic_used_day_mb: int | None = None
    traffic_limit_day_mb: int | None = Field(0, ge=0)
    traffic_used_mb: int | None = None
    traffic_limit_mb: int | None = Field(0, ge=0)
    infinite_traffic: bool | None = None
    expire_date: datetime | None = None
    infinite_expire: bool | None = None


class UserSubAddItem(BaseModel):
    b64_id: str = Field(max_length=90, min_length=10)
    uuid: str = Field(max_length=36)
    order_id: int | None = None
    sub_plan_id: int
    # Израсходованный трафик не Optional: коллектор метрик прибавляет прирост (used_mb + N), а NULL + N = NULL —
    # трафик не копился бы, и лимит не срабатывал. Лимиты (traffic_limit_*) — Optional: NULL значит «без лимита»
    traffic_used_day_mb: int = Field(0, ge=0)
    traffic_limit_day_mb: int | None = None
    traffic_used_mb: int = Field(0, ge=0)
    traffic_limit_mb: int | None = None
    infinite_traffic: bool
    expire_date: datetime | None = None
    infinite_expire: bool
    # Не Optional: NULL в этих флагах ломает bulk-операции — они фильтруют is_limited = false, и подписка с NULL
    # выключается в базе, а пользователь остаётся в ядрах. Явный null в запросе — 422
    is_active: bool = True
    is_limited: bool = False


class UserSubsUpdateSchema(BaseModel):
    user_subs_to_delete: list[int] | None = Field([])
    user_subs_to_add: list[UserSubAddItem] | None = Field([])
    user_subs_to_update: list[UserSubUpdItem] | None = Field([])


class UsersResponseSchema(BaseModel):
    success: bool
    users: list[RecordDict]


class UserResponseSchema(BaseModel):
    success: bool
    user: RecordDict
    subscriptions: list[RecordDict]


class CreatedUsersResponseSchema(BaseModel):
    success: bool
    message: str
    users: list[RecordDict]
