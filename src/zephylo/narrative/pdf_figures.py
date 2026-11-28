"""Locate raster and vector artwork above named figure captions."""

import re

import pymupdf

FIGURE_CAPTION = re.compile(r"^fig(?:ure)?\.?\s*(\d+)\s*[.:]\s*", re.I)


def _horizontal_overlap(a, b):
    return min(a.x1, b.x1) - max(a.x0, b.x0)


def figure_regions(page, blocks, tables):
    captions = [(pymupdf.Rect(block[:4]), block[4].strip(), match[1])
                for block in blocks if (match := FIGURE_CAPTION.match(block[4].strip()))]
    if not captions:
        return
    table_boxes = [pymupdf.Rect(table["bbox"]) for table in tables if re.match(r"^table\s*\d+", table["caption"], re.I)]
    artwork = [pymupdf.Rect(info["bbox"]) for info in page.get_image_info()]
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if rect.is_infinite or not rect.is_valid or max(rect.width, rect.height) < 4:
            continue
        artwork.append(rect + (-.7, -.7, .7, .7))
    artwork = [rect for rect in artwork if 6 <= rect.get_area() < .55 * page.rect.get_area()
               and not any((rect & table).get_area() > .6 * rect.get_area() for table in table_boxes)]

    obstacles = [(pymupdf.Rect(block[:4]), block[4]) for block in blocks]
    body_blocks = [rect for rect, text in obstacles if len(text.split()) >= 20 and
                   (text.count("\n") >= 2 or len(text.split()) >= 28)]
    for caption, text, number in captions:
        lane = caption + (-11, 0, 11, 0)
        boundaries = [*body_blocks, *table_boxes, *(other for other, _, _ in captions if other != caption)]
        floor = max([page.rect.y0, caption.y0 - .60 * page.rect.height] + [
            obstacle.y1 + 1 for obstacle in boundaries
            if obstacle.y1 < caption.y0 - 2
            and _horizontal_overlap(obstacle, lane) >= min(22, .30 * lane.width)
        ])
        candidates = [rect for rect in artwork if rect.y1 <= caption.y0 + 3 and rect.y1 > floor
                      and rect.y0 >= floor - 4 and _horizontal_overlap(rect, lane) > 0]
        if not candidates:
            continue
        crop = pymupdf.Rect(candidates[0])
        for rect in candidates[1:]:
            crop |= rect
        # Include neighbouring components on the same visual band for short captions.
        if caption.width < page.rect.width * .30:
            for rect in artwork:
                if floor <= rect.y0 < crop.y1 and crop.y0 < rect.y1 <= caption.y0 + 3 and (
                    _horizontal_overlap(rect, crop) >= -26
                ):
                    crop |= rect
        crop = pymupdf.Rect(crop.x0 - 8, max(floor, crop.y0 - 15), crop.x1 + 8,
                            min(caption.y0 - .5, crop.y1 + 13)) & page.rect
        if crop.width >= 30 and crop.height >= 25:
            yield crop, text, int(number), len(candidates)
