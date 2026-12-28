"""Zero-dependency HTTP transport with bounded uploads and byte ranges."""

from typing import Any
import json
import mimetypes
import re
import uuid
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from zephylo.contracts.blueprint import ARCDECK_ALIASES, ArcDeckAppearance, normalize_arcdeck_fields
from zephylo.library.arcdeck_themes import ASSETS, CATALOG, GENES, resolve_appearance, validated_genes
from . import registry
from zephylo.pipeline.llm_client import (
    LLMClient,
    load_brain_settings,
    save_brain_settings,
)
from zephylo.narrative.talk_preferences import TALK_DEFAULTS, talk_preferences
from zephylo.spaces import SPACE_CONFIGS, SpaceManager

# === Studio assets ===
STATIC = Path(__file__).parent / "static"


def _arcdeck_options(get):
    """Parse Studio selectors, including requests from earlier clients."""
    values = {}
    for key in (*GENES, *ARCDECK_ALIASES):
        value = get(key)
        if value is None:
            continue
        canonical = ARCDECK_ALIASES.get(key, key)
        if canonical == "arcdeck_pptx_theme" and value in ("0", "1", "2", "3"):
            values[key] = int(value)
        else:
            values[key] = type(GENES[canonical][0])(value)
    normalized = normalize_arcdeck_fields(values)
    if normalized != validated_genes(normalized):
        raise ValueError("Invalid ArcDeck appearance")
    return normalized


