from fastapi import APIRouter, Response, Request, HTTPException  # noqa: I001
from starlette.responses import JSONResponse

from web.schemas.response_schema import MessageResponse
from web.data.postgres import PgSqlDep
from web.config_dir.config import encryption
from web.schemas.cookie_settings_schema import AccToken, RtToken, JWTCookieDep
from web.schemas.admins_schema import (
    AdminLogInSchema,
    AdminProfileResponseSchema,
    AdminRegSchema,
    AdminSeancesResponseSchema,
    TokenPayloadSchema,
    UpdatePasswSchema,
)
from web.utils.anything import hide_log_param
from web.utils.jwt_factory import issue_aT_rT
from web.utils.logger_config import log_event


router = APIRouter(tags=['admins👤'])


@router.post('/server/admins/sign_up', summary="Регистрация")
async def registration_user(creds: AdminRegSchema, db: PgSqlDep, request: Request):
    insert_attempt = await db.admins.reg_admin(creds.login, creds.passw)

    if not insert_attempt:
        log_event(
            f"Пользователь с email: {hide_log_param(creds.login)} Уже существует", request=request, level='WARNING'
        )
        return JSONResponse(status_code=202, content={"success": False, "message": 'Такой пользователь уже существует'})

    log_event(f"Новый пользователь! email: {hide_log_param(creds.login)}", request=request)
    return {'success': True, 'message': 'Пользователь создан'}


@router.post('/public/admins/login', summary="Вход в аккаунт", response_model=MessageResponse)
async def log_in(creds: AdminLogInSchema, db: PgSqlDep, request: Request):
    db_user = await db.admins.select_admin(creds.login)

    if db_user and encryption.verify(creds.passw, db_user['passw']):
        token_schema = TokenPayloadSchema(
            id=db_user['id'],
            user_agent=request.headers.get('user-agent'),
            ip=request.state.client_ip,
        )
        access_token, refresh_token = await issue_aT_rT(db, token_schema)

        log_event("Пользователь Вошёл в акк | admin_id: %s", db_user['id'], request=request)
        json_response = JSONResponse(status_code=200, content={'success': True, 'message': 'Успешная авторизация!'})

        "Ставим куки"
        json_response.set_cookie('access_token', access_token, **AccToken().model_dump())
        json_response.set_cookie('refresh_token', refresh_token, **RtToken().model_dump())
        return json_response

    log_event(f"Пользователь с email: {hide_log_param(creds.login)} Не смог войти", request=request, level='WARNING')
    return JSONResponse(status_code=401, content='Требуется повторная аутентификация')


@router.put('/private/admins/logout', response_model=MessageResponse)
async def log_out(request: Request, response: Response, db: PgSqlDep, _: JWTCookieDep):
    await db.auth.session_termination(request.state.admin_id, request.state.session_id)
    response.delete_cookie('access_token')
    response.delete_cookie('refresh_token')
    log_event(
        "Пользователь разлогинился | admin_id: %s; s_id: %s",
        request.state.admin_id,
        request.state.session_id,
        request=request,
    )
    return {'success': True, 'message': 'Пользователь вне аккаунта'}


@router.post('/private/admins/seances', summary='Все Устройства аккаунта', response_model=AdminSeancesResponseSchema)
async def show_seances(request: Request, db: PgSqlDep, _: JWTCookieDep):
    log_event(
        "Запрос всех Устройств с акка | admin_id: %s; s_id: %s",
        request.state.admin_id,
        request.state.session_id,
        request=request,
        level='INFO',
    )
    seances = await db.auth.all_seances_user(request.state.admin_id, request.state.session_id)
    return {'seances': seances}


@router.delete('/private/admins/seances/{session_id}', response_model=MessageResponse)
async def revoke_session(session_id: str, request: Request, db: PgSqlDep, _: JWTCookieDep):
    if await db.auth.session_termination(request.state.admin_id, session_id) is None:
        log_event("Активный сеанс не найден", request=request, level="WARNING")
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Сеанс не найден'})
    log_event(f"Сеанс отозван | admin_id: \033[32m{request.state.admin_id}\033[0m", request=request)
    return {'success': True, 'message': 'Сеанс отозван'}


@router.put(
    '/server/admins/passw/set_new_passw',
    description='Серверный эндпоинт. Используется скриптами. Не требует реализации на фронт части',
)
async def reset_password(update_secrets: UpdatePasswSchema, db: PgSqlDep, request: Request):
    hashed_passw = encryption.hash(update_secrets.passw)
    result = await db.admins.set_new_passw(update_secrets.admin_id, hashed_passw)
    if not result:
        log_event(
            f'Не удалось обновить пароль. Админ не найден | unput_admin_id: \033[32m{update_secrets.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Админ с таким id не найден'})

    log_event(f"Юзер сменил Пароль | admin_id: {update_secrets.admin_id}", request=request, level='CRITICAL')
    return {'success': True, 'message': 'Пароль обновлён!'}


@router.get('/private/admins/profile', response_model=AdminProfileResponseSchema)
async def show_admin_profile(request: Request, db: PgSqlDep, _: JWTCookieDep):
    db_admin = await db.admins.admin_info(request.state.admin_id)
    if db_admin is None:
        log_event(
            f'Администратор не найден | admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Администратор не найден'})
    log_event(f'Выдан профиль | admin_id: \033[32m{request.state.admin_id}\033[0m', request=request)
    return {'admin_info': db_admin}
