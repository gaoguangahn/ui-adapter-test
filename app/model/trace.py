from contextlib import contextmanager
from logging import WARNING
from time import monotonic

from ..diagnostics import event, log_context


def token_usage(body):
    usage = body.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    return {
        name: value for name, value in {
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "cached_tokens": details.get("cached_tokens", usage.get("cached_tokens")),
            "cache_write_tokens": details.get("cache_creation_input_tokens"),
        }.items() if type(value) is int
    }


@contextmanager
def model_call(config):
    with log_context(model=config.model, model_profile=config.profile_id, secret=config.key):
        started = monotonic()
        details = {}
        event("模型请求")
        try:
            yield details
        except Exception as error:
            event("模型调用失败", level=WARNING, elapsed_ms=round((monotonic() - started) * 1000),
                  error_type=type(error).__name__, **details)
            raise
        else:
            event("模型返回", elapsed_ms=round((monotonic() - started) * 1000), **details)
