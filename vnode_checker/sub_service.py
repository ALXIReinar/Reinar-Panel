import base64
import binascii
from urllib.parse import quote

from vnode_checker.panel_api import Http


def decode_sub(body: str) -> list[str]:
    raw = "".join(body.split())
    raw += "=" * (-len(raw) % 4)
    try:
        decoded = base64.b64decode(raw, altchars=b"-_", validate=True).decode("utf-8")
    except (ValueError, binascii.Error):
        raise ValueError("Саб-сервис вернул подписку с неверной кодировкой") from None
    return [line.strip() for line in decoded.splitlines() if line.strip()]


class SubService:
    def __init__(self, url: str, http: Http):
        self.url = url
        self.http = http

    def links(self, token: str, output_format: str = "happ") -> list[str]:
        path = f"/api/v1/public/sub/{quote(token, safe='')}"
        response = self.http.response("GET", self.url, path, params={"format": output_format})
        return decode_sub(response.text)

    def profiles(self, token: str) -> list[dict]:
        path = f"/api/v1/public/sub/{quote(token, safe='')}"
        response = self.http.response("GET", self.url, path, params={"format": "conf"})
        data = response.json()
        if not isinstance(data, list) or any(
            not isinstance(item, dict)
            or not isinstance(item.get("title"), str)
            or not isinstance(item.get("config"), str)
            or type(item.get("sub_node_id")) is not int
            for item in data
        ):
            raise ValueError("Саб-сервис вернул профили в неверном формате")
        return data
