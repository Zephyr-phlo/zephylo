"""Unified JSON LLM client for v3/v4 pipeline stages (logic graph, planner, inspect).

Reads ``data/brain_settings.json`` so switching the Main Engine in Studio's
「模型大脑与免费 API」 page (Standard OpenAI-compatible API vs local Codex CLI)
actually takes effect across working pipeline calls.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from zephylo.pipeline.llm_client import _read_dotenv, _read_saved_settings

GEN_MODEL = "gpt-6.1-sol"
REPO_ROOT = Path(__file__).resolve().parents[4]


def est_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def _parse_json(raw: str) -> Any:
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw, re.I)
    if fence:
        raw = fence.group(1).strip()
    start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0], default=-1)
    if start > 0:
        raw = raw[start:]
    return json.loads(raw)


def _resolve_main_brain() -> dict[str, str]:
    saved = _read_saved_settings(REPO_ROOT)
    dotenv = _read_dotenv(REPO_ROOT / ".env")
    provider = str(saved.get("provider") or dotenv.get("ZEPHYLO_PROVIDER") or "codex").strip().lower()
    api_key = str(saved.get("api_key") or dotenv.get("OPENAI_API_KEY") or "").strip()
    base_url = str(saved.get("base_url") or dotenv.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")
    model = str(saved.get("model") or dotenv.get("ZEPHYLO_MODEL") or "gpt-4o").strip()
    codex_model = str(saved.get("codex_model") or dotenv.get("ZEPHYLO_CODEX_MODEL") or "").strip()
    return {
        "provider": provider,
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "codex_model": codex_model,
    }


def _call_openai_json(
    prompt: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    timeout: int,
    images: list[Path] | None = None,
) -> Any:
    valid_imgs = [p for p in (images or []) if p and Path(p).is_file()]
    if valid_imgs:
        content: Any = [{"type": "text", "text": prompt}]
        for p in valid_imgs:
            mime = mimetypes.guess_type(str(p))[0] or "image/png"
            b64 = base64.b64encode(Path(p).read_bytes()).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
    else:
        content = prompt
    body = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": "Return ONLY valid JSON without markdown commentary."},
            {"role": "user", "content": content},
        ],
    }
    req = Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    raw = data["choices"][0]["message"]["content"]
    return _parse_json(raw)


def call_codex_json(
    prompt: str,
    *,
    model: str = GEN_MODEL,
    reasoning: str = "low",
    timeout: int = 240,
    images: list[Path] | None = None,
    log: list[dict[str, Any]] | None = None,
    stage: str = "",
    retries: int = 1,
    force_codex: bool = False,
) -> Any:
    """Route structured JSON generation through the active Main Brain (API or local Codex)."""
    cfg = _resolve_main_brain()
    use_api = (
        not force_codex
        and cfg["provider"] == "openai"
        and bool(cfg["api_key"])
        and not images  # keep vision inspect on Codex unless explicitly vision-configured
    )
    if use_api:
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            status, out = "error", None
            try:
                out = _call_openai_json(
                    prompt,
                    base_url=cfg["base_url"],
                    api_key=cfg["api_key"],
                    model=cfg["model"],
                    timeout=timeout,
                )
                status = "ok"
            except Exception as exc:
                status = f"error:{type(exc).__name__}"
            if log is not None:
                log.append({
                    "stage": stage, "attempt": attempt, "status": status,
                    "provider": "openai", "model": cfg["model"],
                    "in_tokens_est": est_tokens(prompt),
                    "latency_s": round(time.perf_counter() - t0, 1),
                    "images": 0,
                })
            if out is not None:
                return out

    if not shutil.which("codex"):
        return None
    codex_m = cfg["codex_model"] or model
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        status, out = "error", None
        with tempfile.TemporaryDirectory(prefix="zv3-") as tmp:
            out_file = Path(tmp) / "out.txt"
            cmd = ["codex", "exec", "--ignore-user-config", "--ephemeral", "-s", "read-only",
                   "--skip-git-repo-check", "-c", f'model_reasoning_effort="{reasoning}"', "-m", codex_m,
                   "-o", str(out_file)]
            for img in images or []:
                cmd += ["-i", str(img)]
            cmd += ["--", prompt]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
                if proc.returncode == 0 and out_file.is_file():
                    raw = out_file.read_text(encoding="utf-8", errors="ignore").strip()
                    out = _parse_json(raw)
                    status = "ok"
            except Exception as exc:  # timeout / bad JSON
                status = f"error:{type(exc).__name__}"
        if log is not None:
            log.append({"stage": stage, "attempt": attempt, "status": status, "provider": "codex", "model": codex_m,
                        "in_tokens_est": est_tokens(prompt), "latency_s": round(time.perf_counter() - t0, 1),
                        "images": len(images or [])})
        if out is not None:
            return out
    return None
