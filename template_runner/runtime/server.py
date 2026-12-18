import argparse
import asyncio
import math
import os
import signal
import socket
import sys
import time
from collections import OrderedDict
from contextlib import suppress
from hashlib import sha256
from pathlib import Path
from typing import Any

from template_runner.core.library_policy import (
    POLICY_ENV_VAR,
    MissingPolicyPackagesError,
    ensure_packages_installed,
    load_library_policy,
)
from template_runner.core.protocol import (
    TemplateError,
    read_frame,
    read_payload,
    write_frame,
    write_payload,
)

_MAX_SOURCE_SIZE = 1024 * 1024
_RESPONSE_WRITE_TIMEOUT = 5.0


class Worker:
    def __init__(self, permitted: frozenset[str], *, policy_path: Path | None = None):
        self.permitted = permitted
        self.policy_path = policy_path
        self.process: asyncio.subprocess.Process | None = None

    async def start(self) -> None:
        parent, child = socket.socketpair()
        worker_env = {name: os.environ[name] for name in ("PATH", "PYTHONPATH", POLICY_ENV_VAR) if name in os.environ}
        if self.policy_path is not None:
            worker_env[POLICY_ENV_VAR] = str(self.policy_path)
        try:
            self.process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "template_runner.runtime.worker",
                str(child.fileno()),
                *sorted(self.permitted),
                pass_fds=(child.fileno(),),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
                env=worker_env,
            )
            child.close()
            self.reader, self.writer = await asyncio.open_connection(sock=parent)
            if not (await read_frame(self.reader)).get("ready"):
                raise TemplateError("worker_failed")
        except BaseException:
            parent.close()
            await self.stop()
            raise
        finally:
            child.close()

    async def stop(self) -> None:
        if self.process is None:
            return
        if self.process.returncode is None:
            with suppress(ProcessLookupError):
                os.killpg(self.process.pid, signal.SIGKILL)
        if hasattr(self, "writer"):
            self.writer.close()
        await self.process.wait()
        self.process = None

    async def run(self, request: dict[str, Any], payload: bytes) -> bytes:
        if self.process is None:
            await self.start()
        await write_frame(self.writer, request)
        await write_payload(self.writer, payload)
        return await read_payload(self.reader)


