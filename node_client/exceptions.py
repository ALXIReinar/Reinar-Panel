class NodeInitError(Exception):
    """Ошибка валидации или компиляции параметров виртуальной ноды при регистрации."""

    def __init__(self, node_proto_id: int | None, field: str, reason: str):
        # None — если в данных от админки нет самого node_proto_id
        self.node_proto_id = node_proto_id
        self.field = field
        self.reason = reason
        super().__init__(f"Ошибка инициализации виртуальной ноды {node_proto_id} (поле: '{field}'): {reason}")


class AdminPanelError(RuntimeError):
    """Админка недоступна или отказала в данных для инициализации (/startup)."""


class NodeNotRegisteredError(Exception):
    """Исключение при обращении к незарегистрированной виртуальной ноде."""

    def __init__(self, node_proto_id: int):
        self.node_proto_id = node_proto_id
        super().__init__(f"Виртуальная нода {node_proto_id} не зарегистрирована в нод-клиенте")


class NodeStateCorruptedError(RuntimeError):
    """Состояние виртуальной ноды (.state.json) повреждено; мутации заблокированы во избежание потери пользователей."""

    def __init__(self, node_proto_id: int, reason: str = "повреждён файл состояния .state.json"):
        self.node_proto_id = node_proto_id
        self.reason = reason
        super().__init__(f"Виртуальная нода {node_proto_id}: {reason}")


class NodeAuditError(ValueError):
    """Ошибка строгого аудита виртуальной ноды при регистрации или реинициализации."""

    def __init__(self, node_proto_id: int, reason: str):
        self.node_proto_id = node_proto_id
        self.reason = reason
        super().__init__(reason)
