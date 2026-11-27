"""Modality isolation, HTTP preference memory, and live responsive acceptance."""

import io
import json
import tempfile
import threading
import tokenize
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from zephylo.contracts.narrative import Mode
from zephylo.contracts.telemetry import EpisodeTrace
from zephylo.spaces import SPACE_CONFIGS, SpaceManager
from zephylo.web import registry
from zephylo.web.server import make_server


class ModalitySpaceTests(unittest.TestCase):
    """Exercise real persistence and transport without editing user preferences."""

    def test_registry_isolation_and_preferences(self) -> None:
        """Evolving poster reads no slide traces and changes no slide records."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = SpaceManager(root)
            for modality in SPACE_CONFIGS:
                manager.directory(modality)
                self.assertGreater(len(manager.read(modality, "templates")), 0)
            traces = root / "data/rsi/traces"
            traces.mkdir(parents=True)
            for modality in ("poster", "slide"):
                trace = EpisodeTrace(
                    episode_id=modality,
                    paper_id="test",
                    mode=Mode(modality),
                    spatial_blockers=0,
                    quiz_score=0.8,
                    fidelity=0.9,
                    cost=1,
                )
                (traces / f"{modality}.json").write_text(trace.model_dump_json())
            slide = manager.directory("slide")
            before = {p.name: p.read_bytes() for p in slide.iterdir()}
            manager.save_preferences(
                "poster", {"custom_note": "保留局限", "density_style": "compact"}
            )
            result = manager.evolve_space("poster")
            self.assertEqual(result["round"]["episode_ids"], ["poster"])
            self.assertEqual(result["round"]["preferences"]["custom_note"], "保留局限")
            self.assertLessEqual(
                result["policies"][0]["layer1_pruning_rules"]["word_cap"], 480
            )
            self.assertEqual(before, {p.name: p.read_bytes() for p in slide.iterdir()})
            self.assertEqual(
                SpaceManager(root).read("poster", "preferences")["custom_note"],
                "保留局限",
            )
            self.assertEqual(result["pareto"], [])

    def test_http_preferences_round_trip(self) -> None:
        """Preference updates validate types, persist, and round-trip through HTTP."""
        with tempfile.TemporaryDirectory() as temporary:
            manager = SpaceManager(Path(temporary))
            with patch("zephylo.web.server.SpaceManager", return_value=manager):
                server = make_server(port=0)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f"http://127.0.0.1:{server.server_port}"
                try:
                    values = {
                        "preferred_palette": "crimson",
                        "poster_aspect": "portrait",
                        "include_failure_boundaries": False,
                        "custom_note": "真实偏好",
                    }
                    request = Request(
                        base + "/api/spaces/poster/preferences",
                        data=json.dumps(values).encode(),
                        method="POST",
                    )
                    with urlopen(request) as response:
                        saved = json.load(response)
                    with urlopen(base + "/api/spaces/poster") as response:
                        self.assertEqual(json.load(response)["preferences"], saved)
                    slide = manager.directory("slide")
                    before = {p.name: p.read_bytes() for p in slide.iterdir()}
                    with urlopen(
                        Request(
                            base + "/api/spaces/poster/rsi/evolve",
                            data=b"",
                            method="POST",
                        )
                    ) as response:
                        evolved = json.load(response)
                    self.assertEqual(evolved["round"]["modality"], "poster")
                    self.assertEqual(evolved["round"]["preferences"], saved)
                    self.assertEqual(
                        before, {p.name: p.read_bytes() for p in slide.iterdir()}
                    )
                    for invalid in (
                        {"poster_aspect": "invalid"},
                        {"include_failure_boundaries": 1},
                        {"unknown": True},
                        [],
                        {"custom_note": "x" * 2001},
                    ):
                        with self.assertRaises(HTTPError) as caught:
                            urlopen(
                                Request(
                                    base + "/api/spaces/poster/preferences",
                                    data=json.dumps(invalid).encode(),
                                    method="POST",
                                )
                            )
                        self.assertEqual(caught.exception.code, 400)
                    with self.assertRaises(HTTPError) as caught:
                        urlopen(base + "/api/spaces/missing")
                    self.assertEqual(caught.exception.code, 404)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()

    def test_runtime_preference_injection(self) -> None:
        """The actual pipeline consumes scoped word limits, palette, and memory."""
        import fitz

        from zephylo.pipeline.runner import run_paper_pipeline

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = SpaceManager(root)
            manager.save_preferences(
                "web",
                {
                    "preferred_palette": "crimson",
                    "custom_note": "Keep source evidence",
                    "density_style": "compact",
                    "web_default_mode": "reader",
                },
            )
            context = {"web": manager.runtime_policy("web")}
            document = fitz.open()
            page = document.new_page()
            page.insert_text((60, 60), "A grounded model study. Limitations apply.")
            document.save(root / "source.pdf")
            document.close()
            run_paper_pipeline(
                root / "source.pdf",
                root / "output",
                modalities=("web",),
                offline=True,
                rsi_store_dir=root / "data/rsi",
                space_context=context,
            )
            program = json.loads((root / "output/design/web_program.json").read_text())
            self.assertEqual(program["palette"]["accent"], "#A8102E")
            self.assertEqual(program["priors"]["custom_note"], "Keep source evidence")
            self.assertEqual(program["priors"]["web_default_mode"], "reader")
            self.assertEqual(manager.runtime_policy("web"), context["web"])

    def test_python_readability(self) -> None:
        """New Python modules contain typed documented functions and no semicolons."""
        import ast

        paths = list((registry.ROOT / "src/zephylo/spaces").glob("*.py")) + [
            Path(__file__)
        ]
        for path in paths:
            source = path.read_text()
            self.assertFalse(
                any(
                    t.type == tokenize.OP and t.string == ";"
                    for t in tokenize.generate_tokens(io.StringIO(source).readline)
                )
            )
            tree = ast.parse(source)
            self.assertTrue(ast.get_docstring(tree))
            for node in ast.walk(tree):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                    self.assertTrue(ast.get_docstring(node), f"{path}:{node.lineno}")
                if isinstance(node, ast.FunctionDef):
                    self.assertIsNotNone(node.returns)
                    for argument in (
                        node.args.posonlyargs + node.args.args + node.args.kwonlyargs
                    ):
                        if argument.arg not in ("self", "cls"):
                            self.assertIsNotNone(argument.annotation)

    def test_live_chromium_spaces(self) -> None:
        """Home and Poster render without browser errors or horizontal overflow."""
        from playwright.sync_api import sync_playwright

        server = make_server(port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        output = registry.ROOT / "verification/studio_previews"
        output.mkdir(parents=True, exist_ok=True)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: (
                        errors.append(message.text) if message.type == "error" else None
                    ),
                )
                page.goto(f"http://127.0.0.1:{server.server_port}")
                page.locator(".space-tiles").wait_for()
                for width in (1440, 390):
                    page.set_viewport_size(
                        {"width": width, "height": 1000 if width == 1440 else 844}
                    )
                    page.locator('[data-view="home"]').evaluate("el => el.click()")
                    page.locator(".space-tiles").wait_for()
                    self.assertTrue(
                        page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth"
                        )
                    )
                    suffix = "" if width == 1440 else "_mobile"
                    page.screenshot(
                        path=str(output / f"studio_home_v11{suffix}.png"),
                        full_page=True,
                    )
                    page.locator('#space-nav [data-space="poster"]').evaluate(
                        "el => el.click()"
                    )
                    page.locator('[data-space-panel="create"]').wait_for()
                    self.assertTrue(page.locator('[data-space-tab="create"]').get_attribute("aria-selected") == "true")
                    self.assertFalse(page.locator("#space-preferences").is_visible())
                    self.assertEqual(page.locator("[data-mode]").count(), 0)
                    page.locator(".showcase-card img").first.wait_for()
                    page.evaluate(
                        "Promise.all([...document.images].map("
                        "i => i.decode().catch(() => {})))"
                    )
                    self.assertTrue(
                        page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth"
                        )
                    )
                    page.screenshot(
                        path=str(output / f"studio_space_poster{suffix}.png"),
                        full_page=True,
                    )
                    page.locator('[data-space-tab="rsi"]').click()
                    self.assertEqual(page.locator('[data-space-panel="rsi"] > .policy-card').count(), 1)
                    self.assertFalse(page.locator('[data-space-panel="create"]').is_visible())
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    page.screenshot(
                        path=str(output / f"studio_space_poster_rsi{suffix}.png"),
                        full_page=True,
                    )
                    page.locator('[data-space-tab="prefs"]').click()
                    self.assertTrue(page.locator("#space-preferences").is_visible())
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                self.assertEqual(errors, [])
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
