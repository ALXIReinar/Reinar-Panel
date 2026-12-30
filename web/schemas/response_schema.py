from pydantic import BaseModel, model_validator

from web.utils.anything import _record_to_dict


class DatabaseRow(BaseModel):
    """Преобразует запись asyncpg перед проверкой полей ответа."""

    @model_validator(mode="before")
    @classmethod
    def convert_record(cls, value):
        return _record_to_dict(value)


class MessageResponse(BaseModel):
    success: bool
    message: str
