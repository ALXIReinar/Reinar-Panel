import argparse
import asyncio
import sys

from template_runner.core.client import TemplateClient, _run_readiness_check

__all__ = ["TemplateClient"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверка готовности исполнителя template_runner")
    parser.add_argument("--check", dest="socket", required=True, help="Путь к Unix-сокету template_runner")
    parser.add_argument("--deadline", type=float, default=5.0, help="Таймаут проверки в секундах")
    parsed_args = parser.parse_args()
    sys.exit(asyncio.run(_run_readiness_check(parsed_args.socket, parsed_args.deadline)))
