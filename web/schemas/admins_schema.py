import html
import re
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator
from user_agents import parse as parse_user_agent

from web.schemas.response_schema import DatabaseRow


class ValidatePasswSchema(BaseModel):
    passw: str

    @field_validator('passw', check_fields=False, mode='after')
    @classmethod
    def validate_password(cls, value):
        passw = value.strip()
        if len(passw) < 8:
            raise ValueError('String shorter 8 characters')

        if len(passw.encode('utf-8')) > 72:
            raise ValueError('Password too long (max 72 bytes)')
        spec_spell = digit = uppercase = False

        for ch in passw:
            if re.match(r'[А-Яа-я]', ch):
                raise ValueError('Password must consist of English chars only')
            if ch == ' ':
                raise ValueError('Password must not contain spaces')

            if ch.isdigit():
                digit = True
            elif ch in {
                '.',
                ';',
                '\\',
                '!',
                '_',
                '/',
                '&',
                ')',
                '>',
                '$',
                '*',
                '}',
                '=',
                ',',
                '[',
                '#',
                '%',
                '~',
                ':',
                '{',
                ']',
                '?',
                '@',
                "'",
                '(',
                '`',
                '"',
                '^',
                '|',
                '<',
                '-',
                '+',
                '№',
            }:
                spec_spell = True
            elif ch == ch.upper():
                uppercase = True

        if spec_spell and digit and uppercase:
            return passw
        raise ValueError('Password does not match the conditions: 1 Spec char, 1 digit, 1 Uppercase letter')


def parse_device_label(user_agent: str | None) -> str:
    """Нормализованная метка устройства вида 'Browser · OS' без минорной версии браузера."""
    ua = (user_agent or '').strip()
    if not ua:
        return 'Unknown · Unknown'

    parsed = parse_user_agent(ua)
    browser = parsed.browser.family or 'Unknown'
    os_name = parsed.os.family or 'Unknown'
    return f'{browser} · {os_name}'


class TokenPayloadSchema(BaseModel):
    id: int
    user_agent: str = Field('', max_length=200)
    ip: str = Field(max_length=45)  # IPv6 может быть до 45 символов
    device_id: str | None = Field(None, max_length=64)
    device_label: str | None = Field(None, max_length=128)

    @field_validator('user_agent', mode='before')
    @classmethod
    def coerce_user_agent(cls, value: str | None) -> str:
        return '' if value is None else value

    @field_validator('user_agent', mode='after')
    @classmethod
    def sanitize_user_agent(cls, value: str) -> str:
        # Экранируем HTML и удаляем потенциально опасные символы
        sanitized = html.escape(value)
        # Удаляем управляющие символы
        sanitized = ''.join(char for char in sanitized if ord(char) >= 32)
        return sanitized[:200]  # Обрезаем до максимума


class AdminLogInSchema(BaseModel):
    login: str = Field(max_length=128, min_length=3)
    passw: str


class AdminRegSchema(ValidatePasswSchema):
    login: str = Field(max_length=128, min_length=3)


class AdminSession(DatabaseRow):
    session_id: str
    user_agent: str | None
    ip: str
    iat: datetime
    exp: datetime
    is_current: bool
    device_id: str | None = None
    device_label: str | None = None


class AdminProfile(DatabaseRow):
    login: str
    date_register: date | None


class AdminSeancesResponseSchema(BaseModel):
    seances: list[AdminSession]


class AdminProfileResponseSchema(BaseModel):
    admin_info: AdminProfile
