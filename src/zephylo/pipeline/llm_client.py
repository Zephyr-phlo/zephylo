"""Multi-provider, vision-capable LLM client with local CLI & SDK bridges.

Supports four execution backends with a single structured JSON contract:
- ``openai``: Standard OpenAI-compatible HTTP API (GPT, Gemini, Claude, DeepSeek, Qwen, Ollama).
- ``codex``: Local ``codex exec`` CLI bridge reusing local ChatGPT sign-in (supports ``-i`` images).
- ``antigravity``: Google Antigravity Python SDK (``google-antigravity``) or ``agy`` CLI bridge.
- ``offline``: Deterministic fallback with zero network or subprocess calls.
"""

from typing import Any, Callable
import asyncio
import base64
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

VALID_PROVIDERS = ("auto", "openai", "codex", "antigravity", "offline")
VALID_RSI_PROVIDERS = ("follow_main", "openai", "codex", "antigravity", "offline")

REVIEW_ROLES = frozenset({
    "narrative_critic", "narrative_judge", "vision_judge", "quiz_judge",
})


def is_review_role(role):
    return role in REVIEW_ROLES or role.startswith("arcbench_")


def review_call_stats(calls, generation_provider, generation_model=None):
    reviews = [row for row in calls if is_review_role(row["role"])]
    online = [row for row in reviews if row["status"] == "online"]
    separate = [row for row in online if row["provider"] != generation_provider
                or (generation_model and row["model"] != generation_model)]
    return {
        "attempted": len(reviews),
        "online": len(online),
        "separate": len(separate),
        "separation_rate": len(separate) / len(reviews) if reviews else None,
        "online_routes": sorted({(row["provider"], row["model"]) for row in online}),
    }


RECOMMENDED_MODELS = (
    {
        "id": "gpt-4o",
        "label": "GPT-4o（推荐主力 · 支持多模态视觉）",
        "base_url": "https://api.openai.com/v1",
        "supports_vision": True,
    },
    {
        "id": "gpt-4.1-mini",
        "label": "GPT-4.1 mini（高性价比 · 快速响应）",
        "base_url": "https://api.openai.com/v1",
        "supports_vision": True,
    },
    {
        "id": "gemini-2.5-pro",
        "label": "Gemini 2.5 Pro（长论文与多模态强项）",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "supports_vision": True,
    },
    {
        "id": "deepseek-chat",
        "label": "DeepSeek Chat（中文叙事与反思高性价比）",
        "base_url": "https://api.deepseek.com/v1",
        "supports_vision": False,
    },
    {
        "id": "qwen-max",
        "label": "Qwen Max（通义千问兼容接口）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "supports_vision": False,
    },
)

FREE_CRITIC_MODELS = (
    {
        "id": "gemini-2.5-flash",
        "label": "Gemini 2.5 Flash（免费层 · 文本+视觉看图双支持）",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "supports_vision": True,
    },
    {
        "id": "Qwen/Qwen2.5-72B-Instruct",
        "label": "硅基流动 Qwen2.5-72B（免费额度 · 文本观察者强）",
        "base_url": "https://api.siliconflow.cn/v1",
        "supports_vision": False,
    },
    {
        "id": "Qwen/Qwen2.5-VL-72B-Instruct",
        "label": "硅基流动 Qwen2.5-VL-72B（视觉审美者看图对比）",
        "base_url": "https://api.siliconflow.cn/v1",
        "supports_vision": True,
    },
    {
        "id": "deepseek-ai/DeepSeek-V3",
        "label": "硅基流动 DeepSeek-V3（逻辑与结构对比强）",
        "base_url": "https://api.siliconflow.cn/v1",
        "supports_vision": False,
    },
    {
        "id": "llama-3.3-70b-versatile",
        "label": "Groq Llama-3.3-70B（免费高速文本观察者）",
        "base_url": "https://api.groq.com/openai/v1",
        "supports_vision": False,
    },
    {
        "id": "google/gemini-2.0-flash-exp:free",
        "label": "OpenRouter Gemini Flash Free（免费多模态看图）",
        "base_url": "https://openrouter.ai/api/v1",
        "supports_vision": True,
    },
)


