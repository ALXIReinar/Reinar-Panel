from pydantic import AliasChoices, BaseModel, Field, JsonValue, field_validator

from web.schemas.response_schema import DatabaseRow, MessageResponse


class SubPlanCreateSchema(BaseModel):
    """Схема для создания группы подписок"""

    title: str = Field(..., min_length=1, max_length=128, description="Название группы")


class OfferLimits(BaseModel):
    traffic_limit_day_mb: int | None = Field(
        None,
        ge=-1,
        le=2**63 - 1,
        validation_alias=AliasChoices("traffic_limit_day_mb", "traffic_limit_day"),
        description="Суточный лимит в МБ. Пропуск при PUT сохраняет, null или -1 снимает. 0 означает 0 МБ.",
    )
    traffic_limit_mb: int | None = Field(
        None,
        ge=-1,
        le=2**63 - 1,
        validation_alias=AliasChoices("traffic_limit_mb", "traffic_limit_total"),
        description="Общий лимит в МБ. Пропуск при PUT сохраняет, null или -1 снимает. 0 означает 0 МБ.",
    )

    @field_validator("traffic_limit_day_mb", "traffic_limit_mb")
    @classmethod
    def normalize_limit(cls, value: int | None) -> int | None:
        return None if value == -1 else value


class OfferCreate(OfferLimits):
    ttl_days: int = Field(gt=0, le=32767)
    cost: int = Field(ge=0, le=2**63 - 1, description="Стоимость в копейках")
    infinite_traffic: bool = False
    infinite_expire: bool = False
    is_active: bool = False
    position: int | None = Field(None, ge=-32768, le=32767)


class OfferDeleted(BaseModel):
    success: bool


class OfferCreated(BaseModel):
    success: bool
    offer_id: int


class SubPlanOfferSchema(OfferLimits):
    offer_id: int
    ttl_days: int | None = Field(None, gt=0, le=32767, description="Длительность подписки в днях")
    cost: int | None = Field(None, ge=0, le=2**63 - 1, description="Стоимость в копейках")
    infinite_traffic: bool | None = Field(None, description="Отключает проверку обоих лимитов, сохраняя их значения")
    infinite_expire: bool | None = None
    is_active: bool | None = None
    position: int | None = Field(None, ge=-32768, le=32767)


class SubPlanUpdateSchema(BaseModel):
    """Схема для обновления группы подписок"""

    title: str | None = Field(None, min_length=1, max_length=128, description="Название группы")
    description: str | None = Field(None, description="Описание группы")
    is_active: bool | None = Field(None, description="Статус активности группы")
    position: int | None = Field(None)
    hide_config_settings: bool | None = Field(None, description="Скрывать настройки конфига от пользователя")
    offers: list[SubPlanOfferSchema] = Field(default_factory=list)


class SubPlanVnodesSetSchema(BaseModel):
    add_vnodes: list[int] = []
    remove_vnodes: list[int] = []


class PlanOfferSummary(BaseModel):
    offer_id: int
    cost: int
    ttl_days: int
    traffic_limit_day_mb: int | None = None
    traffic_limit_mb: int | None = None
    infinite_traffic: bool | None = None
    infinite_expire: bool | None = None
    is_active: bool | None = None
    position: int | None = None


class PlanLocationSummary(BaseModel):
    node_proto_id: int
    title: str
    country_code: str | None = None


class PlanListItem(DatabaseRow):
    id: int
    title: str
    description: str | None = None
    is_active: bool | None
    position: int | None = None
    hide_config_settings: bool = False
    sub_nodes_count: int
    offers_count: int
    active_subs_count: int = 0
    offers: list[PlanOfferSummary] = Field(default_factory=list)
    locations: list[PlanLocationSummary] = Field(default_factory=list)


class PlanLocation(BaseModel):
    link_id: int
    node_proto_id: int
    node_id: int
    proto_id: int | None
    proto_title: str
    config_link: str | None
    node_title: str | None
    node_ip: str
    country_code: str | None = None
    constant_node_data_obj: JsonValue


class PlanOffer(BaseModel):
    offer_id: int
    cost: int
    ttl_days: int
    traffic_limit_day_mb: int | None
    traffic_limit_mb: int | None
    traffic_day_limit: int | None = Field(description="Прежнее имя traffic_limit_day_mb")
    traffic_limit: int | None = Field(description="Прежнее имя traffic_limit_mb")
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
    hide_config_settings: bool = False
    vnodes: list[PlanLocation]
    offers: list[PlanOffer]


class PlanCreated(MessageResponse):
    plan: int


class PlanUpdated(MessageResponse):
    offer_update_count: int


class PlanLocationsUpdated(BaseModel):
    success: bool
    attach_job_id: str | None
    detach_job_id: str | None
    attache_job_id: str | None
    detache_job_id: str | None


class SubPlansResponseSchema(BaseModel):
    success: bool
    plans: list[PlanListItem]


class SubPlanResponseSchema(BaseModel):
    success: bool
    plan: PlanDetail
