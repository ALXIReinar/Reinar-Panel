"""Локальное создание администратора и сброс пароля внутри web-service."""

import argparse
import asyncio
import getpass
import warnings

import asyncpg
from pydantic import ValidationError

from web.config_dir.config import encryption, pool_settings
from web.data.sql_queries.admins_sql import AdminsQueries
from web.schemas.admins_schema import AdminRegSchema


async def main(action: str) -> int:
    login = (await asyncio.to_thread(input, 'Логин администратора: ')).strip()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = getpass.getpass('Пароль: ')
            if password != getpass.getpass('Подтверждение пароля: '):
                print('Пароли не совпадают.')
                return 1
        creds = AdminRegSchema(login=login, passw=password)
    except getpass.GetPassWarning:
        print('Для скрытого ввода нужен терминал.')
        return 1
    except ValidationError:
        print(
            'Проверьте логин (3–128 символов) и пароль (от 8 символов до 72 байт, заглавная буква, цифра и спецсимвол).'
        )
        return 1

    async with asyncpg.create_pool(min_size=1, **pool_settings) as pool, pool.acquire() as conn:
        admins = AdminsQueries(conn)
        if action == 'create':
            if not await admins.reg_admin(creds.login, creds.passw):
                print('Логин уже занят.')
                return 1
            print('Администратор создан.')
        elif action == 'reset':
            admin = await admins.select_admin(creds.login)
            if not admin or not await admins.set_new_passw(admin['id'], encryption.hash(creds.passw)):
                print('Администратор не найден.')
                return 1
            print('Пароль изменён.')
        else:
            raise ValueError('Неизвестная команда')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('create', 'reset'), nargs='?', default='create')
    raise SystemExit(asyncio.run(main(parser.parse_args().action)))
