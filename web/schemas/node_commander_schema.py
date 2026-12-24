import re  # noqa: I001
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, IPvAnyAddress, Field, field_validator

from web.utils.anything import Constants
from web.schemas.response_schema import DatabaseRow, MessageResponse
from web.utils.logger_config import log_event  # noqa: F401


class RemoteExecBaseSchema(BaseModel):
    node_proto_id: int
    private_ip: IPvAnyAddress | None = None
    api_port: int | None = Field(default=None, gt=0, le=65535)


class ExecCMDNodeSchema(RemoteExecBaseSchema):
    cmd: str = Field(..., min_length=2, max_length=100)

    @field_validator('cmd', mode='after')
    @classmethod
    def validate_command(cls, v: str):
        """
        Валидация команды на безопасность

        Returns:
            (is_valid, error_message)
        """
        dangerous_patterns = [
            r'[;&|`$]',  # Command injection символы
            r'\$\(',  # Command substitution
            r'[\(\)]',  # Subshell execution
            r'[\{\}]',  # Brace expansion
            r'[<>]',  # Любые перенаправления ввода/вывода (>, >>, <, <<, 2>)
            r'rm\s+-rf\s+/\*?',  # Рекурсивное удаление от корня
            r':\(\)\{',  # Fork bomb
            r'curl.*\|.*sh',  # Curl pipe to shell
            r'wget.*\|.*sh',  # Wget pipe to shell
            r'\\x[0-9a-fA-F]{2}',  # Hex encoding обход
            r'[\n\r]',  # Newline injection
            r'\$IFS',  # IFS injection
        ]

        "Откидываем sudo и т.п. команды перед валидацией"
        splitted_cmd = v.split() + [' ']  # для splitted_cmd[1:], чтобы избежать IndexError
        cmd = v if splitted_cmd[0] not in Constants.excluded_commands_words else ' '.join(splitted_cmd[1:])

        "Проверка на опасные паттерны"
        for pattern in dangerous_patterns:
            if re.search(pattern, cmd):
                raise ValueError(f"Команда содержит опасный паттерн: {pattern}")

        return v

    @field_validator('private_ip', mode='after')
    @classmethod
    def validate_private_ip(cls, v):
        return str(v) if v is not None else None


class ReadConfigSchema(BaseModel):
    node_proto_id: int
    flatten_json_users_key: list[str] = Field(
        default=None,
        description="Ключ к списку пользователей в конфиге. При чтении с админки этот объект вырезается во избежание лишних сетевых расходов",
    )


class WriteConfigSchema(BaseModel):
    node_proto_id: int
    file_content: str
    flatten_json_users_key: list[str] | None = Field(
        None, description='Ключ к списку пользователей в конфиге. При записи этот объект переносится из старого файла'
    )


class UserCoreProtoActionSchema(BaseModel):
    uuid: str = Field(
        max_length=36,
        description='Буквенный ID пользователя, обычно используется в списках пользователей в ядрах протоколов',
    )
    user_sub_id: int = Field(description='ID подписки')
    action: Literal['add', 'delete']
    node_proto_id: int


class CommandExecuted(BaseModel):
    success: bool
    stdout: str | None
    stderr: str | None
    timed_out: bool = False
    message: str | None = None


class ConfigRead(MessageResponse):
    file_content: str
    active_subs_count: int = 0


class ConfigBackupItem(BaseModel):
    version_id: str
    filename: str
    created_at: str
    size_bytes: int


class ConfigBackupsResponse(BaseModel):
    success: bool = True
    node_proto_id: int
    path: str
    backups: list[ConfigBackupItem]


class ConfigBackupReadResponse(MessageResponse):
    node_proto_id: int
    version_id: str
    path: str
    file_content: str


class ConfigRollbackRequest(BaseModel):
    node_proto_id: int = Field(..., ge=1)
    version_id: str = Field(..., min_length=1, max_length=255)
    flatten_json_users_key: list[str] | None = Field(
        None,
        description='Если передано, переносит текущих пользователей в восстанавливаемый конфиг',
    )


class ConfigRollbackResponse(MessageResponse):
    tip: str
    sub_ready_link: str | None
    restored_version_id: str


class ConfigWritten(MessageResponse):
    tip: str
    sub_ready_link: str | None


class CoreActionQueued(MessageResponse):
    job_id: str


class CommandHistoryItem(DatabaseRow):
    id: int
    status: int
    command: str
    exit_code: int | None
    node_proto_id: int | None
    api_port: int | None
    private_ip: str | None
    created_at: datetime | None
    updated_at: datetime | None
    status_code: int | None
    node_success: bool | None


class CommandHistoryDetail(CommandHistoryItem):
    stdout: str | None
    stderr: str | None
    exception_text: str | None


class CommandDetailResponse(BaseModel):
    record: CommandHistoryDetail


class CommandHistoryResponseSchema(BaseModel):
    records: list[CommandHistoryItem]
