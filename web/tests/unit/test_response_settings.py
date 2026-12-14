from pydantic import ValidationError

from web.config_dir.config import Settings
from web.main import app


def test_response_models_without_global_switch(monkeypatch):
    """Настройки загружаются без устаревшего флага, схема ответа задаётся маршрутом."""
    monkeypatch.delenv("POST_PROCESSING_RESPONSES", raising=False)
    try:
        Settings()
    except ValidationError as exc:
        raise AssertionError([error["loc"] for error in exc.errors()]) from None
    response = app.openapi()["paths"]["/api/v1/private/admins/profile"]["get"]["responses"]["200"]
    assert response["content"]["application/json"]["schema"]["$ref"] == (
        "#/components/schemas/AdminProfileResponseSchema"
    )
