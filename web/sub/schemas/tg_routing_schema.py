from pydantic import BaseModel

from web.sub.anything import RecordDict


class UserAddSchema(BaseModel):
    tg_id: int
    tg_username: str | None = None
    return_data: bool


class TgUserSubsResponseSchema(BaseModel):
    user_subs: list[RecordDict]


class ShopSubPlansResponseSchema(BaseModel):
    sub_plans: list[RecordDict]
