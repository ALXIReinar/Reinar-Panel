from pydantic import BaseModel, ConfigDict, Field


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

    model_config = ConfigDict(extra='allow')
    # Эти поля Робокасса шлет опционально
    # Fee: Optional[str] = None
    # PaymentMethod: Optional[str] = None
