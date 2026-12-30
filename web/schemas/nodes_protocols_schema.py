from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, JsonValue, field_validator
from pydantic_core.core_schema import ValidationInfo

from web.schemas.response_schema import DatabaseRow


def validate_node_constants(value: dict) -> dict:
    if {'user_uuid', 'user_sub_id'} & value.keys():
        raise ValueError('Константы ноды не могут переопределять user_uuid или user_sub_id')
    return value


NodeConstants = Annotated[dict, AfterValidator(validate_node_constants)]


class UpdateNodeProtoSchema(BaseModel):
    """
    Схема для обновления виртуальной ноды

    - reload_core_command. Если пользователь оставляет значение без изменений, должно быть 0. NULL используется в качестве функционального значения, которое учитывается в обработках!
    """

    config_path: str | None = Field(None, min_length=1, description="Путь к конфигу протокола")
    title: str | None = Field(None, min_length=1, max_length=30, description="Название виртуальной ноды")
    metrics_port: int | None = Field(None, ge=1, le=65535, description="Порт для сбора метрик трафика")
    proto_port: int | None = Field(None, ge=1, le=65535, description="Порт протокола для клиентов")
    sub_node_address: str | None | int = Field(
        0, min_length=3, max_length=255, description="Домен протокола в конфиге клиентов"
    )
    user_visible: bool | None = Field(None, description="Видимость для пользователей")
    constant_node_data_obj: NodeConstants | None = Field(
        None,
        description='Джсон с любыми данными, которые нужны ноде. Доступен в суперобъекте пользователей в скриптах шаблонов',
    )
    reload_core_command: int | str | None = Field(
        0, description='Команда перезагрузки ядра(для обновления массива пользователей для подключения к ядру)'
    )

    metrics_command: Literal[0] | str | None = Field(0, description='Команда сбора метрик')

    @field_validator('reload_core_command', mode='before')
    @classmethod
    def reload_core_command_validate(cls, v, info: ValidationInfo):
        if isinstance(v, int) and v != 0:
            raise ValueError(f'{info.field_name} не может быть числом')
        return v

    @field_validator('proto_port', mode='after')
    @classmethod
    def proto_port_validator(cls, v, info: ValidationInfo):
        if v is not None and info.data.get('metrics_port') is not None:
            if v == info.data['metrics_port']:
                raise ValueError('Порт протокола не может быть равен порту для сбора статистики трафика!')
        return v


class VNodeRegisterSchema(BaseModel):
    tmp_id: int = Field(description='Выступает как np.tmp_id. Protocols были вырезаны', alias='proto_id')
    node_id: int
    title: str
    metrics_port: int | None = Field(None, le=65535, gt=0)
    proto_port: int = Field(le=65535, gt=0)
    config_path: str = Field(None)
    constant_node_data_obj: NodeConstants | None = Field(
        None, description='Входит в состав суперобъекта пользователей(в фарш для котлет нод клиента)'
    )

    sub_node_address: str | None = Field(
        None, description='Нода может прокинуть домен для подключения. Например, если использует tls слой шифрования'
    )
    metrics_command: str | None = Field(None, description='Команда сбора метрик индивидуально для этой Ноды')
    reload_core_command: str | None = Field(None, description='Команда перезагрузки ядра индивидуально для этой Ноды')

    @field_validator('title', mode='after')
    @classmethod
    def title_validator(cls, v):
        if len(v) <= 30:
            return v
        return f'{v[:27]}...'

    @field_validator('proto_port', mode='after')
    @classmethod
    def proto_port_validator(cls, v, info: ValidationInfo):
        metrics_port = info.data.get('metrics_port')
        if metrics_port is not None and metrics_port == v:
            raise ValueError('Metrics Port и Proto Port не могут быть равны')
        return v


