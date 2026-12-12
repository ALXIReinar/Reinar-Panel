from fastapi import APIRouter, HTTPException
from starlette.requests import Request

from node_client.api.proto_core.write_behind_caching_file import CoreBuffersDep
from node_client.api.sandbox.core_api import call_core_api
from node_client.config import CoreProtoActions
from node_client.schemas.proto_core_users_schema import BaseUserCoreSchema
from node_client.utils.logger_config import log_event

router = APIRouter(prefix='/proto_core', tags=['Protocol Core Users'])


@router.put('/user/bulk/action')
async def bulk_action_users_core(body: BaseUserCoreSchema, request: Request, buffer: CoreBuffersDep):
    """
    Применяет пакет пользователей, отбрасывая устаревшие ревизии до вызова ядра.
    Устаревшие ревизии - операции, которые попадают на исполнение после проведения новых; они десинхронизируют списки пользователей в впн-ядрах
    """
    log_event(
        f"Операция над пользователями | action: \033[33m{body.action}\033[0m; node_proto_id: \033[32m{body.node_proto_id}\033[0m; users_len: \033[0m{len(body.users)}\033[0m",
        request=request,
    )

    async with buffer.config_lock(body.node_proto_id):
        meta = buffer.get_metadata(body.node_proto_id)
        latest = buffer.operation_revisions.get(body.node_proto_id, {})
        revisions = body.revisions or {}
        users = [
            user.model_dump()
            for user in body.users
            if revisions.get(str(user.user_sub_id), 0) > latest.get(str(user.user_sub_id), -1)
        ]
        if not users:
            return {
                'success': True,
                'message': 'В пачке нет новых операций',
                'hot_reload': False,
                'hot_reload_message': '',
            }

        success, msg = True, 'Операция выполнена'
        if body.revisions is not None:
            try:
                await buffer.accept_versioned_users(body.node_proto_id, users, body.action, revisions)
            except OSError as e:
                log_event(
                    f'Не удалось сохранить состояние пользователей | node_proto_id: \033[31m{body.node_proto_id}\033[0m',
                    request=request,
                    level='ERROR',
                )
                raise HTTPException(
                    status_code=503,
                    detail={'success': False, 'message': 'Не удалось сохранить состояние пользователей'},
                ) from e

        hot_reload_success = False
        hot_reload_result = ""

        action_script = (
            meta.get('api_bulk_add_user_script')
            if body.action == CoreProtoActions.word_add
            else meta.get('api_bulk_delete_user_script')
        )

        if action_script and body.core_port:
            try:
                log_event(
                    f"\033[32m[Bulk]\033[0m Попытка hot-reload действия | action: \033[33m{body.action}\033[0m; node_proto_id: \033[32m{body.node_proto_id}\033[0m;",
                    request=request,
                )
                res = await call_core_api(
                    action_script, users, '127.0.0.1', body.core_port, custom_params=body.custom_params
                )
                hot_reload_result = res
                # Скрипты шаблонов ловят ошибки ядра по каждому пользователю сами и возвращают {"success": n, "failed": m}:
                # без этой проверки отказ ядра (например, неверный ключ пользователя) виден только в print скрипта
                failed = res.get('failed') if isinstance(res, dict) else None
                hot_reload_success = not failed
                if failed:
                    log_event(
                        f"\033[32m[Bulk]\033[0m Ядро через API применило операцию не ко всем пользователям — для них изменения дойдут до ядра только после записи конфига | "
                        f"action: \033[33m{body.action}\033[0m; node_proto_id: \033[32m{body.node_proto_id}\033[0m; "
                        f"success: {res.get('success')}; failed: {failed}",
                        request=request,
                        level='WARNING',
                    )
            except Exception as e:
                log_event(f"\033[32m[Bulk]\033[0m Ошибка при hot-reload | err: {e}", request=request, level='ERROR')
                hot_reload_success = False
                hot_reload_result = str(repr(e))

        if body.revisions is None:
            success, msg = await buffer.bulk_action(
                node_proto_id=body.node_proto_id,
                users=users,
                action=body.action,
            )

        log_event(
            f"\033[32m[Bulk]\033[0m Действие в буфере | action: \033[33m{body.action}\033[0m; users_len: \033[31m{len(body.users)}\033[0m; msg: \033[36m{msg}\033[0m",
            request=request,
            level="INFO" if success else "CRITICAL",
        )
        if not success:
            raise HTTPException(status_code=500, detail={"success": False, "message": msg})

        return {
            'success': True,
            'message': 'Действие успешно выполнено',
            'hot_reload': hot_reload_success,
            'hot_reload_message': str(hot_reload_result),
        }
