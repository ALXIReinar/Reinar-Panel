import argparse
import asyncio
from pathlib import Path

from template_runner.runtime.server import TemplateServer, serve

__all__ = ["TemplateServer", "serve"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Локальный исполнитель скриптов шаблонов")
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--socket-mode", type=lambda mode: int(mode, 8), default=0o770)
    parser.add_argument("--allow", action="append", default=[])
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--queue-limit", type=int, default=16)
    parser.add_argument("--max-deadline", type=float, default=30)
    asyncio.run(serve(parser.parse_args()))