class TemplateServer:
    def __init__(
        self,
        *,
        workers: int,
        queue_limit: int,
        permitted: frozenset[str],
        max_deadline: float,
        base_packages: frozenset[str] | None = None,
        policy_path: Path | None = None,
        check_installed: bool = True,
        policy_context: str | None = None,
    ):
        if workers < 1 or queue_limit < 0 or max_deadline <= 0 or not math.isfinite(max_deadline):
            raise ValueError("Некорректные лимиты исполнителя")
        effective_base = base_packages if base_packages is not None else load_library_policy(policy_path).base
        effective_allowed = effective_base | permitted
        if check_installed:
            ensure_packages_installed(effective_allowed, context=policy_context)
        self.workers = [Worker(permitted, policy_path=policy_path) for _ in range(workers)]
        self.allowed_packages = sorted(effective_allowed)
        self.max_pending = workers + queue_limit
        self.max_deadline = max_deadline
        self.pending = 0
        self.idle: list[Worker] = []
        self.ready = asyncio.Condition()
        self.sources: OrderedDict[str, str] = OrderedDict()
        self.connections: set[asyncio.Task[None]] = set()

    async def start(self, path: Path) -> asyncio.Server:
        path.parent.mkdir(parents=True, exist_ok=True)
        for worker in self.workers:
            async with asyncio.timeout(self.max_deadline):
                await worker.start()
            self.idle.append(worker)
        return await asyncio.start_unix_server(self.handle, path=path)

    async def aclose(self) -> None:
        connections = tuple(self.connections)
        for task in connections:
            task.cancel()
        await asyncio.gather(*connections, return_exceptions=True)
        await asyncio.gather(*(worker.stop() for worker in self.workers))

    async def _run(self, request: dict[str, Any], payload: bytes, deadline: float) -> bytes:
        if self.pending >= self.max_pending:
            raise TemplateError("overloaded")
        self.pending += 1
        worker = None
        try:
            async with asyncio.timeout(deadline - time.monotonic()):
                worker = await self._take_worker(request.get("scope"))
                return await worker.run(request, payload)
        except TimeoutError as exc:
            if worker is not None:
                await worker.stop()
            raise TemplateError("timeout") from exc
        except asyncio.CancelledError:
            if worker is not None:
                await worker.stop()
            raise
        except (OSError, EOFError) as exc:
            if worker is not None:
                await worker.stop()
            raise TemplateError("worker_failed") from exc
        finally:
            if worker is not None:
                async with self.ready:
                    self.idle.append(worker)
                    self.ready.notify_all()
            self.pending -= 1

    async def _take_worker(self, scope: str | None) -> Worker:
        async with self.ready:
            if scope is None:
                await self.ready.wait_for(lambda: bool(self.idle))
                return self.idle.pop(0)
            if not isinstance(scope, str) or len(scope) > 64:
                raise TemplateError("invalid_scope")
            index = int.from_bytes(sha256(scope.encode()).digest()[:4]) % len(self.workers)
            worker = self.workers[index]
            await self.ready.wait_for(lambda: worker in self.idle)
            self.idle.remove(worker)
            return worker

    async def _source(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, script_id: str) -> str:
        source = self.sources.get(script_id)
        if source is None:
            await write_frame(writer, {"error": "source_required"})
            source = (await read_frame(reader)).get("source")
            if not isinstance(source, str):
                raise TemplateError("invalid_source")
            encoded = source.encode()
            if len(encoded) > _MAX_SOURCE_SIZE or sha256(encoded).hexdigest() != script_id:
                raise TemplateError("invalid_source")
            self.sources[script_id] = source
        self.sources.move_to_end(script_id)
        if len(self.sources) > 128:
            self.sources.popitem(last=False)
        return source

    async def _run_until_disconnect(
        self, reader: asyncio.StreamReader, request: dict[str, Any], payload: bytes, deadline: float
    ) -> bytes:
        job = asyncio.create_task(self._run(request, payload, deadline))
        disconnect = asyncio.create_task(reader.read(1))
        try:
            done, _ = await asyncio.wait((job, disconnect), return_when=asyncio.FIRST_COMPLETED)
            if disconnect in done:
                raise EOFError
            return job.result()
        finally:
            disconnect.cancel()
            job.cancel()
            await asyncio.gather(disconnect, job, return_exceptions=True)

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self.connections.add(task)
        write_timeout = min(_RESPONSE_WRITE_TIMEOUT, self.max_deadline)
        aborted = False
        try:
            while True:
                request = await read_frame(reader, frame_timeout=self.max_deadline)
                duration_limit = request.get("deadline")
                if not isinstance(duration_limit, (float, int)):
                    break
                if not math.isfinite(duration_limit):
                    break
                deadline = min(duration_limit, time.monotonic() + self.max_deadline)
                if deadline <= time.monotonic():
                    async with asyncio.timeout(write_timeout):
                        await write_frame(writer, {"error": "timeout"})
                    break
                if request.get("operation") == "allowed_packages":
                    async with asyncio.timeout(deadline - time.monotonic()):
                        await read_payload(reader)
                    async with asyncio.timeout(write_timeout):
                        await write_frame(writer, {"result": self.allowed_packages})
                    continue
                script_id = request.get("script_id")
                if not isinstance(script_id, str):
                    break
                try:
                    async with asyncio.timeout(deadline - time.monotonic()):
                        payload = await read_payload(reader)
                        request["source"] = await self._source(reader, writer, script_id)
                    result = await self._run_until_disconnect(reader, request, payload, deadline)
                except TemplateError as exc:
                    error_frame: dict[str, Any] = {"error": exc.code}
                    if exc.detail:
                        error_frame["detail"] = exc.detail
                    async with asyncio.timeout(write_timeout):
                        await write_frame(writer, error_frame)
                else:
                    async with asyncio.timeout(write_timeout):
                        await write_payload(writer, result)
        except TimeoutError:
            aborted = True
        except (OSError, EOFError, TemplateError):
            pass
        finally:
            try:
                if aborted or writer.transport.get_write_buffer_size() > 0:
                    writer.transport.abort()
                else:
                    writer.close()
                    try:
                        async with asyncio.timeout(write_timeout):
                            await writer.wait_closed()
                    except BaseException:
                        writer.transport.abort()
                        raise
            except (OSError, TimeoutError):
                writer.transport.abort()
            finally:
                if task is not None:
                    self.connections.discard(task)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Локальный исполнитель скриптов шаблонов")
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--socket-mode", type=lambda mode: int(mode, 8), default=0o770)
    parser.add_argument("--role", default=None, help="Роль политики библиотек из YAML (например: admin, sub, node)")
    parser.add_argument("--policy", type=Path, default=None, help="Путь к YAML-файлу политики библиотек")
    parser.add_argument("--allow", action="append", default=[])
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--queue-limit", type=int, default=16)
    parser.add_argument("--max-deadline", type=float, default=30)
    return parser


def resolve_server_policy(
    *,
    role: str | None,
    policy_path: Path | None,
    extra_allow: list[str],
) -> tuple[frozenset[str], frozenset[str], Path, str]:
    policy = load_library_policy(policy_path)
    role_extra = policy.role_extra(role) if role is not None else frozenset()
    permitted = role_extra | frozenset(extra_allow)
    context = f"role={role}, policy={policy.path}" if role is not None else f"policy={policy.path}"
    return policy.base, permitted, policy.path, context


async def serve(args: argparse.Namespace) -> None:
    base_packages, permitted, resolved_policy_path, policy_context = resolve_server_policy(
        role=getattr(args, "role", None),
        policy_path=getattr(args, "policy", None),
        extra_allow=list(args.allow),
    )
    server = TemplateServer(
        workers=args.workers,
        queue_limit=args.queue_limit,
        permitted=permitted,
        max_deadline=args.max_deadline,
        base_packages=base_packages,
        policy_path=resolved_policy_path,
        check_installed=True,
        policy_context=policy_context,
    )
    exited = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, exited.set)
    if args.socket.is_socket():
        args.socket.unlink()
    os.umask(0o007)
    listener = None
    try:
        listener = await server.start(args.socket)
        args.socket.chmod(args.socket_mode)
        if address := os.getenv("NOTIFY_SOCKET"):
            if address.startswith("@"):
                address = "\0" + address[1:]
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
                notify.sendto(b"READY=1", address)
        await exited.wait()
    finally:
        if listener is not None:
            listener.close()
        await server.aclose()
        if listener is not None:
            await listener.wait_closed()
        if args.socket.is_socket():
            args.socket.unlink()


def run_cli(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    try:
        asyncio.run(serve(args))
    except (MissingPolicyPackagesError, FileNotFoundError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    run_cli()
