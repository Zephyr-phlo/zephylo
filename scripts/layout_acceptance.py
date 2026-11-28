"""Compare saved HTML layouts and independently render the delivered PPTX in LibreOffice."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
import pymupdf

from zephylo.evaluation.benchmark import contact_sheet
from zephylo.library.layout_composer import PLACEHOLDER, exhibit_identity, measure_layout


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inventory(path, page):
    deck = read(path / "slides/deck_blueprint.json")["slides"]
    figures = {item["path"]: item for item in read(path / "narrative/metadata.json")["figures"]}
    exhibits, labels, measurements = Counter(), [], []
    max_geometry_delta = 0.
    for index, slide in enumerate(deck, start=1):
        assigned = slide.get("layout_assets") or []
        if assigned:
            exhibits.update(ref["identity"] for ref in assigned)
        else:
            exhibits.update(exhibit_identity("figure", {"id": name, **figures.get(name, {}), "path": name})
                            for name in slide["figure_paths"])
            if slide["table_data"]:
                exhibits.update([exhibit_identity("table", slide["table_data"])])
        labels.extend((index, item["label"]) for item in slide["visual_items"]
                      if PLACEHOLDER.fullmatch(item["label"].strip()))
        page.goto((path / "slides" / f"slide_{index:02d}.html").as_uri(), wait_until="load")
        page.evaluate("document.fonts.ready")
        measurements.append({"slide": index, **measure_layout(page)})
        params = slide.get("layout_params")
        if params:
            painted = page.locator(".composer-copy, [data-layout-node], [data-exhibit-id]").evaluate_all(
                "elements => elements.map(el => {const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height];})"
            )
            planned = [params["text_box"], *params["asset_boxes"], *params["node_boxes"]]
            assert len(painted) == len(planned), f"Slide {index}: layout slots missing"
            for actual, expected in zip(painted, planned):
                max_geometry_delta = max(max_geometry_delta, *(abs(a-b) for a,b in zip(actual, expected)))
    duplicates = {key: count for key, count in exhibits.items() if count > 1}
    return {
        "pages": len(deck), "exhibits_used": len(exhibits), "duplicates": duplicates,
        "repeat_count": sum(n - 1 for n in duplicates.values()), "generic_labels": labels,
        "large_gaps": [slide["slide"] for slide in measurements
                       if not slide["cover"] and slide["bottom_whitespace_ratio"] > .22],
        "occupancy_outliers": [slide["slide"] for slide in measurements if not slide["cover"]
                               and not .58 <= slide["effective_occupancy"] <= .82],
        "overflow": [slide["slide"] for slide in measurements if slide["overflow"] or slide["overflowing_slots"]],
        "templates": dict(Counter(slide["template_id"] for slide in deck)),
        "grammars": dict(Counter(slide["visual_element"] for slide in deck if slide["visual_element"])),
        "measurements": measurements, "html_geometry_max_delta_px": max_geometry_delta,
        "without_exhibit_or_graph": [s["slide_number"] for s in deck if s["archetype"] != "title"
                                     and not (s["figure_paths"] or s["table_data"] or s["visual_element"])],
    }


def render_native(run, office):
    src = run / "slides/presentation.pptx"
    pngs = run / "pptx_rendered"
    pngs.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="zephylo-office-") as profile:
        subprocess.run([office, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--convert-to",
                        "pdf:impress_pdf_Export", "--outdir", str(pngs), str(src)],
                       check=True, capture_output=True, text=True, timeout=120)
    pdf = pngs / "presentation.pdf"
    presentation = Presentation(src)
    images, heading_collisions = [], []
    with pymupdf.open(pdf) as document:
        assert len(document) == len(presentation.slides)
        for index, page in enumerate(document, 1):
            png = pngs / f"slide_{index:02d}.png"
            page.get_pixmap(matrix=pymupdf.Matrix(1280/page.rect.width, 720/page.rect.height),
                            alpha=False).save(png)
            images.append(png)
            native = presentation.slides[index - 1]
            divider = next((shape for shape in native.shapes if shape.name == "LayoutComposer header divider"), None)
            if divider:
                fence = (divider.top / presentation.slide_height) * page.rect.height
                header = [block for block in page.get_text("blocks") if block[1] < fence and block[6] == 0]
                if any(block[3] > fence for block in header):
                    heading_collisions.append(index)
    shapes = [shape for slide in presentation.slides for shape in slide.shapes]
    delivery = {
        "file": str(src), "sheet": contact_sheet(images, run / "pptx_contact.png"), "pdf": str(pdf),
        "notes_pages": sum(bool(slide.notes_slide.notes_text_frame.text.strip()) for slide in presentation.slides),
        "editable_nodes": sum(shape.name.endswith("LayoutComposer node") and shape.has_text_frame for shape in shapes),
        "editable_charts": sum(shape.has_chart for shape in shapes),
        "editable_tables": sum(shape.has_table for shape in shapes),
        "pictures": sum(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in shapes),
        "native_geometry_max_delta_px": 0., "heading_collisions": heading_collisions,
    }
    deck = read(run / "slides/deck_blueprint.json")
    for native, blueprint in zip(presentation.slides, deck["slides"]):
        geometry = blueprint.get("layout_params")
        if not geometry:
            continue
        nodes = [shape for shape in native.shapes if shape.name.endswith("LayoutComposer node")]
        assert len(nodes) == len(geometry["node_boxes"])
        copy = next(shape for shape in native.shapes if shape.name == "LayoutComposer copy")
        pairs = [(copy, geometry["text_box"]), *zip(nodes, geometry["node_boxes"])]
        for shape, box in pairs:
            delta = max(abs(getattr(shape, field)/9525 - px)
                        for field, px in zip(("left", "top", "width", "height"), box))
            delivery["native_geometry_max_delta_px"] = max(delivery["native_geometry_max_delta_px"], delta)
    return delivery


def markdown(rows, baseline, current, report):
    lines = ["# LayoutComposer 实测对比", "",
             f"基线 {baseline.name}，本轮 {current.name}。", "",
             f"源码版本 {report.get('source_revision')}，worker {report.get('workers')}，模式 {report.get('mode')}。",
             f"生成 {report.get('generation_route')}，评审 {report.get('review_route')}。", "",
             "Chromium 以 1280×720 复测两组 HTML。底部留白从最后一个实际内容块量到画布下沿，"
             "排除封面、页脚和空布局容器。占用率是正文区内容块并集除以正文区面积。重复数按同一展品超出首次的次数计。", "",
             "| 论文 | 页数 | 重复原图表 | >22% 底部留白页 | 泛化标签 | 版式数 | 图元数 | 58–82% 之外的页 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        old, new = (row[name] for name in ("baseline", "current"))
        if not new:
            lines.append(f"| {row['paper']} | 本轮无幻灯片 | — | — | — | — | — |")
            continue
        values = [(old["pages"], new["pages"]), (old["repeat_count"], new["repeat_count"]),
                  (len(old["large_gaps"]), len(new["large_gaps"])),
                  (len(old["generic_labels"]), len(new["generic_labels"])),
                  (len(old["templates"]), len(new["templates"])), (len(old["grammars"]), len(new["grammars"])),
                  (len(old["occupancy_outliers"]), len(new["occupancy_outliers"]))]
        lines.append(f"| {row['paper']} | " + " | ".join(f"{a} → {b}" for a, b in values) + " |")
    lines.extend(("", "## 产物与未达标页", ""))
    for row in rows:
        lines.extend([f"### {row['paper']}", ""])
        if not row["current"]:
            lines.extend([f"评测状态 {row['failure']}。", ""])
            continue
        native, metrics = row["pptx"], row["current"]
        lines.append(f"- 留白超阈值页 {metrics['large_gaps']}，占用率超范围页 "
                     f"{metrics['occupancy_outliers']}，溢出页 {metrics['overflow']}。")
        lines.append(f"- 无原图表或 RST 信息图的正文页 {metrics['without_exhibit_or_graph']}。"
                     f" Chromium 槽位相对蓝图的最大偏差 {metrics['html_geometry_max_delta_px']:.4f} px。")
        lines.append(f"- 蓝图与 PPTX 原生文字和节点形状的最大坐标偏差 "
                     f"{native['native_geometry_max_delta_px']:.4f} px。可编辑节点 {native['editable_nodes']} 个，"
                     f"表格 {native['editable_tables']} 个，图表 {native['editable_charts']} 个，"
                     f"图片 {native['pictures']} 张，带备注 {native['notes_pages']} 页。"
                     f" LibreOffice 标题分隔线碰撞页 {native['heading_collisions']}。")
        lines.append(f"- [PPTX]({native['file']}) · [PPTX 联系表]({native['sheet']}) · [HTML 联系表]({row['html']})")
        lines.append(f"- 端到端耗时 {row['elapsed_seconds']:.1f} 秒，模型调用 {row['calls']} 次，"
                     f"传输或解析回退 {row['fallbacks']} 次，checkpoint provenance {'有' if row['checkpoint'] else '无'}。")
        if row["failure"]:
            lines.append(f"- 原评测门禁 {row['failure']}。")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--soffice", default="soffice")
    args = parser.parse_args()
    baseline, current = args.baseline.resolve(), args.current.resolve()
    prior = {row["paper"]: row for row in read(baseline / "report.json")["papers"]}
    report = read(current / "report.json")
    rows = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        for row in report["papers"]:
            paper, destination = row["paper"], Path(row["run"]).resolve()
            record = {"paper": paper, "baseline": inventory(Path(prior[paper]["run"]).resolve(), page),
                      "current": None, "failure": row.get("failure_reason"), "html": row.get("contact_sheet"),
                      "elapsed_seconds": row["elapsed_seconds"], "calls": row["calls"], "fallbacks": row["fallbacks"],
                      "checkpoint": (destination / "checkpoint_provenance.json").exists()}
            if (destination / "slides/deck_blueprint.json").exists() and (destination / "slides/presentation.pptx").exists():
                record["current"] = inventory(destination, page)
                record["pptx"] = render_native(destination, args.soffice)
            rows.append(record)
        browser.close()
    (current / "layout_comparison.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    (current / "layout_comparison.md").write_text(markdown(rows, baseline, current, report) + "\n")


if __name__ == "__main__":
    main()