class VNodeRegisterResultSchema(BaseModel):
    node_proto_id: int
    status: str | int = Field(description='Принимает: 2 - "success", 3 - "failed". Строки преобразует в int')
    title: str | None = None  # Убрал Field с max_length - контроль в валидаторе
    constant_node_data_obj: NodeConstants | None | int = Field(
        0, description='Входит в состав суперобъекта пользователей(в фарш для котлет нод клиента)'
    )
    reload_core_command: str | None = Field(None)
    metrics_command: str | None = Field(None)
    config_path: str | None = Field(None)
    service_name: str | None = Field(None)
    config_content: str | None = Field(
        None, description='Сырое содержимое конфиг-файла для первого рендеринга config_link'
    )

    @field_validator('title', mode='after')
    @classmethod
    def title_validator(cls, v):
        if v is None:
            return v

        if len(v) <= 30:
            return v
        return f'{v[:27]}...'

    @field_validator('status', mode='after')
    @classmethod
    def status_validator(cls, v):
        status_map = {'success': 2, 'failed': 3}
        if isinstance(v, str) and (int_status := status_map.get(v.lower())):
            return int_status

        if v not in {1, 2, 3}:
            raise ValueError('Статус не может быть вне диапазона 1-3. 1 - "pending", 2 - "success", 3 - "failed"')

        return v


class VNodeCheckItem(BaseModel):
    name: str
    ok: bool
    message: str


class VNodeVerifyResponse(BaseModel):
    success: bool
    is_verified: bool
    verified_at: datetime | None
    user_visible: bool | None
    checks: list[VNodeCheckItem]


class GlobalVNodeFilters(BaseModel):
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    search: str | None = Field(
        None, description="Поиск (* -> %) по title, node_title, node_ip, template_title, proto_port"
    )
    node_id: int | None = Field(None, ge=1, le=2_147_483_647)
    tmp_id: int | None = Field(None, ge=1, le=2_147_483_647)
    core_id: int | None = Field(None, ge=1, le=32_767)
    reg_status: int | None = Field(None, ge=1, le=3)
    user_visible: bool | None = None
    is_active: bool | None = Field(None, description="Активность физической ноды")


class GlobalVNodeSummary(BaseModel):
    total: int = 0
    healthy: int = 0
    failed: int = 0
    pending: int = 0
    hidden: int = 0


class GlobalVNodeItem(DatabaseRow):
    node_proto_id: int
    node_id: int
    node_title: str | None
    node_ip: str
    node_private_ip: str | None
    api_port: int
    node_is_active: bool | None
    country_code: str | None = None
    tmp_id: int | None
    template_title: str | None
    core_id: int | None = None
    core_title: str | None = None
    title: str
    proto_port: int | None
    metrics_port: int | None
    reg_status: int | None
    user_visible: bool | None
    is_verified: bool = False
    verified_at: datetime | None = None
    has_config_link: bool


class GlobalVNodeResponse(BaseModel):
    protocols: list[GlobalVNodeItem]
    total: int
    summary: GlobalVNodeSummary


class VNodeListItem(DatabaseRow):
    node_proto_id: int
    tmp_id: int | None
    template_title: str | None
    core_id: int | None = None
    core_title: str | None = None
    sub_node_address: str | None
    proto_port: int | None
    metrics_port: int | None
    user_visible: bool | None
    is_verified: bool = False
    verified_at: datetime | None = None
    title: str
    reg_status: int | None
    config_link: str | None
    config_path: str | None


class VNodeDetail(VNodeListItem):
    node_id: int
    ip: str
    private_ip: str | None
    api_port: int
    is_active: bool | None
    node_title: str | None
    country_code: str | None = None
    active_subs_count: int = 0
    created_at: datetime | None
    updated_at: datetime | None
    constant_node_data_obj: JsonValue
    reload_core_command: str | None
    metrics_command: str | None
    service_name: str | None


class NodeProtocolResponseSchema(BaseModel):
    node_protocol: VNodeDetail
