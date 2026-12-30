from datetime import datetime  # noqa: I001

from pydantic import BaseModel, Field
from typing import Literal

from web.schemas.response_schema import DatabaseRow, MessageResponse


class UserCreateItem(BaseModel):
    """Один пользователь для bulk insert"""

    tg_username: str = Field(..., max_length=32, description="Уникальный ник пользователя в ТГ")
    tg_id: int | None = Field(None, description="Telegram ID (опционально)")


class UserBulkCreateSchema(BaseModel):
    """Схема для bulk insert пользователей с опциональной выдачей подписки (F-16)."""

    users: list[UserCreateItem]
    sub_plan_id: int | None = Field(
        None, ge=1, le=2_147_483_647, description="Опциональный тариф для выдачи новым пользователям"
    )
    offer_id: int | None = Field(None, ge=1, le=2_147_483_647, description="Опциональный оффер выбранного тарифа")
    ttl_days: int | None = Field(None, ge=1, le=32767, description="Срок действия подписки в днях (перекрывает оффер)")
    note: str | None = Field(None, max_length=255, description="Заметка к выдаваемой подписке")


class BulkAssignPlanSchema(BaseModel):
    """Массовое назначение тарифа существующим пользователям (F-16)."""

    user_ids: list[int] = Field(..., min_length=1)
    sub_plan_id: int = Field(..., ge=1, le=2_147_483_647)
    offer_id: int | None = Field(None, ge=1, le=2_147_483_647)
    ttl_days: int | None = Field(None, ge=1, le=32767)
    note: str | None = Field(None, max_length=255)


class BulkAssignPlanResponse(MessageResponse):
    assigned_subs_count: int
    events_count: int
    arq_job_ids: str | None = None


class UserBulkUpdateSchema(BaseModel):
    """Схема для bulk update пользователей"""

    user_ids: list[int] = Field(..., description="ID пользователей для операции")
    action: Literal['activate', 'deactivate', 'reset_traffic'] = Field(
        ..., description="Действие: activate | deactivate | reset_traffic"
    )


class SubscriptionBulkAction(BaseModel):
    user_sub_ids: list[int] = Field(min_length=1)
    action: Literal['activate', 'deactivate', 'reset_traffic']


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
    b64_id: str | None = Field(None, max_length=90, min_length=16)
    order_id: int | None = Field(0, ge=0)
    traffic_used_day_mb: int | None = None
    traffic_limit_day_mb: int | None = Field(0, ge=0)
    traffic_used_mb: int | None = None
    traffic_limit_mb: int | None = Field(0, ge=0, description='Пропуск или 0 сохраняет лимит, null снимает его')
    infinite_traffic: bool | None = None
    expire_date: datetime | None = None
    infinite_expire: bool | None = None
    note: str | None = Field(None, max_length=255, description='Заметка к подписке; null очищает поле')


class UserSubAddItem(BaseModel):
    b64_id: str = Field(max_length=90, min_length=16)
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
    note: str | None = Field(None, max_length=255, description='Заметка о причине выдачи подписки')


class UserSubsUpdateSchema(BaseModel):
    user_subs_to_delete: list[int] | None = Field([])
    user_subs_to_add: list[UserSubAddItem] | None = Field([])
    user_subs_to_update: list[UserSubUpdItem] | None = Field([])


class SubscriptionSummary(BaseModel):
    sub_id: int
    sub_plan_title: str
    is_active: bool | None
    is_limited: bool | None
    expire_date: datetime | None
    traffic_used_total: int | None
    traffic_used_today: int | None
    infinite_traffic: bool
    infinite_expire: bool
    note: str | None = None


class UserSummary(DatabaseRow):
    user_id: int
    tg_username: str | None
    online_status: int
    last_activity: datetime | None
    registered_at: datetime | None


class UserListItem(UserSummary):
    subscriptions: list[SubscriptionSummary]


class UserDetail(UserSummary):
    tg_id: int | None


class UserSubscription(DatabaseRow):
    user_sub_id: int
    order_id: int | None
    b64_id: str
    uuid: str
    traffic_used_day_mb: int | None
    traffic_limit_day: int | None
    traffic_used_mb: int | None
    traffic_limit_mb: int | None
    infinite_traffic: bool
    expire_date: datetime | None
    infinite_expire: bool
    is_active: bool | None
    is_limited: bool | None
    sub_bought_at: datetime | None
    sub_plan_id: int
    sub_plan_title: str
    sub_plan_active: bool | None
    note: str | None = None


class CreatedUser(DatabaseRow):
    id: int
    tg_username: str | None


class UsersUpdated(MessageResponse):
    affected_count: int
    events_count: int
    arq_job_ids: str | None


class UsersDeleted(MessageResponse):
    deleted_count: int
    events_count: int
    arq_job_ids: str | list[str]


class SubscriptionId(BaseModel):
    user_sub_id: int
    sub_plan_id: int


class SubscriptionsUpdated(BaseModel):
    success: bool
    updated_subs_ids: list[int | None]
    added_subs_ids: list[SubscriptionId]
    deleted_subs_ids: list[SubscriptionId]
    add_jobs: list[str]
    del_jobs: list[str]


class UsersResponseSchema(BaseModel):
    total: int
    success: bool
    users: list[UserListItem]


class UserResponseSchema(BaseModel):
    success: bool
    user: UserDetail
    subscriptions: list[UserSubscription]


class CreatedUsersResponseSchema(BaseModel):
    success: bool
    message: str
    users: list[CreatedUser]
    assigned_subs_count: int = 0
    arq_job_ids: str | None = None
