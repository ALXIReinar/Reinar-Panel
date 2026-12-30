from pydantic import BaseModel

from web.schemas.response_schema import DatabaseRow


class SearchInstanceItem(DatabaseRow):
    id: int
    title: str
    node_title: str | None
    proto_port: int | None
    reg_status: int | None


class SearchNodeItem(DatabaseRow):
    id: int
    title: str | None
    ip: str
    country_code: str | None
    is_active: bool | None


class SearchUserItem(DatabaseRow):
    id: int
    tg_username: str | None
    tg_id: int | None
    online_status: int


class SearchPlanItem(DatabaseRow):
    id: int
    title: str
    is_active: bool | None


class SearchTemplateItem(DatabaseRow):
    id: int
    title: str
    core_id: int
    core_title: str
    status: int


class GlobalSearchResponse(BaseModel):
    success: bool = True
    instances: list[SearchInstanceItem]
    nodes: list[SearchNodeItem]
    users: list[SearchUserItem]
    plans: list[SearchPlanItem]
    templates: list[SearchTemplateItem]
