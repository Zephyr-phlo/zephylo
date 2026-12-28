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

# Per-call output budget. Reasoning models (deepseek-flash via this gateway)
# spend this budget on reasoning_content BEFORE emitting content, so a small
# budget leaves content empty/truncated. 16k comfortably fits reasoning + JSON
# for one planning stage; retries double it via 2**attempt.
DEFAULT_MAX_TOKENS = 16000


def est_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def _parse_json(raw: str) -> Any:
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.I)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Recover the first balanced {...} or [...] (string-aware), tolerating
    # commentary or trailing prose the model added around the JSON.
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        if start == -1:
            continue
        depth = 0
        in_str = esc = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == opener:
                depth += 1
            elif c == closer:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break
    raise json.JSONDecodeError("no balanced JSON object/array found", text, 0)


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


def _call_openai_raw(
    prompt: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    timeout: int,
    max_tokens: int | None = None,
    reinforce: bool = False,
    images: list[Path] | None = None,
) -> dict[str, Any]:
    """Single API round-trip returning ``{raw, reasoning}`` without parsing.

    Parsing happens at the call site so a malformed reply can be retried with a
    larger token budget instead of being lost.
    """
    valid_imgs = [p for p in (images or []) if p and Path(p).is_file()]
    if valid_imgs:
        content: Any = [{"type": "text", "text": prompt}]
        for p in valid_imgs:
            mime = mimetypes.guess_type(str(p))[0] or "image/png"
            b64 = base64.b64encode(Path(p).read_bytes()).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
    else:
        content = prompt
    system = "Return ONLY valid JSON without markdown commentary."
    if reinforce:
        system += " 再次强调：只输出一个合法 JSON 对象，禁止正文、注释或 Markdown 代码块。"
    body: dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ],
    }
    if max_tokens:
        body["max_tokens"] = max_tokens
    req = Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    msg = data["choices"][0]["message"]
    return {"raw": msg.get("content") or "", "reasoning": msg.get("reasoning_content") or ""}


def call_codex_json(
    prompt: str,
    *,
    model: str = GEN_MODEL,
    reasoning: str = "low",
    timeout: int = 240,
    images: list[Path] | None = None,
    log: list[dict[str, Any]] | None = None,
    stage: str = "",
    retries: int = 2,
    force_codex: bool = False,
    max_tokens: int | None = None,
    expect: type | tuple[type, ...] | None = dict,
) -> Any:
    """Route structured JSON generation through the active Main Brain (API or local Codex).

    Robustness (borrowed from Paper2X): each retry doubles ``max_tokens`` and
    reinforces the "JSON only" constraint, and every failure records the raw
    reply preview plus a reasoning preview so a parse failure is debuggable
    instead of silently degrading.

    ``expect`` guards the parsed type (default ``dict``): if the model returns a
    JSON array when an object was required, that counts as a failed attempt and
    is retried rather than leaking a wrong-typed value into downstream ``.get``
    calls. Pass ``expect=None`` to accept any parsed value.
    """
    if max_tokens is None:
        max_tokens = DEFAULT_MAX_TOKENS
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
            status, out, preview = "error", None, ""
            budget = (max_tokens or 0) * (2 ** attempt) if max_tokens else None
            try:
                res = _call_openai_raw(
                    prompt,
                    base_url=cfg["base_url"],
                    api_key=cfg["api_key"],
                    model=cfg["model"],
                    timeout=timeout,
                    max_tokens=budget,
                    reinforce=attempt > 0,
                )
                preview = (res["raw"] or res["reasoning"])[:400]
                parsed = _parse_json(res["raw"])
                if expect is not None and not isinstance(parsed, expect):
                    raise TypeError(f"expected {getattr(expect, '__name__', expect)}, got {type(parsed).__name__}")
                out = parsed
                status = "ok"
            except Exception as exc:  # noqa: BLE001
                status = f"error:{type(exc).__name__}"
            if status != "ok":
                print(
                    f"[llm] stage={stage} attempt={attempt} {status} "
                    f"provider=openai model={cfg['model']} max_tokens={budget} "
                    f"raw_preview={preview[:200]!r}",
                    flush=True,
                )
            elif attempt > 0:
                print(f"[llm] stage={stage} recovered on attempt={attempt} provider=openai", flush=True)
            if log is not None:
                log.append({
                    "stage": stage, "attempt": attempt, "status": status,
                    "provider": "openai", "model": cfg["model"],
                    "in_tokens_est": est_tokens(prompt),
                    "latency_s": round(time.perf_counter() - t0, 1),
                    "images": 0,
                    "max_tokens": budget,
                    **({"raw_preview": preview} if status != "ok" and preview else {}),
                })
            if out is not None:
                return out

    if not shutil.which("codex"):
        return None
    codex_m = cfg["codex_model"] or model
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        status, out, preview = "error", None, ""
        with tempfile.TemporaryDirectory(prefix="zv3-") as tmp:
            out_file = Path(tmp) / "out.txt"
            cmd = ["codex", "exec", "--ignore-user-config", "--ephemeral", "-s", "read-only",
                   "--skip-git-repo-check", "-c", f'model_reasoning_effort="{reasoning}"', "-m", codex_m,
                   "-o", str(out_file)]
            for img in images or []:
                cmd += ["-i", str(img)]
            ask = prompt if attempt == 0 else (
                prompt + "\n\n再次强调：只输出一个合法 JSON 对象，禁止正文、注释或 Markdown 代码块。"
            )
            cmd += ["--", ask]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
                if proc.returncode == 0 and out_file.is_file():
                    raw = out_file.read_text(encoding="utf-8", errors="ignore").strip()
                    preview = raw[:400]
                    parsed = _parse_json(raw)
                    if expect is not None and not isinstance(parsed, expect):
                        raise TypeError(f"expected {getattr(expect, '__name__', expect)}, got {type(parsed).__name__}")
                    out = parsed
                    status = "ok"
            except Exception as exc:  # timeout / bad JSON
                status = f"error:{type(exc).__name__}"
        if status != "ok":
            print(
                f"[llm] stage={stage} attempt={attempt} {status} "
                f"provider=codex model={codex_m} raw_preview={preview[:200]!r}",
                flush=True,
            )
        elif attempt > 0:
            print(f"[llm] stage={stage} recovered on attempt={attempt} provider=codex", flush=True)
        if log is not None:
            log.append({"stage": stage, "attempt": attempt, "status": status, "provider": "codex", "model": codex_m,
                        "in_tokens_est": est_tokens(prompt), "latency_s": round(time.perf_counter() - t0, 1),
                        "images": len(images or []),
                        **({"raw_preview": preview} if status != "ok" and preview else {})})
        if out is not None:
            return out
    return None
