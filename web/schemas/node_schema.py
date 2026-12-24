from datetime import datetime, time  # noqa: I001
from ipaddress import ip_address
from typing import Annotated
from pydantic import Field, BaseModel, IPvAnyAddress, field_validator

from web.config_dir.config import env
from web.schemas.nodes_protocols_schema import VNodeListItem
from web.schemas.response_schema import DatabaseRow, MessageResponse
from web.utils.anything import ip_in_networks

# По nodes.title нод-клиент находит себя (/startup, переменная NODE_TITLE): длина и набор символов —
# такие, чтобы имя без сюрпризов проходило в URL и в install.sh (буквы любых алфавитов, цифры, пробел, _ . -)
NODE_TITLE_PATTERN = r'^[\w .-]+$'


def _normalize_country_code(v: str | None) -> str | None:
    if v is None:
        return None
    cleaned = v.strip().upper()
    if not cleaned:
        return None
    if len(cleaned) != 2 or not cleaned.isascii() or not cleaned.isalpha():
        raise ValueError('country_code должен быть двухбуквенным кодом ISO 3166-1 alpha-2 (например DE, FI, NL)')
    return cleaned


def _validate_private_ip(v: IPvAnyAddress | str | None) -> str | None:
    """Проверяет, что private_ip — валидный IP внутри NODES_PRIVATE_NETWORK и не loopback/link-local."""
    if v is None:
        return None
    try:
        addr = ip_address(str(v).strip())
    except ValueError as exc:
        raise ValueError('private_ip должен быть валидным IP-адресом') from exc
    if addr.is_loopback or addr.is_unspecified or addr.is_link_local:
        raise ValueError('private_ip не может быть loopback, link-local или неопределённым адресом')
    if not ip_in_networks(str(addr), env.nodes_private_network):
        raise ValueError('private_ip должен входить в NODES_PRIVATE_NETWORK')
    return str(addr)


class NodeCreateSchema(BaseModel):
    """Схема для создания физической ноды"""

    ip: IPvAnyAddress = Field(description="Публичный IP адрес")
    private_ip: IPvAnyAddress = Field(description="Приватный IP адрес (WireGuard)")
    api_port: int = Field(..., gt=0, le=65535, description="Порт Node Client API")
    title: str = Field(..., min_length=1, max_length=64, pattern=NODE_TITLE_PATTERN, description="Название ноды")
    is_active: bool = Field(default=True, description="Активна ли нода")
    country_code: str | None = Field(default=None, description="Код страны ISO 3166-1 alpha-2 (DE, FI, NL...)")

    @field_validator('ip', mode='after')
    @classmethod
    def ipvany2str(cls, v):
        return str(v)

    @field_validator('private_ip', mode='after')
    @classmethod
    def validate_private_ip(cls, v):
        return _validate_private_ip(v)

    @field_validator('country_code', mode='before')
    @classmethod
    def validate_country_code(cls, v):
        return _normalize_country_code(v)


class NodesGetSchema(BaseModel):
    is_active: bool | None = None
    limit: int = Field(le=50)
    offset: int = Field(0, ge=0)


class NodeUpdateSchema(BaseModel):
    """Схема для обновления физической ноды"""

    node_id: int | None = Field(None, description='Для совместимости. Должен совпадать с ID в пути')
    ip: str | None = Field(None, description="Публичный IP адрес")
    private_ip: str | None = Field(None, description="Приватный IP адрес")
    api_port: int | None = Field(None, gt=0, le=65535, description="Порт Node Client API")
    title: str | None = Field(
        None, min_length=1, max_length=64, pattern=NODE_TITLE_PATTERN, description="Название ноды"
    )
    is_active: bool | None = Field(None, description="Активна ли нода")
    country_code: str | None = Field(None, description="Код страны ISO 3166-1 alpha-2; null или '' очищает поле")

    @field_validator('private_ip', mode='after')
    @classmethod
    def validate_private_ip(cls, v):
        return _validate_private_ip(v)

    @field_validator('country_code', mode='before')
    @classmethod
    def validate_country_code(cls, v):
        return _normalize_country_code(v)


class GetNodeProtoSchema(BaseModel):
    limit: int = Field(le=30)
    offset: int = Field(0, ge=0)


class StartupRequest(BaseModel):
    node_proto_ids: list[Annotated[int, Field(ge=1, le=2_147_483_647)]] = Field(
        default_factory=list, description="Пустой список = все зарегистрированные ноды"
    )


class NodeReinitSchema(BaseModel):
    """Реинициализация виртуальных нод физической ноды на её нод-клиенте"""

    node_proto_ids: list[Annotated[int, Field(ge=1, le=2_147_483_647)]] = Field(
        default_factory=list, description="ID виртуальных нод этой физической ноды; пустой список = все"
    )


class UserInjector(BaseModel):
    flatten_array_cursor: str
    extractor_script: str | None = None
    libs: str | None = None


class VnodeServiceData(BaseModel):
    node_proto_id: int
    filepath: str
    user_injectors: list[UserInjector]
    reload_command: str | None = None
    config2json_script: str | None = None
    json2config_script: str | None = None
    conf_converter_libs: str | None = None
    api_bulk_add_user_script: str | None = None
    api_bulk_delete_user_script: str | None = None
    metrics_command: str | None = None
    metrics_port: int | None = None
    api_metrics_script: str | None = None
    proto_python_lib: str | None = None
    metrics_parser_code: str | None = None


class StartupResponse(BaseModel):
    node_title: str
    nodes: list[VnodeServiceData]
    missing: list[int]


class PhysicalNode(DatabaseRow):
    ip: str
    private_ip: str | None
    api_port: int
    title: str | None
    is_active: bool | None
    country_code: str | None = None
    created_at: datetime | None
    updated_at: time | None


class NodeVnodesSummary(BaseModel):
    total: int = 0
    ok: int = 0
    pending: int = 0
    failed: int = 0
    ports: list[int] = Field(default_factory=list)


class NodeListItem(PhysicalNode):
    id: int
    binded_vnodes_count: int
    vnodes_summary: NodeVnodesSummary = Field(default_factory=NodeVnodesSummary)


class NodeVitalsResponse(BaseModel):
    success: bool = True
    cpu_pct: float
    ram_pct: float
    ram_used_mb: int
    ram_total_mb: int
    uptime_sec: int
    load_avg: list[float]
    online_peers: int
    vnodes_count: int


class NodeDetail(PhysicalNode):
    node_id: int


class NodeCreated(MessageResponse):
    node_id: int
    node_name: str


class NodeReinitialized(BaseModel):
    success: bool
    registered: list[int]
    removed: list[int]


class NodesResponseSchema(BaseModel):
    nodes: list[NodeListItem]


class NodeResponseSchema(BaseModel):
    node: NodeDetail


class NodeProtocolsResponseSchema(BaseModel):
    protocols: list[VNodeListItem]
