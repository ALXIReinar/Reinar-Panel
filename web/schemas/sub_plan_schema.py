from pydantic import BaseModel, Field

from web.utils.anything import RecordDict


class SubPlanCreateSchema(BaseModel):
    """Схема для создания группы подписок"""

    title: str = Field(..., min_length=1, max_length=128, description="Название группы")


class SubPlanUpdateSchema(BaseModel):
    """Схема для обновления группы подписок"""

    title: str | None = Field(None, min_length=1, max_length=128, description="Название группы")
    description: str | None = Field(None, description="Описание группы")
    is_active: bool | None = Field(None, description="Статус активности группы")
    position: int | None = Field(None)
    offers: list["SubPlanOfferSchema"]


class SubPlanOfferSchema(BaseModel):
    id: int = Field(alias="offer_id")
    ttl_days: int | None = Field(None, gt=0, description="Длительность подписки в днях")
    cost: int | None = Field(None, ge=0, description="Стоимость в копейках")
    traffic_limit_day: int | None = Field(None, ge=-1, description="Лимит трафика в МБ (-1 = безлимит)")
    traffic_limit_total: int | None = Field(None)
    infinite_traffic: bool | None = Field(None)
    infinite_expire: bool | None = Field(None)
    is_active: bool | None = Field(None)
    position: int | None = Field(None)


class SubPlanVnodesSetSchema(BaseModel):
    add_vnodes: list[int] = []
    remove_vnodes: list[int] = []


class SubPlansResponseSchema(BaseModel):
    success: bool
    plans: list[RecordDict]


class SubPlanResponseSchema(BaseModel):
    success: bool
    plan: RecordDict
