import asyncio
import socket
import sys
from base64 import b64encode
from contextlib import AsyncExitStack

import orjson

from node_client.template_runtime.execution import execute
from node_client.template_runtime.process_limits import restrict_process_creation
from node_client.template_runtime.protocol import TemplateError, read_frame, read_payload, write_frame
from node_client.template_runtime.relay import loopback_relay

_CORE_HOST_POSITION = {"bulk_add_users": 1, "bulk_delete_users": 1, "get_metrics": 0}


async def main(fd: int, permitted: frozenset[str]) -> None:
    reader, writer = await asyncio.open_connection(sock=socket.socket(fileno=fd))
    try:
        await write_frame(writer, {"ready": True})
        while True:
            request = await read_frame(reader)
            payload = await read_payload(reader)
            try:
                args = orjson.loads(payload)
                entrypoint = request["entrypoint"]
                async with AsyncExitStack() as resources:
                    path = request.get("core_socket")
                    if path:
                        index = _CORE_HOST_POSITION[entrypoint]
                        port = await resources.enter_async_context(loopback_relay(path))
                        args[index : index + 2] = ["127.0.0.1", port]
                    execution = execute(
                        request["source"],
                        entrypoint,
                        args,
                        libraries=request["libraries"],
                        permitted=permitted,
                        batch=request.get("batch", False),
                        return_state=request.get("return_state", False),
                        scope_id=request.get("scope"),
                        validate=request.get("validate", False),
                    )
                    # Даже синхронный скрипт не должен задерживать свой сетевой прокси.
                    result = await asyncio.to_thread(asyncio.run, execution) if path else await execution
                if isinstance(result, bytes):
                    await write_frame(writer, {"result": b64encode(result).decode("ascii"), "bytes": True})
                else:
                    await write_frame(writer, {"result": result})
            except TemplateError as exc:
                await write_frame(writer, {"error": exc.code})
            except Exception:
                # Исключения скриптов могут содержать данные пользователей и параметры ядра.
                await write_frame(writer, {"error": "script_failed"})
    except (EOFError, ConnectionError):
        pass
    finally:
        writer.close()
        await writer.wait_closed()


if __name__ == "__main__":
    restrict_process_creation()
    asyncio.run(main(int(sys.argv[1]), frozenset(sys.argv[2:])))
