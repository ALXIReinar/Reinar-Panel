from datetime import datetime

from pydantic import BaseModel

from web.schemas.response_schema import DatabaseRow


class NodeCounts(BaseModel):
    total: int
    active: int


class VNodeCounts(BaseModel):
    total: int
    registered: int
    failed: int
    pending: int


class UserCounts(BaseModel):
    total: int
    online: int
    active_subs: int
    limited_subs: int


class TrafficTotals(BaseModel):
    total_used_mb: int
    day_used_mb: int


class OutboxCounts(BaseModel):
    pending_count: int
    oldest_pending_at: datetime | None


class OrderTotals(BaseModel):
    paid_24h: int
    revenue_24h_kopecks: int


class DashboardSummary(DatabaseRow):
    nodes: NodeCounts
    vnodes: VNodeCounts
    users: UserCounts
    traffic: TrafficTotals
    outbox: OutboxCounts
    orders: OrderTotals


class OrderItem(DatabaseRow):
    id: int
    user_id: int
    status: int | None
    cost: int
    timestamp: datetime | None
    ttl_days: int | None
    traffic_limit_mb: int | None
    traffic_limit_day_mb: int | None
    infinite_expire: bool
    infinite_traffic: bool


class OutboxEvent(DatabaseRow):
    id: int
    user_sub_id: int
    user_id: int | None = None
    node_proto_id: int
    operation: int
    is_retried: bool | None
    retry_count: int = 0
    next_retry_at: datetime | None = None
    last_error: str | None = None
    created_at: datetime | None


class OrdersResponse(BaseModel):
    orders: list[OrderItem]


class OutboxResponse(BaseModel):
    events: list[OutboxEvent]
