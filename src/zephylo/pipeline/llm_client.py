"""Bounded OpenAI-compatible JSON transport with explicit offline fallback."""

from typing import Any, Callable
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen


class LLMClient:
    """Request bounded JSON completions with a deterministic fallback."""

    def __init__(self, offline: "bool" = False, env_path: "str | Path | None" = None) -> "None":
        """Initialize the instance and its local resources."""
        values = {}
        path = Path(env_path or ".env")
        if path.is_file():
            for line in path.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip().strip("\"'")
        self.key = os.environ.get("OPENAI_API_KEY", values.get("OPENAI_API_KEY", ""))
        self.base = os.environ.get(
            "OPENAI_BASE_URL", values.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.model = os.environ.get("ZEPHYLO_MODEL", values.get("ZEPHYLO_MODEL", "gpt-4.1-mini"))
        self.offline = offline or not self.key
        self.last_status = "offline" if self.offline else "configured"

    def complete_json(self, prompt: "str", fallback: "Callable[[], Any]") -> "Any":
        """Return parsed completion JSON or invoke the supplied fallback."""
        if self.offline:
            return fallback()
        payload = dict(
            model=self.model,
            messages=[dict(role="user", content=prompt)],
            response_format={"type": "json_object"},
            temperature=0,
        )
        req = Request(
            self.base + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
        )
        try:
            with urlopen(req, timeout=45) as response:
                result = json.loads(response.read(8 * 1024 * 1024))
            answer = json.loads(result["choices"][0]["message"]["content"])
            self.last_status = "online"
            return answer
        except Exception:
            self.last_status = "transport_or_json_failure_fallback"
            return fallback()
