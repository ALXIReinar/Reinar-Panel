from pydantic import BaseModel, ConfigDict, Field


class ExecuteCommandSchema(BaseModel):
    """Схема для выполнения команды"""

    command: str = Field(..., min_length=1, description="Команда для выполнения")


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
