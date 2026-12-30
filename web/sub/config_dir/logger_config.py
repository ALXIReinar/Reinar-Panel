import os  # noqa: I001
import inspect
import re
from copy import deepcopy

import orjson
from datetime import datetime, UTC

import logging
from logging.config import dictConfig

from typing import Literal, Any

from starlette.requests import Request
from starlette.websockets import WebSocket

from web.sub.config_dir.config import env, LOG_DIR, ARQ_LOG_DIR


class JsonFormatter(logging.Formatter):
    def format(self, record):
        log_entry = {
            "@timestamp": datetime.now(UTC).isoformat() + "Z",
            "level": record.levelname,
            "message": record.getMessage(),
            "service": "web-panel_app",
            "environment": env.app_mode,
            "method": record.__dict__.get('method', ''),
            "url": str(record.__dict__.get('url', '')),
            "func": record.__dict__.get('func', 'unknown_function'),
            "location": record.__dict__.get('location', 'unknown_location'),
            "line": record.__dict__.get('line', 0),
            "ip": str(record.__dict__.get('ip', '')),
        }

        # Добавляем дополнительные поля из extra (для HTTP метрик и ресурсов)
        # Берем значения напрямую из __dict__ чтобы сохранить типы (числа остаются числами)
        extra_fields = [
            'http_status',
            'response_time',
            'cpu_percent',
            'memory_percent',
            'memory_used_mb',
            'memory_total_mb',
            'metric_type',
        ]
        for key in extra_fields:
            log_entry[key] = record.__dict__.get(key, '')

        try:
            return orjson.dumps(log_entry).decode('utf8')
        except (TypeError, ValueError) as e:
            fallback_entry = {
                "@timestamp": datetime.now(UTC).isoformat() + "Z",
                "level": record.levelname,
                "message": str(record.getMessage()),
                "service": "sub-service",
                "error": f"orjson serialization failed: {str(e)}",
            }
            return orjson.dumps(fallback_entry).decode('utf8')


lvls = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}

logger_settings = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "()": "colorlog.ColoredFormatter",
            "format": "%(log_color)s%(levelname)-8s%(reset)s | "
            "\033[32mD%(asctime)s\033[0m | "
            "\033[34m%(method)s\033[0m \033[36m%(url)s\033[0m | "
            "%(cyan)s%(location)s:%(reset)s def %(cyan)s%(func)s%(reset)s(): line - %(cyan)s%(line)d%(reset)s - \033[34m%(ip)s\033[0m "
            "%(message)s",
            "datefmt": "%d-%m-%Y T%H:%M:%S",
            "log_colors": {
                "DEBUG": "white",
                "INFO": "green",
                "WARNING": "yellow",
                "ERROR": "red",
                "CRITICAL": "bold_red",
            },
        },
        "json": {"()": JsonFormatter},
    },
    "filters": {},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "default", "level": "DEBUG"},
        "json_file": {
            "class": "logging.handlers.TimedRotatingFileHandler",
            "level": "DEBUG",
            "formatter": "json",
            "filename": LOG_DIR / "app.log.jsonl",
            "when": "midnight",
            "backupCount": 30,
            "encoding": "utf8",
            "filters": [],
        },
    },
    "loggers": {"prod_log": {"handlers": ["console", "json_file"], "level": "DEBUG", "propagate": False}},
}

dictConfig(logger_settings)
logger = logging.getLogger('prod_log')

logger_settings_arq = deepcopy(logger_settings)
logger_settings_arq['formatters']['default']['format'] = (
    "%(log_color)s%(levelname)-8s%(reset)s | \033[32mD%(asctime)s\033[0m | %(cyan)s%(location)s:%(reset)s def %(cyan)s%(func)s%(reset)s(): line - %(cyan)s%(line)d%(reset)s %(message)s"
)
logger_settings_arq["handlers"]["json_file"]["filename"] = ARQ_LOG_DIR / "app.log"


def get_client_ip(request: Request) -> str:
    """
    IP клиента для логов. Та же логика, что web/utils/anything.py:resolve_client_ip у админки

    X-Forwarded-For учитывается только от доверенного прокси (TRUSTED_PROXIES, caddy); за прокси клиент — самый
    правый адрес цепочки, который сам не является прокси: левые адреса подставляет сам клиент.
    """
    peer = request.client.host if request.client else None
    if not peer:
        return 'unknown'
    xff = request.headers.get('X-Forwarded-For')
    if not xff or peer not in env.trusted_proxies:
        return peer
    chain = [ip.strip() for ip in xff.split(',') if ip.strip()]
    for ip in reversed(chain):
        if ip not in env.trusted_proxies:
            return ip
    return chain[0] if chain else peer


_SUB_PATH_RE = re.compile(r'(/sub/)[^/]+')


def sanitize_url_path(path: str) -> str:
    """Маскирует b64_id подписки в URL-пути перед записью в лог."""
    return _SUB_PATH_RE.sub(r'\1<REDACTED>', path)


def log_event(
    event: Any,
    *args,
    request: Request | WebSocket = None,
    level: Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'] = 'INFO',
    **extra,
):
    event = str(event)
    cur_call = inspect.currentframe()
    outer = inspect.getouterframes(cur_call)[1]
    filename = os.path.relpath(outer.filename)
    func = outer.function
    line = outer.lineno

    meth, url, ip = '', '', ''
    if isinstance(request, Request):
        meth, url = request.method, sanitize_url_path(str(request.url.path))
        ip = request.state.client_ip if hasattr(request.state, 'client_ip') else get_client_ip(request)

    message = event % args if args else event

    logger.log(
        lvls[level],
        message,
        extra={'method': meth, 'location': filename, 'func': func, 'line': line, 'url': url, 'ip': ip, **extra},
    )
