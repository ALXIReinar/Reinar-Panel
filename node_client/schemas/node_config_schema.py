from pydantic import BaseModel, ConfigDict, Field


class ConfigReadSchema(BaseModel):
    """Схема для чтения конфига"""

    model_config = ConfigDict(extra="ignore")

    node_proto_id: int = Field(description="ID виртуальной ноды")
    path: str = Field(..., min_length=1, description="Путь к конфигурационному файлу")
    exclude_users: bool = Field(
        default=True,
        description="Вырезать ли список пользователей из конфига для экономии трафика",
    )


class ConfigWriteSchema(BaseModel):
    """Схема для записи конфига"""

    model_config = ConfigDict(extra="ignore")

    node_proto_id: int = Field(description="ID виртуальной ноды")
    path: str = Field(..., min_length=1, description="Путь к конфигурационному файлу")
    content: str = Field(..., description="Новое содержимое файла")
    tmp_link: str | None = Field(default=None, description="Шаблон ссылки (proto_templates.url_tmp)")
    transfer_users: bool = Field(
        default=False,
        description="Перенести списки пользователей из старого файла в новый (админка: передан flatten_json_users_key)",
    )


class ConfigReadResponseSchema(BaseModel):
    """Схема ответа при чтении конфига"""

    success: bool
    content: str
    path: str


class ConfigWriteResponseSchema(BaseModel):
    """Схема ответа при записи конфига"""

    success: bool
    message: str
    path: str
    config_link: str | None = None


class ConfigBackupsRequestSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    node_proto_id: int = Field(description="ID виртуальной ноды")
    path: str = Field(..., min_length=1, description="Путь к конфигурационному файлу")


class ConfigBackupItemSchema(BaseModel):
    version_id: str
    filename: str
    created_at: str
    size_bytes: int


class ConfigBackupsResponseSchema(BaseModel):
    success: bool = True
    path: str
    backups: list[ConfigBackupItemSchema]


class ConfigBackupReadRequestSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    node_proto_id: int = Field(description="ID виртуальной ноды")
    path: str = Field(..., min_length=1, description="Путь к конфигурационному файлу")
    version_id: str = Field(..., min_length=1, max_length=255, description="Имя файла бэкапа")
    exclude_users: bool = Field(
        default=True,
        description="Вырезать список пользователей из бэкапа перед отдачей для diff на фронте",
    )


class ConfigBackupReadResponseSchema(BaseModel):
    success: bool = True
    version_id: str
    path: str
    content: str


class ConfigRollbackRequestSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    node_proto_id: int = Field(description="ID виртуальной ноды")
    path: str = Field(..., min_length=1, description="Путь к конфигурационному файлу")
    version_id: str = Field(..., min_length=1, max_length=255, description="Имя файла бэкапа")
    tmp_link: str | None = Field(default=None, description="Шаблон ссылки (proto_templates.url_tmp)")
    transfer_users: bool = Field(
        default=False,
        description="Перенести текущих пользователей из активного конфига при откате",
    )


class ConfigRollbackResponseSchema(BaseModel):
    success: bool = True
    message: str
    path: str
    config_link: str | None = None
    restored_version_id: str
