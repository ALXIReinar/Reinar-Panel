from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

SubscriptionFormat = Literal['happ', 'hiddify', 'karing', 'conf', 'amneziawg']


class PreparedLocation(BaseModel):
    """Готовые варианты, выданные скриптом шаблона."""

    model_config = ConfigDict(extra='forbid', strict=True)

    config_link: dict[str, str | None] = Field(default_factory=dict)
    conf: str | None = None

    def for_client(self, client: str) -> str | None:
        if SupportedVPNClients.formats[client] == SupportedVPNClients.conf:
            return self.conf
        return self.config_link.get(client, self.config_link.get('default'))


class ConfLocation(TypedDict):
    sub_node_id: int
    title: str
    config: str


class SupportedVPNClients:
    happ: str = 'happ'
    hiddify: str = 'hiddify'
    karing: str = 'karing'
    amneziawg: str = 'amneziawg'

    config_link: str = 'config_link'
    conf: str = 'conf'

    formats: dict[str, str] = {
        happ: config_link,
        hiddify: config_link,
        karing: config_link,
        amneziawg: conf,
        conf: conf,
    }