def _read_dotenv(path: "Path") -> "dict[str, str]":
    """Parse key=value pairs from a local .env file when present."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"'")
    return values


def _settings_path(root: "Path | None" = None) -> "Path":
    """Return the gitignored local brain settings JSON path."""
    base = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    return base / "data/brain_settings.json"


def _read_saved_settings(root: "Path | None" = None) -> "dict[str, Any]":
    """Read local brain settings from disk without failing on missing files."""
    path = _settings_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _mask_secret(secret: "str") -> "str":
    """Mask an API key for safe display in the Studio UI."""
    cleaned = secret.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "*" * len(cleaned)
    return f"{cleaned[:4]}••••{cleaned[-4:]}"


def _has_antigravity_sdk() -> "bool":
    """Check safely whether google-antigravity SDK is importable."""
    try:
        return importlib.util.find_spec("google.antigravity") is not None
    except ModuleNotFoundError:
        return False


def detect_local_bridges() -> "dict[str, bool]":
    """Detect locally installed Codex and Antigravity runtimes."""
    return {
        "codex_cli": bool(shutil.which("codex")),
        "antigravity_sdk": _has_antigravity_sdk(),
        "antigravity_cli": bool(shutil.which("agy")),
    }


def _strip_json_fences(raw: "str") -> "str":
    """Extract raw JSON from plain text or fenced markdown blocks."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.I)
    if fence:
        return fence.group(1).strip()
    start = min(
        (idx for idx in (text.find("{"), text.find("[")) if idx != -1),
        default=-1,
    )
    if start > 0:
        return text[start:].strip()
    return text


def _is_placeholder_key(value: "str") -> "bool":
    """Return True when an API key looks like an unedited template placeholder."""
    lowered = value.strip().lower()
    return not lowered or lowered in {"your-api-key-here", "changeme", "none", "null"}


