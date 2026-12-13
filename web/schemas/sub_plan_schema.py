from pydantic import BaseModel, Field, JsonValue

from web.schemas.response_schema import DatabaseRow, MessageResponse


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


class PlanListItem(DatabaseRow):
    id: int
    title: str
    is_active: bool | None
    sub_nodes_count: int
    offers_count: int


class PlanLocation(BaseModel):
    link_id: int
    node_proto_id: int
    node_id: int
    proto_id: int | None
    proto_title: str
    config_link: str | None
    node_title: str | None
    node_ip: str
    constant_node_data_obj: JsonValue


class PlanOffer(BaseModel):
    offer_id: int
    cost: int
    ttl_days: int
    traffic_day_limit: int | None
    traffic_limit: int | None
    infinite_expire: bool | None
    infinite_traffic: bool | None
    position: int | None
    is_active: bool | None


class PlanDetail(DatabaseRow):
    sub_plan_id: int
    title: str
    description: str | None
    is_active: bool | None
    position: int | None
    vnodes: list[PlanLocation]
    offers: list[PlanOffer]


class PlanCreated(MessageResponse):
    plan: int


class PlanUpdated(MessageResponse):
    offer_update_count: int


class PlanLocationsUpdated(BaseModel):
    success: bool
    attache_job_id: str | None
    detache_job_id: str | None


class SubPlansResponseSchema(BaseModel):
    success: bool
    plans: list[PlanListItem]


class SubPlanResponseSchema(BaseModel):
    success: bool
    plan: PlanDetail