# === HTTP routes and byte-range transport ===
class Handler(BaseHTTPRequestHandler):
    """Serve Studio assets, run records, and publishing requests."""

    def log_message(self, *args: "Any") -> "None":
        """Suppress the default HTTP request log."""
        pass

    def json(self, data: "Any", status: "int" = 200) -> "None":
        """Write a JSON response with an explicit status and content length."""
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> "None":
        """Serve GET headers using the existing request handling path."""
        self.do_GET()

    def do_GET(self) -> "None":
        """Serve API records or bounded static file ranges."""
        path = unquote(urlsplit(self.path).path)
        if path == "/api/arcdeck":
            return self.json({**CATALOG, "talk_defaults": TALK_DEFAULTS})
        preview = re.fullmatch(r"/api/runs/([^/]+)/arcdeck-preview", path)
        if preview:
            from zephylo.contracts.blueprint import DeckBlueprint
            from zephylo.renderers.deck_html import render_single_slide

            run = registry.runs().get(preview[1])
            if not run:
                return self.json({"error": "Run not found"}, 404)
            root = run["roots"]["run"]
            blueprint = registry.read(root / "slides/deck_blueprint.json")
            if not blueprint:
                return self.json({"error": "Slide blueprint unavailable"}, 404)
            try:
                query = parse_qs(urlsplit(self.path).query)
                choices = _arcdeck_options(lambda key: query.get(key, [None])[0])
                deck = DeckBlueprint.model_validate(blueprint)
                number = int(query.get("page", ["2" if len(deck.slides) > 1 else "1"])[0])
                if not 1 <= number <= len(deck.slides):
                    raise ValueError("Slide outside deck")
                intent = (deck.intent.appearance or ArcDeckAppearance()).model_dump()
                appearance = ArcDeckAppearance(**(intent | choices))
                html = render_single_slide(
                    deck.slides[number - 1], len(deck.slides), appearance=appearance,
                    asset_prefix=registry.url(run, "run", root / "figures") + "/../",
                )
                colors = resolve_appearance(appearance, number, deck.slides[number - 1].archetype == "title")
                return self.json({"html": html, "appearance": appearance.model_dump(), "colors": colors})
            except (ValueError, TypeError) as exc:
                return self.json({"error": str(exc)}, 400)
        if path == "/api/brain/settings":
            return self.json(load_brain_settings(registry.ROOT))
        if path == "/api/spaces":
            return self.json(SpaceManager().summaries())
        if path == "/api/exemplars/overview":
            from zephylo.exemplars.hub import hub_overview

            return self.json(hub_overview())
        ex_list = re.fullmatch(r"/api/exemplars/(poster|pptx|web|video)", path)
        if ex_list:
            from urllib.parse import parse_qs
            from zephylo.exemplars.hub import list_modality_exemplars

            qs = parse_qs(urlsplit(self.path).query)
            conf = (qs.get("conference") or [None])[0]
            return self.json(list_modality_exemplars(ex_list[1], conference=conf, limit=80))
        ex_media = re.fullmatch(r"/api/exemplars/media/(poster|pptx|web|video)/(.+)", path)
        if ex_media:
            from zephylo.exemplars.hub import resolve_exemplar_media

            media_file = resolve_exemplar_media(ex_media[1], unquote(ex_media[2]))
            if not media_file:
                return self.json({"error": "Exemplar media not found"}, 404)
            raw_bytes = media_file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(media_file)[0] or "image/png")
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(raw_bytes)
            return
        space_match = re.fullmatch(r"/api/spaces/([^/]+)", path)
        if space_match:
            try:
                return self.json(SpaceManager().payload(space_match[1]))
            except KeyError:
                return self.json({"error": "Space not found"}, 404)
        evo_match = re.fullmatch(r"/api/evolution/(slide|poster|web|video)", path)
        if evo_match:
            from zephylo.evolution import get_space_framework

            return self.json(get_space_framework(evo_match[1], root=registry.ROOT).framework_summary())
        if path == "/api/runs":
            runs_sorted = sorted(registry.runs().values(), key=registry.updated_at, reverse=True)
            return self.json([registry.public(run) for run in runs_sorted])
        if path == "/api/rsi":
            return self.json(registry.rsi())
        v3_get = re.fullmatch(r"/api/v3/runs/([^/]+)/outline", path)
        if v3_get:
            run = registry.runs().get(v3_get[1])
            if not run:
                return self.json({"error": "Run not found"}, 404)
            root = run["roots"]["run"]
            return self.json({
                "id": v3_get[1],
                "status": registry.read(root / "status.json"),
                "outline": registry.read(root / "outline.json"),
                "timeline": registry.read(root / "v3_timeline.json") or [],
                "inspect_trace": registry.read(root / "inspect_trace.json"),
            })
        v3_exhibit = re.fullmatch(r"/api/v3/runs/([^/]+)/exhibit/([^/]+)", path)
        if v3_exhibit:
            run = registry.runs().get(v3_exhibit[1])
            if not run:
                return self.json({"error": "Run not found"}, 404)
            root = run["roots"]["run"]
            eid = unquote(v3_exhibit[2])
            # Check copied run/figures/<eid>.png first, then extracted_v3 out_dir
            direct = (root / "figures" / f"{eid}.png").resolve()
            img_target: Path | None = direct if direct.is_file() else None
            if img_target is None:
                ext_data = registry.read(root / "extracted_v3.json") or {}
                cache_root = Path(ext_data.get("out_dir") or "").resolve()
                all_items = (
                    (ext_data.get("figures") or [])
                    + (ext_data.get("tables") or [])
                    + (ext_data.get("appendix_figures") or [])
                    + (ext_data.get("appendix_tables") or [])
                )
                hit = next((x for x in all_items if str(x.get("id")) == eid and x.get("path")), None)
                if hit and cache_root.is_dir():
                    cand = (cache_root / hit["path"]).resolve()
                    if cand.is_relative_to(cache_root) and cand.is_file():
                        img_target = cand
            if not img_target:
                return self.json({"error": "Exhibit image not found"}, 404)
            raw_bytes = img_target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(img_target)[0] or "image/png")
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(raw_bytes)
            return
        match = re.fullmatch(r"/api/runs/([^/]+)/nodes", path)
        if match:
            run = registry.runs().get(match[1])
            return (
                self.json(registry.nodes(run))
                if run
                else self.json({"error": "Run not found"}, 404)
            )
        if path.startswith("/api/"):
            return self.json({"error": "Endpoint not found"}, 404)
        if path.startswith("/files/"):
            parts = path.split("/", 4)
            if len(parts) != 5:
                return self.json({"error": "Invalid file"}, 404)
            run = registry.runs().get(parts[2])
            root = run and run["roots"].get(parts[3])
            if not root:
                return self.json({"error": "Root not found"}, 404)
            target = (root / parts[4]).resolve()
        elif re.fullmatch(r"/arcdeck-assets/template[1-8]\.png", path):
            root = ASSETS
            target = root / Path(path).name
        else:
            root = STATIC
            target = (
                root / ("index.html" if path == "/" else path.lstrip("/"))
            ).resolve()
        if not target.is_relative_to(root.resolve()) or not target.is_file():
            return self.json({"error": "File not found"}, 404)
        size = target.stat().st_size
        start = 0
        end = size - 1
        status = 200
        header = self.headers.get("Range")
        if header:
            range_match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
            if not range_match or not any(range_match.groups()):
                return self.range_error(size)
            left, right = range_match.groups()
            start = int(left) if left else max(0, size - int(right))
            end = min(int(right), size - 1) if left and right else size - 1
            if start >= size or start > end:
                return self.range_error(size)
            status = 206
        self.send_response(status)
        self.send_header(
            "Content-Type",
            mimetypes.guess_type(target)[0] or "application/octet-stream",
        )
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("X-Content-Type-Options", "nosniff")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with target.open("rb") as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = stream.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def range_error(self, size: "int") -> "None":
        """Respond with an unsatisfiable byte-range status."""
        self.send_response(416)
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> "None":
        """Accept brain settings, space actions, evolution requests, or PDF uploads."""
        if urlsplit(self.path).path == "/api/brain/settings":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384:
                    return self.json({"error": "Invalid settings body size"}, 413)
                values = json.loads(self.rfile.read(size))
                return self.json(save_brain_settings(values, registry.ROOT))
            except (ValueError, UnicodeError) as exc:
                return self.json({"error": str(exc)}, 400)
        if urlsplit(self.path).path == "/api/brain/test":
            import time as _t
            from zephylo.evolution.critic import FreeCriticClient

            t0 = _t.time()
            try:
                client = FreeCriticClient("observer", root=registry.ROOT, timeout=30)
                ep = client.endpoint
                res = client.call_json(
                    "Return strict JSON only.",
                    'Reply with {"ok": true}',
                    max_retries=0,
                )
                return self.json({
                    "ok": True,
                    "provider": ep.provider,
                    "model": ep.model,
                    "base_url": ep.base_url,
                    "latency_ms": int((_t.time() - t0) * 1000),
                    "reply": res,
                })
            except Exception as exc:
                return self.json({"ok": False, "error": str(exc)}, 400)
        space_match = re.fullmatch(
            r"/api/spaces/([^/]+)/(preferences|feedback|rsi/evolve)",
            urlsplit(self.path).path,
        )
        if space_match:
            try:
                manager = SpaceManager()
                manager.config(space_match[1])
                if space_match[2] == "rsi/evolve":
                    offline = self.headers.get("X-Brain-Mode", "").lower() == "offline"
                    client = LLMClient(offline=offline, root=registry.ROOT)
                    return self.json(
                        manager.evolve_space(space_match[1], client=client)
                    )
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384:
                    return self.json({"error": "Invalid request body size"}, 413)
                values = json.loads(self.rfile.read(size))
                if space_match[2] == "feedback":
                    if not isinstance(values, dict):
                        return self.json({"error": "Feedback must be a JSON object"}, 400)
                    return self.json(
                        manager.save_feedback(
                            space_match[1],
                            values.get("note", ""),
                            values.get("rating", "neutral"),
                        )
                    )
                return self.json(manager.save_preferences(space_match[1], values))
            except KeyError:
                return self.json({"error": "Space not found"}, 404)
            except (ValueError, UnicodeError) as exc:
                return self.json({"error": str(exc)}, 400)
        evo_post = re.fullmatch(r"/api/evolution/(slide|poster|web|video)/diagnose", urlsplit(self.path).path)
        if evo_post:
            from zephylo.evolution import get_space_framework

            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size)) if 0 < size <= 16384 else {}
                fw = get_space_framework(evo_post[1], root=registry.ROOT)
                run_id = str(body.get("run_id") or "").strip()
                runs_ready = fw.corpus.list_local_runs()
                target_run = (
                    registry.ROOT / "runs" / run_id
                    if run_id
                    else (Path(runs_ready[0]["path"]) if runs_ready else registry.ROOT / "runs" / "missing")
                )
                result = fw.run_diagnostic_round(
                    target_run,
                    exemplar_id=body.get("exemplar_id"),
                    dry_run=bool(body.get("dry_run", True)),
                )
                return self.json(result)
            except (ValueError, RuntimeError, OSError) as exc:
                return self.json({"error": str(exc)}, 400)
        if urlsplit(self.path).path == "/api/rsi/evolve":
            from zephylo.rsi.gepa_evolver import ZephyloRSI

            try:
                return self.json(
                    ZephyloRSI(registry.ROOT / "data/rsi")
                    .evolve_once()
                    .model_dump(mode="json")
                )
            except (ValueError, OSError) as exc:
                return self.json({"error": str(exc)}, 500)
        v3_edit = re.fullmatch(r"/api/v3/runs/([^/]+)/outline/edit", urlsplit(self.path).path)
        if v3_edit:
            run = registry.runs().get(v3_edit[1])
            if not run:
                return self.json({"error": "Run not found"}, 404)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size)) if size > 0 else {}
                instruction = str(body.get("instruction", "")).strip()
                medium = str(body.get("medium", "all")).strip().lower()
                if medium not in ("all", "slide", "poster", "web"):
                    medium = "all"
                if not instruction:
                    return self.json({"error": "Missing instruction"}, 400)
                from zephylo.pipeline.v3.runner import V3Run

                result = V3Run(run["roots"]["run"]).global_edit(instruction, medium=medium)
                return self.json({
                    "ok": True,
                    "edit": result,
                    "outline": registry.read(run["roots"]["run"] / "outline.json"),
                    "content_plan": registry.read(run["roots"]["run"] / "content_plan.json"),
                })
            except Exception as exc:
                return self.json({"error": str(exc)}, 400)

        v3_render = re.fullmatch(r"/api/v3/runs/([^/]+)/render", urlsplit(self.path).path)
        if v3_render:
            run = registry.runs().get(v3_render[1])
            if not run:
                return self.json({"error": "Run not found"}, 404)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size)) if size > 0 else {}
                mods = tuple(body.get("modalities") or ("slide", "poster", "web", "video"))
                root = run["roots"]["run"]
                from zephylo.pipeline.v3.runner import PIPELINE_TIMEOUT_S, PipelineTimeoutError, V3Run

                def _bg_render() -> None:
                    run_obj = V3Run(root)
                    box: dict = {}

                    def _render() -> None:
                        try:
                            run_obj.render(mods, inspect=bool(body.get("inspect", True)))
                        except BaseException as exc:  # noqa: BLE001
                            box["error"] = exc

                    worker = threading.Thread(target=_render, daemon=True)
                    worker.start()
                    worker.join(PIPELINE_TIMEOUT_S)
                    if worker.is_alive():
                        run_obj.aborted = True
                        run_obj.flush_log()
                        run_obj.progress("failed", "failed",
                                         error=f"timeout: render exceeded {int(PIPELINE_TIMEOUT_S)}s budget")
                    elif "error" in box:
                        # Never swallow silently: persist a failed status so the UI
                        # leaves the perpetual "running" state.
                        exc = box["error"]
                        run_obj.flush_log()
                        run_obj.progress("failed", "failed", error=f"{type(exc).__name__}: {exc}")

                V3Run(root).progress("render", "running", modality="slide")
                t = threading.Thread(target=_bg_render, daemon=True)
                t.start()
                return self.json({"ok": True, "status": "running", "modalities": list(mods)}, 202)
            except Exception as exc:
                return self.json({"error": str(exc)}, 400)

        v3_slide_edit = re.fullmatch(r"/api/v3/runs/([^/]+)/slides/(\d+)/edit", urlsplit(self.path).path)
        if v3_slide_edit:
            run = registry.runs().get(v3_slide_edit[1])
            if not run:
                return self.json({"error": "Run not found"}, 404)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size)) if size > 0 else {}
                instruction = str(body.get("instruction", "")).strip()
                if not instruction:
                    return self.json({"error": "Missing instruction"}, 400)
                from zephylo.pipeline.v3.runner import V3Run

                res = V3Run(run["roots"]["run"]).edit_slide(int(v3_slide_edit[2]), instruction)
                return self.json({"ok": True, "edit": res})
            except Exception as exc:
                return self.json({"error": str(exc)}, 400)

        v3_poster_rerender = re.fullmatch(r"/api/v3/runs/([^/]+)/poster/rerender", urlsplit(self.path).path)
        if v3_poster_rerender:
            run = registry.runs().get(v3_poster_rerender[1])
            if not run:
                return self.json({"error": "Run not found"}, 404)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size)) if size > 0 else {}
                exemplar_id = str(body.get("exemplar_id", "")).strip() or None
                root = run["roots"]["run"]
                from zephylo.contracts.outline_v3 import OutlineV3
                from zephylo.pipeline.v3.render import render_poster

                outline_raw = registry.read(root / "outline.json")
                paper_raw = registry.read(root / "extracted_v3.json")
                if not outline_raw or not paper_raw:
                    return self.json({"error": "Run requires v3 outline.json and extracted_v3.json"}, 400)
                outline_obj = OutlineV3.model_validate(outline_raw)
                res = render_poster(outline_obj, paper_raw, root, exemplar_id=exemplar_id)
                return self.json({"ok": True, "poster": res})
            except Exception as exc:
                return self.json({"error": str(exc)}, 400)

        if urlsplit(self.path).path != "/api/runs/create":
            return self.json({"error": "Endpoint not found"}, 404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 40 * 1024 * 1024:
                return self.json({"error": "PDF must be between 1 byte and 40 MB"}, 413)
            data = self.rfile.read(size)
            if not data.startswith(b"%PDF-"):
                return self.json({"error": "Expected raw PDF body"}, 400)
            try:
                import fitz
            except ImportError:
                return self.json(
                    {
                        "error": "PDF extraction requires optional PyMuPDF (pip install pymupdf)"
                    },
                    503,
                )
            with fitz.open(stream=data, filetype="pdf") as doc:
                text = "\n\n".join(page.get_text() for page in doc)
                pages = len(doc)
                title = (doc.metadata or {}).get("title") or "Uploaded paper"
            if not text.strip():
                return self.json(
                    {"error": "PDF contains no extractable text; OCR is required"}, 422
                )
            rid = "upload_" + uuid.uuid4().hex[:12]
            root = registry.ROOT / "runs" / rid
            (root / "narrative").mkdir(parents=True)
            (root / "source.pdf").write_bytes(data)
            (root / "narrative/paper_full.md").write_text(text)
            (root / "starter.json").write_text(
                json.dumps(
                    {
                        "status": "source_extracted",
                        "pages": pages,
                        "title": title,
                        "palette": self.headers.get("X-Palette", "auto"),
                        "mode": self.headers.get("X-Modality", "all"),
                        "next": (
                            "Author source-grounded UnifiedNarrativeIR JSON, then zephylo build. "
                            "No inferred claims or completed deliverables."
                        ),
                    }
                )
            )
            # A verbatim starter goes through the existing strict parser and planner.
            # It is an extraction preview, not an inferred scientific narrative.
            from zephylo.narrative.parser import parse_json
            from zephylo.narrative.rst_pruner import prune
            from zephylo.contracts.narrative import Mode
            from zephylo.design.program_planner import plan_design
            from zephylo.renderers.web_html import render

            excerpt = " ".join(text.split()[:350])
            ir = {
                "source_pack": {
                    "title": title,
                    "sources": [
                        {
                            "id": "pdf",
                            "title": title,
                            "locator": "Uploaded PDF, opening extracted text",
                            "excerpt": excerpt,
                        }
                    ],
                },
                "commitments": {"must_include": ["source-preview"], "must_avoid": []},
                "root": {
                    "id": "source-preview",
                    "role": "nucleus",
                    "relation": "root",
                    "title": "Source preview — pending scientific review",
                    "text": excerpt,
                    "source_ids": ["pdf"],
                    "priority": 100,
                    "children": [],
                },
            }
            narrative = parse_json(json.dumps(ir))
            (root / "narrative/rst_tree.json").write_text(
                narrative.model_dump_json(indent=2)
            )
            plan = prune(narrative, Mode.WEB, 2400)
            program = plan_design(plan)
            (root / "narrative/web_plan.json").write_text(
                plan.model_dump_json(indent=2)
            )
            (root / "design_program.json").write_text(program.model_dump_json(indent=2))
            (root / "web").mkdir()
            (root / "web/index.html").write_text(render(plan, program))
            from zephylo.pipeline.runner import run_paper_pipeline
            from zephylo.rsi.gepa_evolver import save

            mode = unquote(self.headers.get("X-Modality", "all"))
            mode = {
                "四形态全套": "all",
                "汇报 Slide": "slide",
                "学术海报": "poster",
                "论文主页": "web",
                "解说短片": "video",
            }.get(mode, mode)
            palette = unquote(self.headers.get("X-Palette", "auto"))
            palette = {
                "自动学科色板": "auto",
                "Bio-Teal": "bio-teal",
                "Swiss Crimson": "crimson",
                "Indigo": "indigo",
            }.get(palette, palette)
            if mode not in (
                "all",
                "slide",
                "poster",
                "web",
                "video",
            ) or palette not in (
                "auto",
                "bio-teal",
                "crimson",
                "indigo",
                "slate",
            ):
                return self.json({"error": "Invalid modality or palette"}, 400)
            try:
                appearance = _arcdeck_options(lambda key: self.headers.get(key.replace("_", "-")))
            except (TypeError, ValueError) as exc:
                return self.json({"error": str(exc)}, 400)
            manager = SpaceManager()
            scoped_modes = tuple(SPACE_CONFIGS) if mode == "all" else (mode,)
            space_context = {key: manager.runtime_policy(key) for key in scoped_modes}
            if "slide" in space_context:
                preferences = space_context["slide"]["preferences"]
                try:
                    overrides = {}
                    for key, header in (("target_audience", "X-Talk-Audience"),
                                        ("duration_minutes", "X-Talk-Minutes"),
                                        ("slide_target_count", "X-Talk-Slides")):
                        value = self.headers.get(header)
                        if value is not None:
                            overrides[key] = unquote(value) if key == "target_audience" else int(value)
                    preferences.update(talk_preferences(preferences | overrides))
                except ValueError as exc:
                    return self.json({"error": str(exc)}, 400)
            template = unquote(self.headers.get("X-Template", ""))
            if template and mode != "all":
                if template not in {
                    item["id"] for item in manager.read(mode, "templates")
                }:
                    return self.json({"error": "Invalid template"}, 400)
                space_context[mode]["preferences"]["active_template"] = template
                space_context[mode]["layer2_design_priors"]["template_id"] = template
            save(root / "space_context.json", space_context)
            save(root / "status.json", {"status": "queued", "stage": "extract"})

            offline = self.headers.get("X-Brain-Mode", "").lower() == "offline"
            pipeline_ver = unquote(self.headers.get("X-Pipeline", "v3")).lower()
            confirm_outline = self.headers.get("X-Confirm-Outline", "true").lower() != "false"
            talk_prefs = space_context.get("slide", {}).get("preferences", {})

            def execute() -> "None":
                """Run the queued pipeline (v3 default, legacy optional) and retain status."""
                try:
                    if not (root / "source.pdf").is_file():
                        return
                    mods = ("slide", "poster", "web", "video") if mode == "all" else (mode,)
                    if pipeline_ver == "v3" and not offline:
                        from zephylo.pipeline.v3.runner import run_v3_pipeline

                        run_v3_pipeline(
                            root / "source.pdf",
                            root,
                            modalities=mods,
                            target_slides=int(talk_prefs.get("slide_target_count", 11)),
                            audience=str(talk_prefs.get("target_audience", "expert conference audience")),
                            minutes=int(talk_prefs.get("duration_minutes", 15)),
                            confirm_outline=confirm_outline,
                            inspect=True,
                        )
                        return
                    run_paper_pipeline(
                        root / "source.pdf",
                        root,
                        modalities=mods,
                        palette=palette,
                        offline=offline,
                        rsi_store_dir=registry.ROOT / "data/rsi",
                        space_context=space_context,
                        arcdeck_choices=appearance,
                    )
                except Exception as exc:
                    # v3's run_v3_pipeline already persists its own failure status;
                    # this guards the legacy branch and any pre-flight surprise so
                    # the run never sticks at "queued" forever.
                    if not (pipeline_ver == "v3" and not offline):
                        save(root / "status.json", {
                            "pipeline": "legacy",
                            "stage": "failed",
                            "status": "failed",
                            "error": f"{type(exc).__name__}: {exc}",
                        })

            # Allow response and legacy source-preview consumers to finish first.
            worker = threading.Timer(0.5, execute)
            worker.daemon = True
            worker.start()
            return self.json(
                {
                    "id": rid,
                    "status": "queued",
                    "message": "PDF accepted; generating requested modalities.",
                },
                201,
            )
        except (ValueError, RuntimeError, OSError) as error:
            return self.json({"error": str(error)}, 400)


# === Server lifecycle ===
def make_server(host: "str" = "127.0.0.1", port: "int" = 8792) -> "ThreadingHTTPServer":
    """Create the threaded Studio HTTP server."""
    return ThreadingHTTPServer((host, port), Handler)


def serve(host: "str" = "127.0.0.1", port: "int" = 8792) -> "None":
    """Run Studio until interrupted."""
    recovered = registry.recover_orphaned()
    if recovered:
        print(f"[studio] marked interrupted runs as failed: {', '.join(recovered)}", flush=True)
    with make_server(host, port) as server:
        print(f"Zephylo Studio → http://{host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
