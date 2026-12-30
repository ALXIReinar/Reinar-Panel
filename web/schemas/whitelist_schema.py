from pydantic import BaseModel, Field, field_validator

from web.schemas.response_schema import MessageResponse


class WhitelistCommand(BaseModel):
    id: int
    command: str
    is_active: bool | None
    category: str = 'general'


class WhitelistResponse(BaseModel):
    commands: list[WhitelistCommand]


class WhitelistUpdated(MessageResponse):
    active_count: int
    inactive_count: int
    category_updated_count: int = 0


class WhitelistAdded(MessageResponse):
    white_cmd_ids: list[int]


class WhitelistPartiallyAdded(MessageResponse):
    success_insert_cmds: list[int]


class WhitelistUpdateSchema(BaseModel):
    """Схема для bulk update статусов и категорий команд."""

    set_as_active: list[int] = []
    set_as_inactive: list[int] = []
    set_categories: dict[int, str] = Field(
        default_factory=dict,
        description="Карта id команды -> новая категория (diagnostics, services, core, network, general)",
    )

    @field_validator('set_categories', mode='after')
    @classmethod
    def normalize_categories(cls, value: dict[int, str]) -> dict[int, str]:
        normalized: dict[int, str] = {}
        for cmd_id, cat in value.items():
            cleaned = (cat or '').strip().lower()
            if not cleaned or len(cleaned) > 32:
                raise ValueError('Категория должна быть непустой строкой длиной до 32 символов')
            normalized[int(cmd_id)] = cleaned
        return normalized


class WhitelistAddItem(BaseModel):
    command: str = Field(..., min_length=1, max_length=1000)
    category: str = Field(default='general', min_length=1, max_length=32)

    @field_validator('category', mode='before')
    @classmethod
    def normalize_cat(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value


class WhitelistAddSchema(BaseModel):
    """Схема для bulk add команд (строго список объектов {command, category})."""

    commands: list[WhitelistAddItem]


class WhitelistDeleteSchema(BaseModel):
    """Схема для bulk delete команд"""

    ids: list[int]
