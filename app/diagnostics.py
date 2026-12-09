"""将运行事件写入本地按小时划分的日志。"""

import json
import logging
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path


_logger = logging.getLogger("app.diagnostics")
_logger.propagate = False
_logger.addHandler(logging.NullHandler())
_context = ContextVar("log_context", default={})
_secret = ContextVar("log_secret", default="")


def _clean(value, secret):
    if isinstance(value, Path):
        value = str(value)
    if isinstance(value, str):
        if secret:
            value = value.replace(secret, "[已脱敏]")
        return value if len(value) <= 600 else value[:600] + "…"
    if isinstance(value, dict):
        return {key: _clean(item, secret) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item, secret) for item in value]
    return value


class HourlyLogHandler(logging.Handler):
    def __init__(self, directory: Path):
        super().__init__()
        self.directory = directory

    def emit(self, record):
        timestamp = datetime.fromtimestamp(record.created).astimezone()
        folder = self.directory / timestamp.strftime("%Y-%m-%d")
        fields = {"time": timestamp.isoformat(timespec="milliseconds"), "level": record.levelname,
                  "event": record.getMessage()} | record.fields
        if record.exc_info:
            fields["stack"] = traceback.format_tb(record.exc_info[2])[-6:]
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / timestamp.strftime("%H.log")).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(_clean(fields, record.secret), ensure_ascii=False, default=str) + "\n")
        except OSError:
            # 日志目录不可写时，已运行的测试仍可保存结果。
            pass


def configure_logs(directory: Path):
    for handler in tuple(_logger.handlers):
        if isinstance(handler, HourlyLogHandler):
            _logger.removeHandler(handler)
            handler.close()
    _logger.setLevel(logging.INFO)
    _logger.addHandler(HourlyLogHandler(directory))


@contextmanager
def log_context(*, secret=None, **fields):
    context_token = _context.set(_context.get() | fields)
    secret_token = _secret.set(secret) if secret is not None else None
    try:
        yield
    finally:
        if secret_token is not None:
            _secret.reset(secret_token)
        _context.reset(context_token)


def event(name, /, *, level=logging.INFO, exc_info=False, **fields):
    _logger.log(level, name, extra={"fields": _context.get() | fields, "secret": _secret.get()},
                exc_info=exc_info)