def load_brain_settings(
    root: "Path | None" = None, env_path: "str | Path | None" = None
) -> "dict[str, Any]":
    """Return public, secret-masked brain settings plus live provider detection."""
    base = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    dotenv = _read_dotenv(Path(env_path) if env_path else base / ".env")
    saved = _read_saved_settings(base)
    bridges = detect_local_bridges()

    def pick(saved_key: "str", env_key: "str", default: "str" = "") -> "str":
        if env_key in os.environ and os.environ[env_key].strip():
            return os.environ[env_key].strip()
        if saved_key in saved and saved[saved_key] is not None:
            return str(saved[saved_key]).strip()
        return dotenv.get(env_key, default).strip()

    provider = pick("provider", "ZEPHYLO_PROVIDER", "auto").lower()
    if provider not in VALID_PROVIDERS:
        provider = "auto"
    rsi_provider = pick("rsi_provider", "ZEPHYLO_RSI_PROVIDER", "follow_main").lower()
    if rsi_provider not in VALID_RSI_PROVIDERS:
        rsi_provider = "follow_main"
    review_provider = pick("review_provider", "ZEPHYLO_REVIEW_PROVIDER", "follow_main").lower()
    if review_provider not in VALID_RSI_PROVIDERS:
        review_provider = "follow_main"
    raw_key = pick("api_key", "OPENAI_API_KEY", "")
    has_key = not _is_placeholder_key(raw_key)
    base_url = pick("base_url", "OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = pick("model", "ZEPHYLO_MODEL", "gpt-4o")
    vision_model = pick("vision_model", "ZEPHYLO_VISION_MODEL", "")
    rsi_model = pick("rsi_model", "ZEPHYLO_RSI_MODEL", "")
    codex_model = pick("codex_model", "ZEPHYLO_CODEX_MODEL", "")
    antigravity_model = pick("antigravity_model", "ZEPHYLO_ANTIGRAVITY_MODEL")
    antigravity_thinking = pick(
        "antigravity_thinking", "ZEPHYLO_ANTIGRAVITY_THINKING", "medium"
    ).lower()

    if provider == "auto":
        if has_key:
            effective = "openai"
        elif bridges["codex_cli"]:
            effective = "codex"
        elif bridges["antigravity_sdk"] or bridges["antigravity_cli"]:
            effective = "antigravity"
        else:
            effective = "offline"
    else:
        effective = provider

    observer_provider = pick("observer_provider", "ZEPHYLO_OBSERVER_PROVIDER", "free_api").lower()
    observer_model = pick("observer_model", "ZEPHYLO_OBSERVER_MODEL", "gemini-2.5-flash")
    observer_base_url = pick(
        "observer_base_url",
        "ZEPHYLO_OBSERVER_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    ).rstrip("/")
    observer_key = pick("observer_api_key", "ZEPHYLO_OBSERVER_API_KEY", "")
    has_observer_key = not _is_placeholder_key(observer_key)

    aesthetic_provider = pick("aesthetic_provider", "ZEPHYLO_AESTHETIC_PROVIDER", "free_api").lower()
    aesthetic_model = pick("aesthetic_model", "ZEPHYLO_AESTHETIC_MODEL", "gemini-2.5-flash")
    aesthetic_base_url = pick(
        "aesthetic_base_url",
        "ZEPHYLO_AESTHETIC_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    ).rstrip("/")
    aesthetic_key = pick("aesthetic_api_key", "ZEPHYLO_AESTHETIC_API_KEY", "")
    has_aesthetic_key = not _is_placeholder_key(aesthetic_key)

    return {
        "provider": provider,
        "effective_provider": effective,
        "effective_review_provider": effective if review_provider == "follow_main" else review_provider,
        "rsi_provider": rsi_provider,
        "review_provider": review_provider,
        "review_model": pick("review_model", "ZEPHYLO_REVIEW_MODEL", ""),
        "effective_rsi_provider": effective if rsi_provider == "follow_main" else rsi_provider,
        "base_url": base_url,
        "has_api_key": has_key,
        "api_key_masked": _mask_secret(raw_key) if has_key else "",
        "model": model,
        "vision_model": vision_model,
        "rsi_model": rsi_model,
        "codex_model": codex_model,
        "antigravity_model": antigravity_model,
        "antigravity_thinking": antigravity_thinking,
        "observer_provider": observer_provider,
        "observer_model": observer_model,
        "observer_base_url": observer_base_url,
        "has_observer_key": has_observer_key,
        "observer_key_masked": _mask_secret(observer_key) if has_observer_key else "",
        "aesthetic_provider": aesthetic_provider,
        "aesthetic_model": aesthetic_model,
        "aesthetic_base_url": aesthetic_base_url,
        "has_aesthetic_key": has_aesthetic_key,
        "aesthetic_key_masked": _mask_secret(aesthetic_key) if has_aesthetic_key else "",
        "detected_bridges": bridges,
        "recommended_models": list(RECOMMENDED_MODELS),
        "free_critic_models": list(FREE_CRITIC_MODELS),
    }


def save_brain_settings(
    updates: "dict[str, Any]", root: "Path | None" = None
) -> "dict[str, Any]":
    """Validate and atomically persist local brain settings to gitignored JSON."""
    if not isinstance(updates, dict):
        raise ValueError("Brain settings payload must be a JSON object")
    base = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    current = _read_saved_settings(base)
    allowed = {
        "provider",
        "rsi_provider",
        "review_provider",
        "review_model",
        "base_url",
        "api_key",
        "clear_api_key",
        "model",
        "vision_model",
        "rsi_model",
        "codex_model",
        "antigravity_model",
        "antigravity_thinking",
        "observer_provider",
        "observer_model",
        "observer_base_url",
        "observer_api_key",
        "aesthetic_provider",
        "aesthetic_model",
        "aesthetic_base_url",
        "aesthetic_api_key",
    }
    unknown = set(updates.keys()) - allowed
    if unknown:
        raise ValueError(f"Unknown brain setting field(s): {', '.join(sorted(unknown))}")

    merged = dict(current)
    if "provider" in updates:
        provider = str(updates["provider"]).strip().lower()
        if provider not in VALID_PROVIDERS:
            raise ValueError(f"Invalid provider: {provider}")
        merged["provider"] = provider
    for field in ("rsi_provider", "review_provider"):
        if field in updates:
            route = str(updates[field]).strip().lower()
            if route not in VALID_RSI_PROVIDERS:
                raise ValueError(f"Invalid {field}: {route}")
            merged[field] = route
    for field in (
        "base_url",
        "model",
        "vision_model",
        "review_model",
        "rsi_model",
        "codex_model",
        "antigravity_model",
        "antigravity_thinking",
        "observer_provider",
        "observer_model",
        "observer_base_url",
        "observer_api_key",
        "aesthetic_provider",
        "aesthetic_model",
        "aesthetic_base_url",
        "aesthetic_api_key",
    ):
        if field in updates:
            value = str(updates[field]).strip()
            if len(value) > 300:
                raise ValueError(f"{field} is too long")
            merged[field] = value
    if updates.get("clear_api_key"):
        merged["api_key"] = ""
    elif "api_key" in updates:
        raw_key = str(updates["api_key"]).strip()
        if raw_key and "••••" not in raw_key:
            merged["api_key"] = raw_key

    target = _settings_path(base)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=target.parent, prefix=".brain-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(merged, stream, indent=2, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return load_brain_settings(base)


class AntigravityUnavailable(RuntimeError):
    """A known local Antigravity configuration or transport capability failure."""


class LLMClient:
    """Request structured JSON completions across OpenAI, Codex, or Antigravity."""

    def __init__(
        self,
        offline: "bool" = False,
        env_path: "str | Path | None" = None,
        root: "Path | None" = None,
        provider: "str | None" = None,
    ) -> "None":
        """Resolve active provider, credentials, and role models with safe fallback."""
        self.root = Path(root) if root is not None else Path(__file__).resolve().parents[3]
        self.env_path = Path(env_path) if env_path else self.root / ".env"
        dotenv = _read_dotenv(self.env_path)
        saved = _read_saved_settings(self.root)
        bridges = detect_local_bridges()

        def pick(saved_key: "str", env_key: "str", default: "str" = "") -> "str":
            if env_key in os.environ and os.environ[env_key].strip():
                return os.environ[env_key].strip()
            if saved_key in saved and saved[saved_key] is not None:
                return str(saved[saved_key]).strip()
            return dotenv.get(env_key, default).strip()

        raw_key = pick("api_key", "OPENAI_API_KEY", "")
        self.gemini_key = pick("gemini_api_key", "GEMINI_API_KEY")
        self.key = "" if _is_placeholder_key(raw_key) else raw_key
        self.base = pick("base_url", "OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        self.model = pick("model", "ZEPHYLO_MODEL", "gpt-4o")
        self.vision_model = pick("vision_model", "ZEPHYLO_VISION_MODEL", "")
        self.rsi_model = pick("rsi_model", "ZEPHYLO_RSI_MODEL", "")
        self.codex_model = pick("codex_model", "ZEPHYLO_CODEX_MODEL", "")
        self.review_model = pick("review_model", "ZEPHYLO_REVIEW_MODEL", "") if provider is None else ""
        self.antigravity_model = pick(
            "antigravity_model", "ZEPHYLO_ANTIGRAVITY_MODEL"
        )
        self.antigravity_thinking = pick(
            "antigravity_thinking", "ZEPHYLO_ANTIGRAVITY_THINKING", "medium"
        ).lower()

        def resolve_provider(name: "str") -> "str":
            if offline or name == "offline":
                return "offline"
            if name == "openai":
                return "openai" if self.key else "offline"
            if name == "codex":
                return "codex" if bridges["codex_cli"] else "offline"
            if name == "antigravity":
                return (
                    "antigravity"
                    if (bridges["antigravity_sdk"] or bridges["antigravity_cli"])
                    else "offline"
                )
            if self.key:
                return "openai"
            if bridges["codex_cli"]:
                return "codex"
            if bridges["antigravity_sdk"] or bridges["antigravity_cli"]:
                return "antigravity"
            return "offline"

        requested = (provider or pick("provider", "ZEPHYLO_PROVIDER", "auto")).lower()
        self.provider = resolve_provider(requested)
        requested_rsi = pick("rsi_provider", "ZEPHYLO_RSI_PROVIDER", "follow_main").lower()
        self.rsi_provider = (
            self.provider
            if (provider is not None or requested_rsi == "follow_main")
            else resolve_provider(requested_rsi)
        )
        requested_review = pick("review_provider", "ZEPHYLO_REVIEW_PROVIDER", "follow_main").lower()
        self.requested_review = requested if provider is not None or requested_review == "follow_main" else requested_review
        self.review_provider = (
            self.provider if provider is not None or requested == "offline" or requested_review == "follow_main"
            else resolve_provider(requested_review) if requested_review in VALID_RSI_PROVIDERS else "offline"
        )
        self.offline = all(route == "offline" for route in (self.provider, self.review_provider, self.rsi_provider))
        self.last_status = "offline" if self.offline else f"configured:{self.provider}"
        self.call_log: list[dict[str, Any]] = []

    def provider_for_role(self, role: "str") -> "str":
        """Return the resolved backend provider for a specific brain role."""
        if is_review_role(role):
            return self.review_provider
        return self.rsi_provider if role == "rsi_evolver" else self.provider

    def model_for_role(self, role: "str") -> "str":
        """Return the configured model name for a specific brain role."""
        active_provider = self.provider_for_role(role)
        if active_provider in {"codex", "openai"} and is_review_role(role) and self.review_model:
            return self.review_model
        if active_provider == "codex":
            return self.codex_model
        if active_provider == "antigravity":
            if not self.gemini_key and shutil.which("agy"):
                return "agy-cli-default"
            return f"{self.antigravity_model} ({self.antigravity_thinking})" if self.antigravity_model else ""
        if role in {"vision_repair", "vision_judge"} and self.vision_model:
            return self.vision_model
        if role == "rsi_evolver" and self.rsi_model:
            return self.rsi_model
        return self.model

    def _complete_openai(
        self,
        prompt: "str",
        *,
        role: "str",
        images: "list[Path]",
        timeout: "int",
    ) -> "Any":
        """Send a JSON completion request to an OpenAI-compatible HTTP endpoint."""
        if images:
            content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
            for image_path in images:
                mime = mimetypes.guess_type(image_path)[0] or "image/png"
                encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{encoded}"},
                    }
                )
            messages = [{"role": "user", "content": content}]
        else:
            messages = [{"role": "user", "content": prompt}]

        payload = {
            "model": self.model_for_role(role),
            "messages": messages,
            "response_format": {"type": "json_object"},
            "temperature": 0,
        }
        request = Request(
            self.base + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self.key,
                "Content-Type": "application/json",
            },
        )
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read(8 * 1024 * 1024))
        text = result["choices"][0]["message"]["content"]
        return self._parse_response(text)

    def _complete_codex(
        self,
        prompt: "str",
        *,
        role: "str",
        images: "list[Path]",
        schema: "dict[str, Any] | None",
        timeout: "int",
    ) -> "Any":
        """Run a read-only ephemeral codex exec call with optional image input."""
        with tempfile.TemporaryDirectory(prefix="zephylo-codex-") as temp_dir:
            temp = Path(temp_dir)
            out_file = temp / "last_message.txt"
            command = [
                "codex",
                "exec",
                "--ignore-user-config",
                "--ephemeral",
                "-s",
                "read-only",
                "--skip-git-repo-check",
                "-c",
                'model_reasoning_effort="low"',
                "-o",
                str(out_file),
            ]
            chosen_model = self.model_for_role(role)
            if chosen_model:
                command.extend(["-m", chosen_model])
            for image_path in images:
                command.extend(["-i", str(image_path)])
            if schema is not None:
                schema_file = temp / "schema.json"
                schema_file.write_text(json.dumps(schema), encoding="utf-8")
                command.extend(["--output-schema", str(schema_file)])
            command.append("-")

            completed = subprocess.run(
                command,
                input=prompt,
                text=True,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            if completed.returncode != 0 or not out_file.is_file():
                raise RuntimeError(completed.stderr.strip() or "codex exec failed")
            return self._parse_response(out_file.read_text(encoding="utf-8"))

    def _complete_antigravity(
        self,
        prompt: "str",
        *,
        timeout: "int",
        images: "list[Path]",
    ) -> "Any":
        """Call Google Antigravity Python SDK when installed, else agy CLI."""
        agy = shutil.which("agy")
        if _has_antigravity_sdk() and self.gemini_key:
            if not self.antigravity_model:
                raise AntigravityUnavailable("Antigravity reviewer model is not configured")
            from google.antigravity import Agent, LocalAgentConfig
            from google.antigravity.types import Image
            from google.antigravity.models import (
                GeminiAPIEndpoint,
                GeminiModelOptions,
                ModelTarget,
                ThinkingLevel,
            )

            thinking_value = (
                self.antigravity_thinking
                if self.antigravity_thinking in {level.value for level in ThinkingLevel}
                else ThinkingLevel.MEDIUM.value
            )

            async def run_sdk() -> "str":
                endpoint = GeminiAPIEndpoint(
                    api_key=self.gemini_key,
                    options=GeminiModelOptions(
                        thinking_level=ThinkingLevel(thinking_value)
                    ),
                )
                target = ModelTarget(
                    name=self.antigravity_model,
                    endpoint=endpoint,
                )
                config = LocalAgentConfig(
                    system_instructions=(
                        "Return strictly valid JSON only with no extra commentary."
                    ),
                    models=[target],
                )
                async with Agent(config) as agent:
                    content = [prompt, *(Image.from_file(path) for path in images)]
                    response = await agent.chat(content)
                    chunks: list[str] = []
                    async for token in response:
                        chunks.append(str(token))
                    return "".join(chunks)

            text = asyncio.run(asyncio.wait_for(run_sdk(), timeout=timeout))
            return self._parse_response(text)

        if agy:
            if images:
                raise AntigravityUnavailable("Vision requires the Antigravity SDK with GEMINI_API_KEY")
            completed = subprocess.run(
                [agy, "-p", prompt],
                text=True,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            if completed.returncode != 0:
                raise RuntimeError(completed.stderr.strip() or "agy CLI failed")
            return self._parse_response(completed.stdout)

        if _has_antigravity_sdk():
            raise AntigravityUnavailable("GEMINI_API_KEY missing for the Antigravity SDK")
        raise AntigravityUnavailable("Neither google-antigravity SDK nor agy CLI is installed")

    def _parse_response(self, text):
        self._response_chars = len(text)
        return json.loads(_strip_json_fences(text))

    def complete_json(
        self,
        prompt: "str",
        fallback: "Callable[[], Any]",
        *,
        role: "str" = "general",
        images: "list[Path] | None" = None,
        schema: "dict[str, Any] | None" = None,
        timeout: "int" = 90,
    ) -> "Any":
        """Return parsed JSON from the configured brain or invoke fallback safely."""
        started_at = time.monotonic()
        provider = self.provider_for_role(role)
        images = [path for path in images or [] if Path(path).is_file()]
        match = re.match(r"(?:You are )?(?:ArcDeck's )?(A[3-8])\b", prompt)
        stage = match[1] if match else {
            "narrative_critic": "A6", "narrative_judge": "A8",
        }.get(role, "A7" if prompt.startswith("Reviser editorial") else role)
        requested_provider = self.requested_review if is_review_role(role) else provider
        model = self.model_for_role(role) or f"{provider}-default"
        generation_model = self.model_for_role("general") or f"{self.provider}-default"
        status, reason, response_chars = "online", None, 0
        self._response_chars = 0
        try:
            try:
                if provider == "offline":
                    status, reason = "fallback", (
                        f"requested {requested_provider} backend unavailable"
                        if requested_provider not in {"auto", "offline"} else "offline provider"
                    )
                elif provider == "openai":
                    answer = self._complete_openai(prompt, role=role, images=images, timeout=timeout)
                elif provider == "codex":
                    answer = self._complete_codex(prompt, role=role, images=images, schema=schema, timeout=timeout)
                elif provider == "antigravity":
                    answer = self._complete_antigravity(prompt, timeout=timeout, images=images)
                else:
                    raise RuntimeError("Unsupported provider")
            except Exception as exc:
                status, reason = "fallback", (
                    str(exc) if isinstance(exc, AntigravityUnavailable) else type(exc).__name__
                )
            if status == "online":
                response_chars = self._response_chars or len(json.dumps(answer, ensure_ascii=False))
                return answer
            return fallback()
        except Exception as exc:
            status, reason = "error", type(exc).__name__
            raise
        finally:
            self.last_status = ("offline_fallback" if provider == "offline" else
                                "transport_or_json_failure_fallback") if status == "fallback" else status
            record = {
                "role": role, "stage": stage, "provider": provider, "requested_provider": requested_provider,
                "model": model,
                "separate_model_review": (
                    is_review_role(role) and status == "online"
                    and (provider, model) != (self.provider, generation_model)
                ),
                "latency_ms": round((time.monotonic() - started_at) * 1000),
                "prompt_chars": len(prompt), "response_chars": response_chars or self._response_chars,
                "status": status, "fallback_reason": reason, "used_vision": bool(images),
            }
            if stage == "A4":
                _, _, payload = prompt.partition("\n")
                try:
                    sections = json.loads(payload)
                except json.JSONDecodeError:
                    sections = []
                if isinstance(sections, list):
                    record["section_ids"] = [item["section_id"] for item in sections
                                             if isinstance(item, dict) and "section_id" in item]
            self.call_log.append(record)
            if sink := getattr(self, "telemetry_sink", None):
                sink(self.call_log)
