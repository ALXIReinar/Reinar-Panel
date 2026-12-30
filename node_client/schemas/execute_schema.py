import re
import shlex

from pydantic import BaseModel, ConfigDict, Field, field_validator

_DANGEROUS_COMMAND_PATTERNS: tuple[str, ...] = (
    r'[;&|`$]',  # Command injection символы
    r'\$\(',  # Command substitution
    r'[\(\)]',  # Subshell execution
    r'[\{\}]',  # Brace expansion
    r'[<>]',  # Перенаправления ввода/вывода
    r'rm\s+-rf\s+/\*?',  # Рекурсивное удаление от корня
    r':\(\)\{',  # Fork bomb
    r'curl.*\|.*sh',  # Curl pipe to shell
    r'wget.*\|.*sh',  # Wget pipe to shell
    r'\\x[0-9a-fA-F]{2}',  # Hex encoding обход
    r'[\n\r]',  # Newline injection
    r'\$IFS',  # IFS injection
)


class ExecuteCommandSchema(BaseModel):
    """Схема для выполнения команды (defense-in-depth: единые правила с ExecCMDNodeSchema на web)."""

    command: str = Field(..., min_length=2, max_length=100, description="Команда для выполнения")

    @field_validator('command', mode='after')
    @classmethod
    def validate_command(cls, v: str) -> str:
        for pattern in _DANGEROUS_COMMAND_PATTERNS:
            if re.search(pattern, v):
                raise ValueError(f"Команда содержит опасный паттерн: {pattern}")
        try:
            args = shlex.split(v)
        except ValueError as exc:
            raise ValueError(f"Некорректный синтаксис аргументов команды: {exc}") from exc
        if not args:
            raise ValueError("Команда не может быть пустой")
        return v


class ExecuteResponseSchema(BaseModel):
    """Схема ответа после выполнения команды"""

    success: bool
    stdout: str
    stderr: str
    exit_code: int
    command: str
    timed_out: bool = False
    message: str | None = None


class MetricsSchema(BaseModel):
    """Схема запроса метрик виртуальной ноды"""

    model_config = ConfigDict(extra="ignore")

    node_proto_id: int = Field(description='ID виртуальной ноды')
    ack: str | None = Field(
        default=None, pattern='^[a-f0-9]{32}$', description='Последняя порция, зафиксированная в PostgreSQL'
    )
    metrics_port: int = Field(gt=0, le=65535, description='Порт для сбора статистики трафика ядра')
    dry_run: bool = Field(default=False, description='Диагностический опрос без изменения состояния буфера')


class SubscriptionTrafficDelta(BaseModel):
    user_sub_id: int = Field(gt=0, le=2**63 - 1)
    total_mb_used: int = Field(ge=0, le=2**63 - 1)


class MetricsBatch(BaseModel):
    """Неизменяемая порция до получения её batch_id в поле ack."""

    success: bool
    batch_id: str
    previous_ack: str | None
    users_traffic: list[SubscriptionTrafficDelta]
    source: str
    fallback_reason: str | None
