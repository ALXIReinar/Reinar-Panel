from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from web.sub.config_dir.config import env
from web.sub.config_dir.env_modes import PayMode
from web.sub.config_dir.logger_config import log_event

ROBO_PLACEHOLDER_SECRETS = frozenset(
    {
        'your_password_2_here',
        'your_password_1_here',
        'your_shop_login_here',
    }
)


def is_robokassa_webhook_configured(passw_2: str | None) -> bool:
    """Проверяет, что Password2 для вебхука Robokassa задан и не является дефолтной заглушкой."""
    if not passw_2:
        return False
    stripped = passw_2.strip()
    return bool(stripped) and stripped not in ROBO_PLACEHOLDER_SECRETS


class SubUrlSchema(BaseModel):
    b64_id: str = Field(min_length=16, max_length=90)


class CreateRoboPayLinkSchema(BaseModel):
    model_config = ConfigDict(extra='forbid')
    tg_id: int = Field(gt=0)
    sub_plan_id: int
    offer_id: int
    description: str = Field(description='Описание для окна платежа. Например, тарифный план подписки')


class WebhookRoboPayload(BaseModel):
    """
    Пример тела(формы) запроса от Робокассы

    OutSum='345.00',
    InvId=37,
    SignatureValue='178a931e0ebd63530c7377999e45c4f1826a361e7180db9c4d0d206f34445108',
    Shp_user_id=1,
    Shp_sub_plan_id=1,
    Shp_offer_id=2,
    IsTest='1',
    Culture='ru'
    """

    OutSum: str = Field(description="Сумма (Робокасса присылает строкой, например '150.00')")
    InvId: int = Field(description="ID заказа")
    SignatureValue: str = Field(description="Хеш от Робокассы для проверки")

    Shp_user_id: int = Field(description="Кастомный параметр пользователя")
    Shp_sub_plan_id: int = Field(description='Приобретённый тарифный план')
    Shp_offer_id: int = Field(description='ID предложения по подписке')
    IsTest: int = Field(default=0, description='Флаг тестового платежа Robokassa (1 — тест, 0 — боевой)')

    model_config = ConfigDict(extra='allow')
    # Эти поля Робокасса шлет опционально
    # Fee: Optional[str] = None
    # PaymentMethod: Optional[str] = None

    @model_validator(mode='after')
    def validate_robokassa_webhook(self) -> 'WebhookRoboPayload':
        if not is_robokassa_webhook_configured(env.robo_passw_2):
            log_event(
                f'[Robokassa] Вебхук отклонён: не настроен ROBO_PASSW_2 | order_id: \033[31m{self.InvId}\033[0m',
                level='ERROR',
            )
            raise HTTPException(
                status_code=503,
                detail={'success': False, 'message': 'Платёжная система не настроена'},
            )
        expected_is_test = 0 if env.pay_mode == PayMode.PROD else 1
        if self.IsTest != expected_is_test:
            log_event(
                f'[Robokassa] Несоответствие режима IsTest | order_id: \033[31m{self.InvId}\033[0m; is_test: \033[33m{self.IsTest}\033[0m; pay_mode: \033[35m{env.pay_mode}\033[0m',
                level='WARNING',
            )
            raise HTTPException(
                status_code=400,
                detail={'success': False, 'message': 'Режим платежа не соответствует настройкам сервиса'},
            )
        return self
