"""A process-local cooldown avoids repeatedly hitting a provider already out of quota."""
import hashlib
import time

_cooldowns = {}


def identity(settings):
    provider = settings.llm_provider
    key = getattr(settings, f"{provider}_api_key", None) or ""
    return (provider, getattr(settings, f"{provider}_model", ""), hashlib.sha256(key.encode()).hexdigest())


def unavailable(settings):
    return _cooldowns.get(identity(settings), 0) > time.monotonic()


def record_failure(settings, error):
    category = getattr(error, "category", "")
    seconds = 3600 if category == "daily_quota_exhausted" else max(30, min(120, getattr(error, "retry_after_seconds", None) or 60))
    _cooldowns[identity(settings)] = time.monotonic() + seconds
