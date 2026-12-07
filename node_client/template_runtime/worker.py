import asyncio
import socket
import sys
from base64 import b64encode

from node_client.template_runtime.execution import execute
from node_client.template_runtime.protocol import TemplateError, read_frame, write_frame


async def main(fd: int, permitted: frozenset[str]) -> None:
    reader, writer = await asyncio.open_connection(sock=socket.socket(fileno=fd))
    try:
        await write_frame(writer, {"ready": True})
        while True:
            request = await read_frame(reader)
            try:
                result = await execute(
                    request["source"],
                    request["entrypoint"],
                    request["args"],
                    libraries=request["libraries"],
                    permitted=permitted,
                    batch=request.get("batch", False),
                    return_state=request.get("return_state", False),
                )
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
    asyncio.run(main(int(sys.argv[1]), frozenset(sys.argv[2:])))
