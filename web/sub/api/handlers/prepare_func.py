import base64  # noqa: I001
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse, quote

from web.sub.template_inputs import create_vpn_like_user as create_vpn_like_user
from web.sub.template_inputs import resolve_user_template as resolve_user_template
from web.sub.template_inputs import urlsafe_address as urlsafe_address


def error_messages_for_client(*messages: str):
    tmp = 'vless://00000000-0000-0000-0000-000000000000@127.0.0.1:443?encryption=none#{}'
    return [tmp.format(quote(msg)) for msg in messages]


def process2vpn_client_format(any_obj: str | list[str], description: str = None) -> str:
    if isinstance(any_obj, list):
        any_obj = '\n'.join(any_obj)
    if description is not None:
        any_obj = f"#note:{quote(description)}\n{any_obj}"
    return base64.b64encode(any_obj.encode()).decode()


def normalize_url(url: str) -> str:
    parsed = urlparse(url)

    query_params = parse_qsl(parsed.query, keep_blank_values=True)

    normalized_query = urlencode(query_params, quote_via=quote)

    return urlunparse(parsed._replace(query=normalized_query))
