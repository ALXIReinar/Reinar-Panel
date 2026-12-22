from typing import Annotated, Literal

from fastapi.params import Depends
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

from web.schemas.response_schema import DatabaseRow, MessageResponse


class GetTmpSchema(BaseModel):
    last_id: int | None = None
    sort_by: Literal['asc', 'desc'] = 'desc'
    limit: int = Field(default=20, gt=0, le=100)
    search: str | None = Field(default=None, description='Поиск по title с поддержкой wildcard *')
    core_id: int | None = Field(default=None, ge=1, le=32767, description='Фильтр по ID VPN-ядра')
    status: int | None = Field(default=None, ge=1, le=2, description='1 — системный, 2 — пользовательский')
    is_accepted: bool | None = Field(default=None, description='Фильтр по принятым шаблонам')


GetTmpSchema = Annotated[GetTmpSchema, Depends()]


class AddTmpSchema(BaseModel):
    title: str = Field(..., min_length=1, max_length=32, description='Имя шаблона')
    core_id: int = Field(..., ge=1, le=32767, description='ID VPN-ядра из справочника nodes_cores')


class CommandUpdateItemSchema(BaseModel):
    title: str = Field(..., min_length=1, max_length=256, description="Название команды")
    command: str = Field(..., min_length=1, description="CLI команда для выполнения")


class ProbeDataSchema(BaseModel):
    model_config = ConfigDict(extra='forbid')

    constant_node_data_obj: dict | None = Field(
        None,
        description='Мок-константы виртуальной ноды (constant_node_data_obj) для динамического пробинга',
    )
    config_link: str | None = Field(
        None,
        description='Мок-заготовка config_link для динамического пробинга prepare_sub',
    )


class UpdateTmpSchema(BaseModel):
    description: str | None = None
    title: str | None = Field(None, min_length=1, max_length=32, description='Имя шаблона')
    core_id: int | None = Field(None, ge=1, le=32767, description='ID VPN-ядра из справочника nodes_cores')
    url_tmp: str | None = Field(
        None, min_length=1, description='Маркеры {{ключ}} берутся из конфига, аргументы {имя} задаёт скрипт выдачи'
    )
    required_user_data_obj: dict | None = Field(None, description='Обязательные данные пользователя с маркерами')
    constant_user_data_obj: dict | None = Field(None, description='Константные данные пользователя')
    proto_python_lib: Annotated[str, Field(max_length=512)] | None | Literal[0] = Field(
        0, description='Библиотека для hot-reload (grpcio, requests)'
    )
    sub_prepare_script: str | None | Literal[0] = Field(0, description='Скрипт подготовки подписки')
    sub_required_libs: Annotated[list[str] | str, Field(max_length=512)] | None | Literal[0] = Field(
        0, description='Требуемые библиотеки для подписки'
    )
    api_bulk_delete_user_script: str | None | Literal[0] = Field(
        0, description='Python скрипт для bulk удаления пользователей'
    )
    api_bulk_add_user_script: str | None | Literal[0] = Field(
        0, description='Python скрипт для bulk добавления пользователей'
    )
    metrics_parser_code: str | None = Field(None, description='Код парсера метрик')
    metrics_command: str | None = Field(None, description='Команда получения метрик')
    bulk_delete_script_custom_params: dict | None = Field(
        None, description='Кастомные параметры для bulk delete скрипта'
    )
    bulk_add_script_custom_params: dict | None = Field(None, description='Кастомные параметры для bulk add скрипта')
    api_metrics_script: str | None | Literal[0] = Field(0, description='Python скрипт для получения метрик через API')
    is_accepted: bool | None = Field(None, description='Принят ли шаблон администратором')
    config2json_script: str | None | Literal[0] = Field(
        0, description='Конвертер-скрпт конфига из его формата в json-структуру(python dict)'
    )
    json2config_script: str | None | Literal[0] = Field(0, description='Конвертер-скрпт из json-структуры в dict')
    conf_converter_libs: str | None | Literal[0] = Field(0)
    cli_cmds: list[CommandUpdateItemSchema] | None = Field(None)
    test_config_link: str | None = Field(
        None,
        description='Тестовая заготовка config_link для динамической проверки prepare_sub до регистрации локаций',
    )
    test_constant_node_data_obj: dict | None = Field(
        None,
        description='Тестовые константы виртуальной ноды (constant_node_data_obj) для проверки prepare_sub до регистрации локаций',
    )
    probe_data: ProbeDataSchema | None = Field(
        None,
        description='Данные виртуальной ноды (constant_node_data_obj, config_link) для динамического пробинга шаблона; {} очищает поле',
    )
    run_probe: bool | None = Field(
        None,
        description='Управление динамическим пробингом: True — обязательно, False — пропустить, None — при наличии данных',
    )

    @field_validator('required_user_data_obj')
    @classmethod
    def required_user_data_validator(cls, v):
        if v is not None:
            # Проверка, что все значения - строки с маркерами или обычные значения
            for key, value in v.items():
                if not isinstance(value, str):
                    raise ValueError(f'Значение поля "{key}" должно быть строкой с маркером или обычным значением')
            for key, marker in (('user_uuid', '{USER_UUID}'), ('user_sub_id', '{USER_SUB_ID}')):
                if v.get(key) != marker:
                    raise ValueError(f'Поле "{key}" должно содержать маркер {marker}')
        return v

    @field_validator('constant_user_data_obj')
    @classmethod
    def constant_user_data_validator(cls, v):
        if v is not None and {'user_uuid', 'user_sub_id'} & v.keys():
            raise ValueError('Константы шаблона не могут переопределять user_uuid или user_sub_id')
        return v

    @field_validator('sub_required_libs', mode='after')
    @classmethod
    def sub_required_libs_validator(cls, v):
        if isinstance(v, list):
            return ','.join(v)
        return v


