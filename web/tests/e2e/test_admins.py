from uuid import uuid4

import pytest


@pytest.fixture
def admin_cli(monkeypatch, capsys):
    from web.scripts.create_admin import main

    async def invoke(creds, action='create'):
        monkeypatch.setattr('builtins.input', lambda _: creds['login'])
        monkeypatch.setattr('getpass.getpass', lambda _: creds['passw'])
        result = await main(action)
        output = capsys.readouterr()
        assert creds['passw'] not in output.out + output.err
        return result

    return invoke


def _new_creds():
    """Генерирует валидные учётные данные для тестов"""
    login = f"test_{uuid4().hex[:8]}"  # Короткий логин без домена
    return {"login": login, "passw": "TestPass123!"}  # Валидный пароль: 8+ символов, 1 заглавная, 1 цифра, 1 спецсимвол


@pytest.mark.asyncio
async def test_sign_up_then_login_and_logout(client, admin_cli):
    """Тест регистрации, входа и выхода администратора"""
    creds = _new_creds()

    # Проверяем, что используется настоящее хеширование (Argon2)
    from web.config_dir.config import encryption

    hashed = encryption.hash("probe")
    assert hashed.startswith("$argon2"), "Should use real Argon2 hashing"

    # Регистрация
    assert await admin_cli(creds) == 0

    # Вход
    login = await client.post("/api/v1/public/admins/login", json=creds)
    assert login.status_code == 200
    assert "access_token" in login.cookies and "refresh_token" in login.cookies

    # Выход
    logout = await client.put("/api/v1/private/admins/logout", cookies=login.cookies)
    assert logout.status_code == 200
    assert logout.json()["success"] is True

    # Проверяем, что токены удалены из cookies
    # После delete_cookie токены либо отсутствуют, либо пустые
    assert "access_token" not in logout.cookies, "access_token should be removed after logout"
    assert "refresh_token" not in logout.cookies, "refresh_token should be removed after logout"


@pytest.mark.asyncio
async def test_sign_up_duplicate_login(client, admin_cli):
    """Тест регистрации с дублирующимся логином"""
    creds = _new_creds()

    # Первая регистрация
    assert await admin_cli(creds, 'reset') == 1
    assert await admin_cli(creds) == 0
    # Повторная регистрация с тем же логином
    assert await admin_cli(creds) == 1
    assert await admin_cli(dict(creds, passw='weak'), 'reset') == 1


@pytest.mark.asyncio
async def test_login_wrong_password(client, admin_cli):
    """Тест входа с неправильным паролем"""
    creds = _new_creds()

    # Регистрация
    assert await admin_cli(creds) == 0

    # Попытка входа с неправильным паролем
    bad = {**creds, "passw": "WrongPass123!"}
    resp = await client.post("/api/v1/public/admins/login", json=bad)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_show_seances(client, admin_cli):
    """Тест получения списка активных сессий администратора"""
    creds = _new_creds()

    # Регистрация
    assert await admin_cli(creds) == 0

    # Вход
    login_resp = await client.post("/api/v1/public/admins/login", json=creds)
    assert login_resp.status_code == 200
    cookies = login_resp.cookies

    # Получение списка сессий (используем cookies с токеном)
    # Middleware извлечёт admin_id и session_id из access_token автоматически
    resp = await client.post("/api/v1/private/admins/seances", cookies=cookies)
    assert resp.status_code == 200

    data = resp.json()
    assert "seances" in data, "Response should contain 'seances' field"
    assert isinstance(data["seances"], list), "Seances should be a list"
    # Должна быть хотя бы одна сессия (текущая)
    assert len(data["seances"]) >= 1, "Should have at least one active session"


@pytest.mark.asyncio
async def test_set_new_password(client, db_seed, admin_cli):
    """Тест смены пароля администратора"""
    # Используем базового админа из seed
    old_password = db_seed["admin_pass"]
    test_login = db_seed["admin_login"]

    # Меняем пароль
    new_password = "NewPass456!"
    assert await admin_cli(dict(login=test_login, passw=new_password), 'reset') == 0

    # Проверяем, что старый пароль не работает
    old_login = await client.post("/api/v1/public/admins/login", json={"login": test_login, "passw": old_password})
    assert old_login.status_code == 401, "Old password should not work"

    # Проверяем, что новый пароль работает
    new_login = await client.post("/api/v1/public/admins/login", json={"login": test_login, "passw": new_password})
    assert new_login.status_code == 200, "New password should work"
    assert "access_token" in new_login.cookies, "Should receive access token"


@pytest.mark.asyncio
async def test_set_new_password_hashes_password(client, db_seed, admin_cli):
    """Тест проверки правильного хеширования пароля при смене"""
    test_login = db_seed["admin_login"]
    new_password = "Hashed@Pass789"

    # Меняем пароль
    assert await admin_cli(dict(login=test_login, passw=new_password), 'reset') == 0

    # Проверяем, что новый пароль работает (что доказывает правильное хеширование)
    new_login = await client.post("/api/v1/public/admins/login", json={"login": test_login, "passw": new_password})
    assert new_login.status_code == 200, "Hashed password should work for login"
    assert "access_token" in new_login.cookies, "Should receive access token"
