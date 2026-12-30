from pydantic import BaseModel, Field, field_validator

from web.schemas.response_schema import DatabaseRow

CORE_SLUG_PATTERN = r'^[a-z0-9][a-z0-9_-]{0,31}$'


class CoreItem(DatabaseRow):
    id: int
    slug: str
    title: str
    is_system: bool


class CoreCreateSchema(BaseModel):
    slug: str = Field(..., min_length=1, max_length=32, description='Уникальный slug ядра (lowercase)')
    title: str = Field(..., min_length=1, max_length=64, description='Отображаемое название ядра')

    @field_validator('slug', mode='before')
    @classmethod
    def normalize_slug(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator('slug', mode='after')
    @classmethod
    def validate_slug_chars(cls, value: str) -> str:
        import re

        if not re.fullmatch(CORE_SLUG_PATTERN, value):
            raise ValueError('slug может содержать только a-z, 0-9, _ и - и начинаться с буквы или цифры')
        return value

    @field_validator('title', mode='before')
    @classmethod
    def strip_title(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class CoresResponseSchema(BaseModel):
    success: bool = True
    cores: list[CoreItem]


class CoreCreatedResponseSchema(BaseModel):
    success: bool = True
    core: CoreItem
