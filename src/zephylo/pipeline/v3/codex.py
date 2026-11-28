"""Local `codex exec` JSON client shared by v3 outline + inspect stages (ported from the lab)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

GEN_MODEL = "gpt-6.1-sol"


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
) -> Any:
    """Run non-interactive Codex exec and return parsed JSON (or None on failure)."""
    if not shutil.which("codex"):
        return None
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        status, out = "error", None
        with tempfile.TemporaryDirectory(prefix="zv3-") as tmp:
            out_file = Path(tmp) / "out.txt"
            cmd = ["codex", "exec", "--ignore-user-config", "--ephemeral", "-s", "read-only",
                   "--skip-git-repo-check", "-c", f'model_reasoning_effort="{reasoning}"', "-m", model,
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
            log.append({"stage": stage, "attempt": attempt, "status": status, "model": model,
                        "in_tokens_est": est_tokens(prompt), "latency_s": round(time.perf_counter() - t0, 1),
                        "images": len(images or [])})
        if out is not None:
            return out
    return None
