"""Shared UV island specifications and R15 joint extraction utilities for Roblox Classic 2D clothing."""

from __future__ import annotations

from collections import OrderedDict, deque
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

CANVAS_WIDTH = 585
CANVAS_HEIGHT = 559
CANVAS_SIZE = (CANVAS_WIDTH, CANVAS_HEIGHT)

DEFAULT_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

Box = Tuple[int, int, int, int]

# Exact 585x559 UV island bounding boxes (x1, y1, x2, y2), x2/y2 exclusive.
# Leaves 2px transparent gutters between adjacent islands.
UV_ISLANDS: "OrderedDict[str, Box]" = OrderedDict(
    [
        # TORSO (Shared layout for Shirt & Pants)
        ("torso_top", (231, 8, 359, 72)),        # 128x64  UP / Shoulders & Neck
        ("torso_right", (165, 74, 229, 202)),    # 64x128  R (Avatar's Right / Viewer's Left)
        ("torso_front", (231, 74, 359, 202)),    # 128x128 FRONT / Chest
        ("torso_left", (361, 74, 425, 202)),     # 64x128  L (Avatar's Left / Viewer's Right)
        ("torso_back", (427, 74, 555, 202)),     # 128x128 BACK
        ("torso_bottom", (231, 204, 359, 268)),  # 128x64  DOWN / Waist-Crotch underside
        # RIGHT LIMB (Right Arm on Shirt / Right Leg on Pants — Lower-Left)
        # Panel order left-to-right: Inner (L) -> Back (B) -> Outer (R) -> Front (F)
        ("right_limb_top", (217, 289, 281, 353)),     # 64x64   U
        ("right_limb_inner", (19, 355, 83, 483)),     # 64x128  L (Inner / Armpit or Inner Thigh)
        ("right_limb_back", (85, 355, 149, 483)),     # 64x128  B
        ("right_limb_outer", (151, 355, 215, 483)),   # 64x128  R (Outer)
        ("right_limb_front", (217, 355, 281, 483)),   # 64x128  F
        ("right_limb_bottom", (217, 485, 281, 549)),  # 64x64   D (Hand palm / Shoe sole)
        # LEFT LIMB (Left Arm on Shirt / Left Leg on Pants — Lower-Right, MIRRORED)
        # Panel order left-to-right: Front (F) -> Outer (L) -> Back (B) -> Inner (R)
        ("left_limb_top", (308, 289, 372, 353)),      # 64x64   U
        ("left_limb_front", (308, 355, 372, 483)),    # 64x128  F
        ("left_limb_outer", (374, 355, 438, 483)),    # 64x128  L (Outer)
        ("left_limb_back", (440, 355, 504, 483)),     # 64x128  B
        ("left_limb_inner", (506, 355, 570, 483)),    # 64x128  R (Inner / Armpit or Inner Thigh)
        ("left_limb_bottom", (308, 485, 372, 549)),   # 64x64   D (Hand palm / Shoe sole)
    ]
)

RIGHT_LIMB_WRAP_PANELS = (
    "right_limb_inner",
    "right_limb_back",
    "right_limb_outer",
    "right_limb_front",
)
LEFT_LIMB_WRAP_PANELS = (
    "left_limb_front",
    "left_limb_outer",
    "left_limb_back",
    "left_limb_inner",
)
ALL_LIMB_WRAP_PANELS = RIGHT_LIMB_WRAP_PANELS + LEFT_LIMB_WRAP_PANELS
LIMB_BOTTOM_PANELS = ("right_limb_bottom", "left_limb_bottom")


def _saturation_mask(rgb: np.ndarray, threshold: int = 80) -> np.ndarray:
    mx = rgb.max(axis=2).astype(np.int16)
    mn = rgb.min(axis=2).astype(np.int16)
    return (mx - mn) > threshold


def extract_uv_islands_from_clean(clean_template_path: Path | str) -> List[Box]:
    """Dynamically detect the 18 rectangular UV island bounding boxes from a clean template PNG."""
    path = Path(clean_template_path)
    with Image.open(path) as img:
        if img.size != CANVAS_SIZE:
            raise ValueError(
                f"Clean template {path} has size {img.size}, expected {CANVAS_SIZE}."
            )
        rgb = np.array(img.convert("RGB"))

    mask = _saturation_mask(rgb, threshold=80)
    height, width = mask.shape
    visited = np.zeros_like(mask, dtype=bool)
    boxes: List[Box] = []

    for y in range(height):
        for x in range(width):
            if mask[y, x] and not visited[y, x]:
                queue: deque[Tuple[int, int]] = deque([(y, x)])
                visited[y, x] = True
                x1 = x2 = x
                y1 = y2 = y
                area = 0
                while queue:
                    cy, cx = queue.popleft()
                    area += 1
                    if cx < x1:
                        x1 = cx
                    if cx > x2:
                        x2 = cx
                    if cy < y1:
                        y1 = cy
                    if cy > y2:
                        y2 = cy
                    if cy > 0 and mask[cy - 1, cx] and not visited[cy - 1, cx]:
                        visited[cy - 1, cx] = True
                        queue.append((cy - 1, cx))
                    if cy + 1 < height and mask[cy + 1, cx] and not visited[cy + 1, cx]:
                        visited[cy + 1, cx] = True
                        queue.append((cy + 1, cx))
                    if cx > 0 and mask[cy, cx - 1] and not visited[cy, cx - 1]:
                        visited[cy, cx - 1] = True
                        queue.append((cy, cx - 1))
                    if cx + 1 < width and mask[cy, cx + 1] and not visited[cy, cx + 1]:
                        visited[cy, cx + 1] = True
                        queue.append((cy, cx + 1))

                w = x2 - x1 + 1
                h = y2 - y1 + 1
                fill_ratio = area / float(w * h)
                # Excludes the two non-rectangular 3D avatar preview thumbnails at top-left.
                if area >= 4000 and fill_ratio >= 0.98:
                    boxes.append((x1, y1, x2 + 1, y2 + 1))

    return sorted(boxes, key=lambda b: (b[1], b[0]))


