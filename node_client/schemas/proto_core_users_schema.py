from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CoreUserSchema(BaseModel):
    model_config = ConfigDict(extra="allow")

    user_uuid: str = Field(min_length=1, pattern=r"\S")
    user_sub_id: Annotated[int, Field(strict=True, gt=0)] | Annotated[str, Field(min_length=1, pattern=r"\S")]


class BaseUserCoreSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    node_proto_id: int = Field(..., gt=0, description='ID инстанса ядра (виртуальной ноды)')
    core_port: int | None = Field(None, gt=0, le=65535, description='Порт к апи ядра для взаимодействия через скрипты')
    custom_params: dict | None = Field(
        None, description='Зависимости для скрипта, которые идут отдельно от объекта пользователя'
    )
    users: list[CoreUserSchema] = Field(..., description='Список объектов пользователей')
    action: Literal["add", "delete"] = Field(description="Операция: 1/'add' - добавление, 2/'delete' - удаление")
    revisions: dict[str, Annotated[int, Field(strict=True, gt=0)]] | None = None

    @model_validator(mode="after")
    def validate_revisions(self):
        if self.revisions is not None:
            sub_ids = {str(user.user_sub_id) for user in self.users}
            if len(sub_ids) != len(self.users) or self.revisions.keys() != sub_ids:
                raise ValueError("На каждую подписку в пачке требуется ровно одна ревизия")
        return self

    @field_validator("action", mode="before")
    @classmethod
    def convert_int_to_str(cls, value):
        mapping = {1: "add", 2: "delete"}
        return mapping.get(value, value)
