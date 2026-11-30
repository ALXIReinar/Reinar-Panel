import base64

from asyncpg import Record
from fastapi import Response

from web.sub.config_dir.config import env


class SubMetaFormats:
    @classmethod
    def happ_format(cls, sub_meta: Record | None, locations_b64: str) -> Response:
        headers = {}
        if sub_meta is not None:
            headers = cls._profile_headers(sub_meta)
            expire_date = sub_meta['expire_date']
            expire = int(expire_date.timestamp()) if expire_date is not None else 0
            headers['Subscription-Userinfo'] += f'; expire={expire}'

        return Response(content=locations_b64, media_type='text/plain', headers=headers)

    @classmethod
    def karing_format(cls, sub_meta: Record | None, locations_b64: str) -> Response:
        headers = {}
        if sub_meta is not None:
            headers = cls._profile_headers(sub_meta)
            expire_date = sub_meta['expire_date']
            if expire_date is not None:
                headers['Subscription-Userinfo'] += f'; expire={int(expire_date.timestamp())}'

        return Response(content=locations_b64, media_type='text/plain', headers=headers)

    @classmethod
    def transform_to_client_format(
        cls,
        *,
        subscription_client: str,
        sub_meta: Record | None,
        locations_b64: str,
    ) -> Response:
        formats = {
            'happ': cls.happ_format,
            'karing': cls.karing_format,
        }
        formatter = formats.get(subscription_client, cls.happ_format)
        return formatter(sub_meta, locations_b64)

    @staticmethod
    def _profile_headers(sub_meta: Record) -> dict[str, str]:
        bytes_per_mib = 1024**2
        used = sub_meta['traffic_used_mb'] * bytes_per_mib
        limit = sub_meta['sub_plan_limit'] * bytes_per_mib
        return {
            'Subscription-Userinfo': f'upload=0; download={used}; total={limit}',
            'profile-title': f"base64:{base64.b64encode(sub_meta['title'].encode()).decode()}",
            'profile-update-interval': env.subscription_update_interval,
            'profile-web-page-url': env.tg_bot_link,
            'announce': f"base64:{base64.b64encode(sub_meta['description'].encode()).decode()}",
        }