class TemplateListItem(DatabaseRow):
    id: int
    title: str
    url_tmp: str | None
    status: int
    is_accepted: bool | None
    proto_python_lib: str | None
    check_status: str | None
    core_id: int
    core_title: str


class TemplateCommands(BaseModel):
    commands: list[CommandUpdateItemSchema | str]


class TemplateInjector(BaseModel):
    extractor_script: str
    flatten_array_cursor: str
    libs: str | None


class TemplateDetail(TemplateListItem):
    required_user_data_obj: JsonValue
    constant_user_data_obj: JsonValue
    sub_prepare_script: str | None
    sub_required_libs: str | None
    api_bulk_delete_user_script: str | None
    metrics_parser_code: str | None
    metrics_command: str | None
    bulk_delete_script_custom_params: JsonValue
    api_metrics_script: str | None
    api_bulk_add_user_script: str | None
    bulk_add_script_custom_params: JsonValue
    description: str | None
    json2config_script: str | None
    config2json_script: str | None
    conf_converter_libs: str | None
    cli_cmds: TemplateCommands | None
    probe_data: JsonValue
    user_injectors: list[TemplateInjector]


class TemplateWarning(BaseModel):
    field: str
    token: str
    message: str


class TemplateUpdated(MessageResponse):
    warnings: list[TemplateWarning] = Field(default_factory=list)


class TemplateCreated(MessageResponse):
    template_id: int


class TemplatesResponseSchema(BaseModel):
    success: bool
    templates: list[TemplateListItem]
    total: int
    counts_by_core: dict[int, int] = Field(default_factory=dict)


class TemplateResponseSchema(BaseModel):
    success: bool
    template: TemplateDetail


class EditUserInjectorsSchema(BaseModel):
    user_injectors: list["UserInjector"] = Field(
        description='State инжекторов шаблона. Передавать Итоговое состояние ВСЕХ инжекторов, если произошло хотя бы одно изменение'
    )
    test_constant_node_data_obj: dict | None = Field(
        None,
        description='Тестовые параметры виртуальной ноды (constant_node_data_obj) для проверки пакетного контракта экстракторов',
    )
    run_probe: bool | None = Field(
        None,
        description='Управление динамическим пробингом: True — обязательно, False — пропустить, None — при наличии данных',
    )


class UserInjector(BaseModel):
    flatten_array_cursor: str = Field(max_length=1024)
    extractor_script: str = Field(min_length=1, max_length=256 * 1024)
    libs: list[str] | str | None = Field(None, description='Требуемые библиотеки для подписки')

    @field_validator('libs', mode='after')
    @classmethod
    def libs_validator(cls, v):
        if isinstance(v, list):
            return ','.join(v)
        return v
