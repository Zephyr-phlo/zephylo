"""Free-API Observer & Aesthetic Critic client for top-venue benchmark evolution.

Decouples evolution critique from the main generation brain so structural
observation (L1/L2) and visual aesthetic scoring (L3) can run on free-tier
OpenAI-compatible APIs (Gemini 2.5 Flash Free, SiliconFlow Qwen/DeepSeek,
Groq, OpenRouter Free Vision) or local zero-fee Codex CLI.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from zephylo.pipeline.llm_client import _read_dotenv, _read_saved_settings


@dataclass(frozen=True)
class CriticEndpoint:
    role: str  # "observer" or "aesthetic"
    provider: str  # "free_api", "codex", "follow_main", "offline"
    model: str
    base_url: str
    api_key: str


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.I)
    if m:
        return m.group(1).strip()
    idx = min((i for i in (text.find("{"), text.find("[")) if i != -1), default=-1)
    return text[idx:].strip() if idx > 0 else text


def _image_to_data_url(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "image/png"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def resolve_critic_endpoint(role: str, root: Path | None = None) -> CriticEndpoint:
    """Resolve the active endpoint for 'observer' (text) or 'aesthetic' (vision)."""
    if role not in ("observer", "aesthetic"):
        raise ValueError(f"Unknown critic role: {role}")
    base = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    saved = _read_saved_settings(base)
    dotenv = _read_dotenv(base / ".env")

    def pick(key: str, env_key: str, default: str = "") -> str:
        if env_key in os.environ and os.environ[env_key].strip():
            return os.environ[env_key].strip()
        if key in saved and saved[key] is not None and str(saved[key]).strip():
            return str(saved[key]).strip()
        return dotenv.get(env_key, default).strip()

    prefix = "observer" if role == "observer" else "aesthetic"
    env_p = prefix.upper()
    provider = pick(f"{prefix}_provider", f"ZEPHYLO_{env_p}_PROVIDER", "free_api").lower()
    model = pick(f"{prefix}_model", f"ZEPHYLO_{env_p}_MODEL", "gemini-2.5-flash")
    base_url = pick(
        f"{prefix}_base_url",
        f"ZEPHYLO_{env_p}_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    ).rstrip("/")
    api_key = pick(f"{prefix}_api_key", f"ZEPHYLO_{env_p}_API_KEY", "")

    if provider == "follow_main":
        main_p = pick("provider", "ZEPHYLO_PROVIDER", "codex").lower()
        provider = "codex" if main_p == "codex" else "free_api"
        if provider == "free_api":
            model = pick("model", "ZEPHYLO_MODEL", model)
            base_url = pick("base_url", "OPENAI_BASE_URL", base_url).rstrip("/")
            api_key = api_key or pick("api_key", "OPENAI_API_KEY", "")

    if provider == "free_api" and not api_key:
        # Fallback to shared Gemini/OpenAI key if present, else codex/offline
        api_key = pick("api_key", "GEMINI_API_KEY", "") or pick("api_key", "OPENAI_API_KEY", "")
        if not api_key:
            provider = "codex" if shutil.which("codex") else "offline"

    return CriticEndpoint(
        role=role,
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=api_key,
    )


class FreeCriticClient:
    """Zero-cost / free-tier API client for Observer & Aesthetic Critic loops."""

    def __init__(self, role: str, root: Path | None = None, timeout: int = 90) -> None:
        self.endpoint = resolve_critic_endpoint(role, root=root)
        self.timeout = timeout

    def call_json(
        self,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        """Call configured free API / Codex CLI and parse a structured JSON verdict."""
        ep = self.endpoint
        if ep.provider == "offline":
            return {
                "mode": "offline_dry_run",
                "provider": "offline",
                "model": "deterministic",
                "scores": {},
                "gaps": [],
                "candidate_rules": [],
                "note": "未配置免费 API Key 且未检测到 Codex CLI，已返回结构化骨架结果。",
            }
        if ep.provider == "codex":
            return self._call_codex(system_prompt, user_prompt, images=images)
        return self._call_openai_compat(system_prompt, user_prompt, images=images, max_retries=max_retries)

    def _call_openai_compat(
        self,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        ep = self.endpoint
        content: Any
        valid_imgs = [p for p in (images or []) if p and Path(p).is_file()]
        if valid_imgs:
            parts: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
            for p in valid_imgs:
                parts.append({"type": "image_url", "image_url": {"url": _image_to_data_url(Path(p))}})
            content = parts
        else:
            content = user_prompt

        body = {
            "model": ep.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content},
            ],
        }
        url = f"{ep.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {ep.api_key}",
        }
        last_err: Exception | None = None
        for attempt in range(max_retries + 1):
            req = Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
            try:
                with urlopen(req, timeout=self.timeout) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                msg = raw["choices"][0]["message"]["content"]
                parsed = json.loads(_strip_json_fences(msg))
                if isinstance(parsed, dict):
                    parsed.setdefault("_meta", {"provider": ep.provider, "model": ep.model})
                    return parsed
                return {"result": parsed, "_meta": {"provider": ep.provider, "model": ep.model}}
            except (HTTPError, URLError, ValueError, KeyError, TimeoutError) as exc:
                last_err = exc
                if attempt < max_retries:
                    time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"FreeCriticClient({ep.role}/{ep.model}) failed: {last_err}")

    def _call_codex(
        self,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
    ) -> dict[str, Any]:
        from zephylo.pipeline.v3.codex import GEN_MODEL, call_codex_json

        valid_imgs = [Path(p) for p in (images or []) if p and Path(p).is_file()]
        prompt = f"{system_prompt}\n\nReturn ONLY valid JSON.\n\n{user_prompt}"
        parsed = call_codex_json(
            prompt,
            model=GEN_MODEL,
            reasoning="low",
            timeout=max(self.timeout, 150),
            images=valid_imgs,
            stage=f"evolution_{self.endpoint.role}",
            retries=1,
            force_codex=True,
        )
        if parsed is None:
            raise RuntimeError(f"codex exec failed or returned invalid JSON for {self.endpoint.role}")
        if isinstance(parsed, dict):
            parsed.setdefault("_meta", {"provider": "codex", "model": GEN_MODEL})
            return parsed
        return {"result": parsed, "_meta": {"provider": "codex", "model": GEN_MODEL}}
