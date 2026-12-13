from pydantic import BaseModel

from web.schemas.response_schema import MessageResponse


class WhitelistCommand(BaseModel):
    id: int
    command: str
    is_active: bool | None


class WhitelistResponse(BaseModel):
    commands: list[WhitelistCommand]


class WhitelistUpdated(MessageResponse):
    active_count: int
    inactive_count: int


class WhitelistAdded(MessageResponse):
    white_cmd_ids: list[int]


class WhitelistPartiallyAdded(MessageResponse):
    success_insert_cmds: list[int]


class WhitelistUpdateSchema(BaseModel):
    """Схема для bulk update статусов команд"""

    set_as_active: list[int] = []
    set_as_inactive: list[int] = []


class WhitelistAddSchema(BaseModel):
    """Схема для bulk add команд"""

    commands: list[str]


class WhitelistDeleteSchema(BaseModel):
    """Схема для bulk delete команд"""

    ids: list[int]
