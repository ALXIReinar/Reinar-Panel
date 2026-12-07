from dataclasses import dataclass, field
from inspect import isawaitable
from pathlib import Path
from typing import Any
from uuid import uuid4

from node_client.template_runtime.client import TemplateClient
from node_client.template_runtime.protocol import TemplateError
from node_client.template_runtime.relay import unix_relay


async def invoke_script(script, *args) -> Any:
    result = script(*args)
    return await result if isawaitable(result) else result


@dataclass
class TemplateScript:
    runner: TemplateClient
    source: str
    entrypoint: str
    libraries: str | None
    deadline_seconds: float
    core_port: int | None = None
    scope: str = field(default_factory=lambda: uuid4().hex)

    async def __call__(self, *args) -> Any:
        return await self._run(args)

    async def validate(self) -> None:
        await self._run((), batch=self.entrypoint == "transform", validate=True)

    async def transform_many(self, users: list[dict]) -> list:
        return await self._run((users,), batch=True)

    async def parse_metrics(self, raw, users: dict, local_state: dict) -> Any:
        outcome = await self._run((raw, users, local_state), return_state=True)
        local_state.clear()
        local_state.update(outcome["state"])
        parsed = outcome["value"]
        # Старые парсеры возвращают (трафик, замечания), обычный результат — словарь.
        if outcome["tuple"]:
            return tuple(parsed)
        return parsed

    async def call_core(self, args: tuple, core_port: int) -> Any:
        if self.core_port is None or core_port != self.core_port:
            raise TemplateError("core_port_not_registered")
        path = Path(self.runner.socket_path).with_name(f"core-{uuid4().hex[:16]}.sock")
        async with unix_relay(path, core_port):
            return await self._run(args, core_socket=str(path))

    async def _run(
        self,
        args: tuple,
        *,
        batch: bool = False,
        return_state: bool = False,
        validate: bool = False,
        core_socket: str | None = None,
    ) -> Any:
        return await self.runner.run(
            self.source,
            self.entrypoint,
            args,
            libraries=self.libraries,
            deadline_seconds=self.deadline_seconds,
            scope=self.scope,
            batch=batch,
            return_state=return_state,
            validate=validate,
            core_socket=core_socket,
        )
