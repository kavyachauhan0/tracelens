"""Small expiring cache of reviewed results, keyed by content and workflow configuration."""
import hashlib
import json
import time
from pathlib import Path


class ResultCache:
    def __init__(self, directory: Path, ttl=86400):
        self.directory, self.ttl = directory, ttl

    @staticmethod
    def key(payload):
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def get(self, key):
        try:
            data = json.loads((self.directory / f"{key}.json").read_text(encoding="utf-8"))
            if time.time() - data["saved_at"] < self.ttl:
                return data["result"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def put(self, key, result):
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{key}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"saved_at": time.time(), "result": result}, allow_nan=False), encoding="utf-8")
        temporary.replace(path)
        for stale in sorted(self.directory.glob("*.json"), key=lambda p:p.stat().st_mtime, reverse=True)[50:]:
            stale.unlink(missing_ok=True)