def verify_uv_islands(clean_template_path: Path | str) -> Dict[str, object]:
    """Verify the 18 UV islands extracted from a clean template match UV_ISLANDS with 0px drift."""
    extracted = extract_uv_islands_from_clean(clean_template_path)
    expected = list(UV_ISLANDS.values())

    extracted_set = set(extracted)
    expected_set = set(expected)

    if len(extracted) != 18 or extracted_set != expected_set:
        missing = sorted(expected_set - extracted_set)
        extra = sorted(extracted_set - expected_set)
        raise ValueError(
            f"UV island mismatch in {clean_template_path}: "
            f"found {len(extracted)} islands (expected 18). "
            f"Missing={missing}, Extra={extra}"
        )

    return {
        "template": str(clean_template_path),
        "count": len(extracted),
        "drift_px": 0,
        "islands": {name: list(box) for name, box in UV_ISLANDS.items()},
    }


def _find_dashed_rows(
    white_on_color: np.ndarray,
    y_start: int,
    y_end: int,
    x_start: int,
    x_end: int,
    min_count: int = 100,
    min_runs: int = 25,
) -> List[int]:
    hits: List[int] = []
    for y in range(y_start, y_end):
        row = white_on_color[y, x_start:x_end]
        count = int(row.sum())
        if count > min_count:
            runs = int(np.sum(np.diff(row.astype(np.int8)) == 1))
            if runs >= min_runs:
                hits.append(y)
    return hits


def _collapse_adjacent_rows(rows: List[int]) -> List[int]:
    if not rows:
        return []
    groups: List[List[int]] = [[rows[0]]]
    for y in rows[1:]:
        if y == groups[-1][-1] + 1:
            groups[-1].append(y)
        else:
            groups.append([y])
    return [int(round(sum(g) / len(g))) for g in groups]


def extract_r15_lines(
    marked_template_path: Path | str,
    clean_template_path: Path | str,
) -> Dict[str, int]:
    """Extract exact R15 white dotted-line Y-coordinates from marked + clean templates."""
    marked_path = Path(marked_template_path)
    clean_path = Path(clean_template_path)

    with Image.open(marked_path) as m_img, Image.open(clean_path) as c_img:
        if m_img.size != CANVAS_SIZE or c_img.size != CANVAS_SIZE:
            raise ValueError(
                f"Templates must be {CANVAS_SIZE}; got marked={m_img.size}, clean={c_img.size}."
            )
        marked = np.array(m_img.convert("RGB"))
        clean = np.array(c_img.convert("RGB"))

    near_white = (marked[:, :, 0] > 235) & (marked[:, :, 1] > 235) & (marked[:, :, 2] > 235)
    white_on_color = near_white & _saturation_mask(clean, threshold=80)

    torso_rows = _collapse_adjacent_rows(
        _find_dashed_rows(white_on_color, 74, 202, 165, 555)
    )
    limb_rows = _collapse_adjacent_rows(
        _find_dashed_rows(white_on_color, 355, 483, 19, 570)
    )

    if len(torso_rows) != 1:
        raise ValueError(
            f"Expected 1 R15 waist dashed line in torso (y=74..202), found {torso_rows}."
        )
    if len(limb_rows) != 2:
        raise ValueError(
            f"Expected 2 R15 dashed lines in limbs (y=355..483), found {limb_rows}."
        )

    torso_waist = torso_rows[0]
    limb_mid, limb_end = sorted(limb_rows)

    return {
        "torso_waist": torso_waist,
        "limb_mid": limb_mid,
        "limb_end": limb_end,
        "torso_waist_offset": torso_waist - 74,
        "limb_mid_offset": limb_mid - 355,
        "limb_end_offset": limb_end - 355,
    }


def build_uv_mask() -> np.ndarray:
    """Return a (559, 585) boolean mask that is True strictly inside the 18 UV islands."""
    mask = np.zeros((CANVAS_HEIGHT, CANVAS_WIDTH), dtype=bool)
    for x1, y1, x2, y2 in UV_ISLANDS.values():
        mask[y1:y2, x1:x2] = True
    return mask


def get_template_paths(assets_dir: Path | str = DEFAULT_ASSETS_DIR) -> Dict[str, Path]:
    base = Path(assets_dir)
    return {
        "shirt_clean": base / "template_shirt_clean.png",
        "pants_clean": base / "template_pants_clean.png",
        "shirt_marked": base / "template_shirt_marked.png",
        "pants_marked": base / "template_pants_marked.png",
    }
