import base64

from asyncpg import Record
from fastapi import HTTPException, Response
from fastapi.responses import JSONResponse

from web.sub.api.handlers.prepare_func import error_messages_for_client, normalize_url, process2vpn_client_format
from web.sub.config_dir.config import env
from web.sub.config_dir.logger_config import log_event
from web.sub.schemas.subscription_schema import ConfLocation, SupportedVPNClients


class SubMetaFormats:
    happ: str = 'happ'
    conf: str = 'conf'
    amneziawg: str = 'amneziawg'
    karing: str = 'karing'
    hiddify: str = 'hiddify'

    client_formats: tuple[str, ...] = (happ, hiddify, karing, conf)

    @staticmethod
    def conf_format(sub_meta: Record | None, locations: list[ConfLocation], has_errors: bool) -> Response:
        headers = {'Cache-Control': 'no-store', 'Vary': 'User-Agent'}
        if sub_meta is None:
            raise HTTPException(
                status_code=404, detail={'success': False, 'message': 'Подписка недоступна'}, headers=headers
            )
        if not locations and has_errors:
            raise HTTPException(
                status_code=500,
                detail={'success': False, 'message': 'Не удалось подготовить профили'},
                headers=headers,
            )
        return JSONResponse(locations, headers=headers)

    @classmethod
    def happ_format(cls, sub_meta: Record | None, locations: list[ConfLocation], has_errors: bool) -> Response:
        return cls._link_format(sub_meta, locations, has_errors, include_infinite_expiry=True)

    @classmethod
    def karing_format(cls, sub_meta: Record | None, locations: list[ConfLocation], has_errors: bool) -> Response:
        return cls._link_format(sub_meta, locations, has_errors, include_infinite_expiry=False)

    @classmethod
    def _link_format(
        cls,
        sub_meta: Record | None,
        locations: list[ConfLocation],
        has_errors: bool,
        *,
        include_infinite_expiry: bool,
    ) -> Response:
        headers = {'Vary': 'User-Agent'}
        links = []
        if sub_meta is not None:
            headers.update(cls._profile_headers(sub_meta))
            expire_date = sub_meta['expire_date']
            if expire_date is not None:
                headers['Subscription-Userinfo'] += f'; expire={int(expire_date.timestamp())}'
            elif include_infinite_expiry:
                headers['Subscription-Userinfo'] += '; expire=0'
            for location in locations:
                try:
                    links.append(normalize_url(location['config']))
                except ValueError:
                    log_event(
                        f'Некорректная ссылка подписки | sub_node_id: \033[35m{location["sub_node_id"]}\033[0m',
                        level='ERROR',
                    )
                    has_errors = True
            if not links and has_errors:
                links = error_messages_for_client(
                    'Приносим свои извинения за технические неполадки', 'Мы уже знаем об этом и решаем проблему'
                )
        else:
            links = error_messages_for_client(
                'Вы израсходовали лимит трафика за день. Обновите ваш план',
                f'Продлить подписку в нашем боте {env.tg_bot_link}',
            )
        return Response(process2vpn_client_format(links), media_type='text/plain', headers=headers)

    @classmethod
    def transform_to_client_format(
        cls,
        *,
        subscription_client: str,
        sub_meta: Record | None,
        locations: list[ConfLocation],
        has_errors: bool = False,
    ) -> Response:
        formats = {
            SupportedVPNClients.karing: cls.karing_format,
            SupportedVPNClients.conf: cls.conf_format,
            SupportedVPNClients.amneziawg: cls.conf_format,
        }
        formatter = formats.get(subscription_client, cls.happ_format)
        return formatter(sub_meta, locations, has_errors)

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
            'hide-settings': '1' if sub_meta['hide_config_settings'] else '0',
        }
