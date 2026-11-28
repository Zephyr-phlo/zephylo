"""Frozen ArcBench dev style references for evaluators."""

from hashlib import sha256

from PIL import Image, ImageDraw
import pymupdf

REFERENCE_PAGES = {
    30: {"cover": 1, "method": 6, "results": 10, "closing": 17},
    36: {"cover": 1, "method": 7, "results": 12, "closing": 18},
    94: {"cover": 1, "method": 15, "results": 19, "closing": 26},
}
REFERENCE_VERSION = "arcbench-dev-author-style-v1"


def reference_pages_for(index):
    """Remove the evaluated paper before resolving any reference PDF."""
    return {other: pages.copy() for other, pages in REFERENCE_PAGES.items() if other != index}


def render_reference_sheets(resolve_pdf, index, destination):
    """Render four labelled reference tiles per other dev author deck."""
    destination.mkdir(parents=True, exist_ok=True)
    references = []
    for other, pages in reference_pages_for(index).items():
        pdf_path = resolve_pdf(other)
        if pdf_path is None:
            raise ValueError(f"ArcBench style reference #{other} author PDF is missing")
        canvas = Image.new("RGB", (1920, 1280), "#eef0f3")
        draw = ImageDraw.Draw(canvas)
        with pymupdf.open(pdf_path) as pdf:
            for tile, (role, number) in enumerate(pages.items()):
                if not 1 <= number <= pdf.page_count:
                    raise ValueError(f"ArcBench style reference #{other} has no page {number}")
                page = pdf[number - 1]
                scale = min(944 / page.rect.width, 608 / page.rect.height)
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                x, y = (tile % 2) * 960, (tile // 2) * 640
                draw.text((x + 8, y + 4), f"Style reference / {role} / page {number}", fill="#25303e")
                canvas.paste(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples), (x + 8, y + 22))
        output = destination / f"reference_{other}.jpg"
        canvas.save(output, quality=92)
        references.append({"index": other, "pages": pages, "image": str(output),
                           "source_sha256": sha256(pdf_path.read_bytes()).hexdigest()})
    return references
