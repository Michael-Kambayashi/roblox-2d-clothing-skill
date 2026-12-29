"""Post-process raw generated Roblox Classic 2D clothing images into upload-ready 585x559 RGBA PNGs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from uv_spec import (  # noqa: E402
    ALL_LIMB_WRAP_PANELS,
    CANVAS_HEIGHT,
    CANVAS_SIZE,
    CANVAS_WIDTH,
    DEFAULT_ASSETS_DIR,
    LIMB_BOTTOM_PANELS,
    UV_ISLANDS,
    build_uv_mask,
    extract_r15_lines,
    get_template_paths,
    verify_uv_islands,
)


def parse_hex_color(value: str) -> Optional[Tuple[int, int, int]]:
    s = value.strip()
    if s.lower() == "none":
        return None
    if s.startswith("#"):
        s = s[1:]
    if len(s) != 6:
        raise ValueError(f"Invalid chroma-key hex color '{value}'. Expected '#RRGGBB' or 'none'.")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def rgb_to_hsv_arrays(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized RGB [0..255] -> HSV (H in degrees [0..360), S in [0..1], V in [0..1])."""
    r = rgb[..., 0].astype(np.float32) / 255.0
    g = rgb[..., 1].astype(np.float32) / 255.0
    b = rgb[..., 2].astype(np.float32) / 255.0

    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    diff = mx - mn

    h = np.zeros_like(mx)
    nz = diff > 1e-6

    r_max = nz & (mx == r)
    g_max = nz & (mx == g) & ~r_max
    b_max = nz & (mx == b) & ~r_max & ~g_max

    h[r_max] = (60.0 * ((g[r_max] - b[r_max]) / diff[r_max])) % 360.0
    h[g_max] = (60.0 * ((b[g_max] - r[g_max]) / diff[g_max]) + 120.0) % 360.0
    h[b_max] = (60.0 * ((r[b_max] - g[b_max]) / diff[b_max]) + 240.0) % 360.0

    s = np.zeros_like(mx)
    pos = mx > 1e-6
    s[pos] = diff[pos] / mx[pos]
    return h, s, mx


def circular_hue_diff(h1: np.ndarray, h2: float) -> np.ndarray:
    d = np.abs(h1 - h2) % 360.0
    return np.minimum(d, 360.0 - d)


def dilate_mask(mask: np.ndarray, radius: int) -> np.ndarray:
    """Pure-numpy 3x3 Chebyshev dilation repeated `radius` times."""
    out = mask.copy()
    for _ in range(radius):
        padded = np.pad(out, 1, mode="constant", constant_values=False)
        nxt = np.zeros_like(out)
        for dy in range(3):
            for dx in range(3):
                nxt |= padded[dy : dy + out.shape[0], dx : dx + out.shape[1]]
        out = nxt
    return out


def _find_segments(proj: np.ndarray, thr: float, min_len: int) -> List[Tuple[int, int]]:
    segs: List[Tuple[int, int]] = []
    in_s = False
    s0 = 0
    for i, v in enumerate(proj):
        if v > thr and not in_s:
            in_s = True
            s0 = i
        elif v <= thr and in_s:
            in_s = False
            if i - s0 >= min_len:
                segs.append((s0, i))
    if in_s and len(proj) - s0 >= min_len:
        segs.append((s0, len(proj)))
    return segs


def crop_1024_native(raw_img: Image.Image, tolerance_px: int = 8) -> Tuple[np.ndarray, Dict[str, object]]:
    """Pure lossless 1:1 crop of a 585x559 UV template centered inside a 1024x1024 output (ZERO resizing).

    Measures the actual 18-island outer bounding box inside the raw image:
      Expected 18-island span on 585x559: x=19..570 (w=551), y=8..549 (h=541).
    If the detected span matches 551x541 within `tolerance_px`, crops the exact 585x559 region directly
    at 1:1 native pixels with zero interpolation/resampling.
    Otherwise falls back to `auto_pack_raw_panels` and reports the measured scale factor.
    """
    rgba = np.array(raw_img.convert("RGBA"), dtype=np.uint8)
    h, w = rgba.shape[:2]
    expected_w, expected_h = 551, 541  # (570 - 19), (549 - 8)
    ox_default = (w - CANVAS_WIDTH) // 2
    oy_default = (h - CANVAS_HEIGHT) // 2

    # Estimate uniform padding color from corners + inner margin
    corner_px = np.array(
        [rgba[4, 4, :3], rgba[4, w - 5, :3], rgba[h - 5, 4, :3], rgba[h - 5, w - 5, :3]],
        dtype=np.float32,
    )
    bg_rgb = np.median(corner_px, axis=0)
    dist_bg = np.sqrt(np.sum((rgba[..., :3].astype(np.float32) - bg_rgb) ** 2, axis=2))
    # Also exclude pure black gutter fill inside the 585x559 guide box and the 1px gray frame
    not_black = rgba[..., :3].max(axis=2) > 22
    fg = (rgba[..., 3] > 20) & (dist_bg > 24.0) & not_black

    # Ignore any thin 1px frame outline by requiring row/col density >= 25px
    ys = np.where(fg.sum(axis=1) >= 25)[0]
    xs = np.where(fg.sum(axis=0) >= 25)[0]

    if len(xs) > 0 and len(ys) > 0:
        rx1, rx2 = int(xs[0]), int(xs[-1]) + 1
        ry1, ry2 = int(ys[0]), int(ys[-1]) + 1
        det_w, det_h = rx2 - rx1, ry2 - ry1
        scale_x = round(det_w / float(expected_w), 4)
        scale_y = round(det_h / float(expected_h), 4)

        if abs(det_w - (CANVAS_WIDTH + 2)) <= tolerance_px and abs(det_h - (CANVAS_HEIGHT + 2)) <= tolerance_px:
            # Exact 587x561 outer 1px guide frame detected -> pure 1:1 crop inside the frame!
            cx1 = max(0, min(w - CANVAS_WIDTH, rx1 + 1))
            cy1 = max(0, min(h - CANVAS_HEIGHT, ry1 + 1))
            cropped = rgba[cy1 : cy1 + CANVAS_HEIGHT, cx1 : cx1 + CANVAS_WIDTH].copy()
            return cropped, {
                "mode": "pure_1to1_crop_frame",
                "resized": False,
                "detected_span": [det_w, det_h],
                "expected_span": [CANVAS_WIDTH + 2, CANVAS_HEIGHT + 2],
                "scale_xy": [round(det_w / float(CANVAS_WIDTH + 2), 4), round(det_h / float(CANVAS_HEIGHT + 2), 4)],
                "crop_origin": [cx1, cy1],
                "offset_from_center": [cx1 - ox_default, cy1 - oy_default],
            }

        if abs(det_w - expected_w) <= tolerance_px and abs(det_h - expected_h) <= tolerance_px:
            # Pure 1:1 crop aligned to exact (19, 8) UV origin — ZERO resizing!
            cx1 = max(0, min(w - CANVAS_WIDTH, rx1 - 19))
            cy1 = max(0, min(h - CANVAS_HEIGHT, ry1 - 8))
            cropped = rgba[cy1 : cy1 + CANVAS_HEIGHT, cx1 : cx1 + CANVAS_WIDTH].copy()
            return cropped, {
                "mode": "pure_1to1_crop_islands",
                "resized": False,
                "detected_span": [det_w, det_h],
                "expected_span": [expected_w, expected_h],
                "scale_xy": [scale_x, scale_y],
                "crop_origin": [cx1, cy1],
                "offset_from_center": [cx1 - ox_default, cy1 - oy_default],
            }

        # Fallback: Nano Banana zoomed/scaled the UV block -> auto-pack cleanly
        packed, did_pack = auto_pack_raw_panels(raw_img)
        return packed, {
            "mode": "fallback_auto_pack" if did_pack else "fallback_bicubic_resize",
            "resized": True,
            "detected_span": [det_w, det_h],
            "expected_span": [expected_w, expected_h],
            "scale_xy": [scale_x, scale_y],
        }

    # Could not detect bounds; try exact centered crop
    cropped = rgba[oy_default : oy_default + CANVAS_HEIGHT, ox_default : ox_default + CANVAS_WIDTH].copy()
    return cropped, {
        "mode": "center_crop_unverified",
        "resized": False,
        "crop_origin": [ox_default, oy_default],
    }


def auto_pack_raw_panels(raw_img: Image.Image) -> Tuple[np.ndarray, bool]:
    """Detect and individually pack the 18 UV islands from a 1:1 / non-585x559 raw template render.

    Uses BICUBIC per-panel resampling to avoid whole-canvas stretch distortion and keep pixel grain crisp.
    Returns (packed_585x559_rgba_array, did_auto_pack).
    """
    rgba = np.array(raw_img.convert("RGBA"), dtype=np.uint8)
    h, w = rgba.shape[:2]

    # Estimate uniform outer background color from the 4 corners (handles #000000, light gray, or #FF00FF).
    corner_px = np.array(
        [
            rgba[2, 2, :3],
            rgba[2, w - 3, :3],
            rgba[h - 3, 2, :3],
            rgba[h - 3, w - 3, :3],
        ],
        dtype=np.float32,
    )
    bg_rgb = np.median(corner_px, axis=0)
    dist_bg = np.sqrt(np.sum((rgba[..., :3].astype(np.float32) - bg_rgb) ** 2, axis=2))
    fg = (rgba[..., 3] > 20) & (dist_bg > 18.0)

    sx = w / 1024.0
    sy = h / 1024.0

    # Find torso & limb bands
    row_proj = fg.sum(axis=1)
    y_min_gap = max(12, int(20 * sy))
    # First split upper torso cluster vs lower limb cluster via largest empty band around middle (y=40%..60%)
    mid_lo, mid_hi = int(0.42 * h), int(0.58 * h)
    mid_empty = np.where(row_proj[mid_lo:mid_hi] < w * 0.03)[0]
    if len(mid_empty) < y_min_gap // 2:
        return np.array(raw_img.convert("RGBA").resize(CANVAS_SIZE, Image.Resampling.BICUBIC)), False
    split_y = mid_lo + int(np.median(mid_empty))

    # Torso bands
    torso_top_y = _find_segments(fg[: int(0.16 * h), int(0.33 * w) : int(0.68 * w)].sum(axis=1), 0.08 * w, int(0.05 * h))
    torso_mid_y = _find_segments(fg[int(0.10 * h) : int(0.40 * h), int(0.20 * w) : int(0.98 * w)].sum(axis=1), 0.30 * w, int(0.15 * h))
    torso_btm_y = _find_segments(fg[int(0.34 * h) : split_y, int(0.33 * w) : int(0.68 * w)].sum(axis=1), 0.08 * w, int(0.05 * h))
    if not (len(torso_top_y) == 1 and len(torso_mid_y) == 1 and len(torso_btm_y) == 1):
        return np.array(raw_img.convert("RGBA").resize(CANVAS_SIZE, Image.Resampling.BICUBIC)), False

    tt_y = torso_top_y[0]
    tm_y = (torso_mid_y[0][0] + int(0.10 * h), torso_mid_y[0][1] + int(0.10 * h))
    tb_y = (torso_btm_y[0][0] + int(0.34 * h), torso_btm_y[0][1] + int(0.34 * h))

    tx = _find_segments(fg[tm_y[0] + int(15 * sy) : tm_y[1] - int(15 * sy), :].sum(axis=0), 0.10 * h, int(0.06 * w))
    if len(tx) != 4:
        return np.array(raw_img.convert("RGBA").resize(CANVAS_SIZE, Image.Resampling.BICUBIC)), False

    # Limb bands
    limb_top_y = _find_segments(fg[split_y : int(0.66 * h), int(0.33 * w) : int(0.68 * w)].sum(axis=1), 0.07 * w, int(0.05 * h))
    limb_mid_y = _find_segments(fg[int(0.60 * h) : int(0.90 * h), :].sum(axis=1), 0.30 * w, int(0.15 * h))
    if not (len(limb_top_y) == 1 and len(limb_mid_y) == 1):
        return np.array(raw_img.convert("RGBA").resize(CANVAS_SIZE, Image.Resampling.BICUBIC)), False

    lt_y = (limb_top_y[0][0] + split_y, limb_top_y[0][1] + split_y)
    lm_y_start = limb_mid_y[0][0] + int(0.60 * h)
    lm_y_end_raw = limb_mid_y[0][1] + int(0.60 * h)

    # Check if limb bottom squares exist in fg (on shirts they may be keyed to bg color or pure magenta)
    # Search for a thin dark gutter row between limb_mid and limb_btm FIRST so magenta-on-magenta shirts split cleanly.
    cx_test = int(0.43 * w)
    gutter_rows = [
        yy
        for yy in range(max(lm_y_start + int(200 * sy), int(0.85 * h)), min(h - 2, int(0.90 * h)))
        if rgba[yy, cx_test, :3].max() < 90
    ]
    limb_btm_y = _find_segments(fg[int(0.86 * h) : h, int(0.33 * w) : int(0.68 * w)].sum(axis=1), 0.07 * w, int(0.05 * h))
    if gutter_rows:
        lm_y_end = gutter_rows[0]
        gutter_end = gutter_rows[-1] + 1
        lb_y = (gutter_end, min(h, gutter_end + (lt_y[1] - lt_y[0])))
    elif len(limb_btm_y) == 1:
        lb_y = (limb_btm_y[0][0] + int(0.86 * h), limb_btm_y[0][1] + int(0.86 * h))
        lm_y_end = min(lm_y_end_raw, lb_y[0] - 2)
    else:
        expected_mid_h = int(250 * sy)
        lm_y_end = min(lm_y_end_raw, lm_y_start + expected_mid_h)
        lb_y = (min(h - 1, lm_y_end + 3), min(h, lm_y_end + 3 + (lt_y[1] - lt_y[0])))

    lx = _find_segments(fg[lm_y_start + int(15 * sy) : lm_y_end - int(30 * sy), :].sum(axis=0), 0.08 * h, int(0.06 * w))
    if len(lx) != 8:
        return np.array(raw_img.convert("RGBA").resize(CANVAS_SIZE, Image.Resampling.BICUBIC)), False

    src_map = {
        "torso_top": (tx[1][0], tt_y[0], tx[1][1], tt_y[1]),
        "torso_right": (tx[0][0], tm_y[0], tx[0][1], tm_y[1]),
        "torso_front": (tx[1][0], tm_y[0], tx[1][1], tm_y[1]),
        "torso_left": (tx[2][0], tm_y[0], tx[2][1], tm_y[1]),
        "torso_back": (tx[3][0], tm_y[0], tx[3][1], tm_y[1]),
        "torso_bottom": (tx[1][0], tb_y[0], tx[1][1], tb_y[1]),
        "right_limb_top": (lx[3][0], lt_y[0], lx[3][1], lt_y[1]),
        "right_limb_inner": (lx[0][0], lm_y_start, lx[0][1], lm_y_end),
        "right_limb_back": (lx[1][0], lm_y_start, lx[1][1], lm_y_end),
        "right_limb_outer": (lx[2][0], lm_y_start, lx[2][1], lm_y_end),
        "right_limb_front": (lx[3][0], lm_y_start, lx[3][1], lm_y_end),
        "right_limb_bottom": (lx[3][0], lb_y[0], lx[3][1], lb_y[1]),
        "left_limb_top": (lx[4][0], lt_y[0], lx[4][1], lt_y[1]),
        "left_limb_front": (lx[4][0], lm_y_start, lx[4][1], lm_y_end),
        "left_limb_outer": (lx[5][0], lm_y_start, lx[5][1], lm_y_end),
        "left_limb_back": (lx[6][0], lm_y_start, lx[6][1], lm_y_end),
        "left_limb_inner": (lx[7][0], lm_y_start, lx[7][1], lm_y_end),
        "left_limb_bottom": (lx[4][0], lb_y[0], lx[4][1], lb_y[1]),
    }

    canvas = Image.new("RGBA", CANVAS_SIZE, (0, 0, 0, 0))
    for name, dst_box in UV_ISLANDS.items():
        sx1, sy1, sx2, sy2 = src_map[name]
        dw, dh = dst_box[2] - dst_box[0], dst_box[3] - dst_box[1]
        if sx2 <= sx1 or sy2 <= sy1:
            continue
        crop = raw_img.convert("RGBA").crop((sx1, sy1, sx2, sy2)).resize((dw, dh), Image.Resampling.BICUBIC)
        canvas.paste(crop, (dst_box[0], dst_box[1]))
    return np.array(canvas, dtype=np.uint8), True


def compute_border_edge_score(grad: np.ndarray, dx: int, dy: int) -> float:
    """Evaluate gradient alignment along the 18 UV island boundaries for candidate image shift (dx, dy)."""
    h, w = grad.shape
    total = 0.0
    for x1, y1, x2, y2 in UV_ISLANDS.values():
        sx1, sy1 = x1 - dx, y1 - dy
        sx2, sy2 = x2 - dx, y2 - dy
        if sx1 < 1 or sy1 < 1 or sx2 >= w or sy2 >= h:
            return -1.0
        total += float(grad[sy1, sx1:sx2].sum() + grad[sy1 - 1, sx1:sx2].sum())
        total += float(grad[sy2 - 1, sx1:sx2].sum() + grad[sy2, sx1:sx2].sum())
        total += float(grad[sy1:sy2, sx1].sum() + grad[sy1:sy2, sx1 - 1].sum())
        total += float(grad[sy1:sy2, sx2 - 1].sum() + grad[sy1:sy2, sx2].sum())
    return total


def snap_global_drift(arr: np.ndarray, max_shift: int, min_improvement: float = 0.15) -> Tuple[np.ndarray, Tuple[int, int]]:
    """Detect and snap minor global (dx, dy) drift by maximizing edge alignment on UV borders."""
    if max_shift <= 0:
        return arr, (0, 0)

    rgb = arr[..., :3].astype(np.float32)
    alpha = arr[..., 3:4].astype(np.float32) / 255.0
    lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) * alpha[..., 0]

    gx = np.abs(np.diff(lum, axis=1, prepend=lum[:, :1])) + 255.0 * np.abs(
        np.diff(alpha[..., 0], axis=1, prepend=alpha[:, :1, 0])
    )
    gy = np.abs(np.diff(lum, axis=0, prepend=lum[:1, :])) + 255.0 * np.abs(
        np.diff(alpha[..., 0], axis=0, prepend=alpha[:1, :, 0])
    )
    grad = gx + gy

    base_score = compute_border_edge_score(grad, 0, 0)
    best_shift = (0, 0)
    best_score = base_score

    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            if dx == 0 and dy == 0:
                continue
            score = compute_border_edge_score(grad, dx, dy)
            if score > best_score:
                best_score = score
                best_shift = (dx, dy)

    if best_shift != (0, 0) and base_score > 0:
        if best_score < base_score * (1.0 + min_improvement):
            return arr, (0, 0)
    elif best_shift != (0, 0) and best_score <= 0:
        return arr, (0, 0)

    dx, dy = best_shift
    if dx == 0 and dy == 0:
        return arr, (0, 0)

    shifted = np.zeros_like(arr)
    src_x1, src_y1 = max(0, -dx), max(0, -dy)
    src_x2, src_y2 = min(CANVAS_WIDTH, CANVAS_WIDTH - dx), min(CANVAS_HEIGHT, CANVAS_HEIGHT - dy)
    dst_x1, dst_y1 = max(0, dx), max(0, dy)
    shifted[dst_y1 : dst_y1 + (src_y2 - src_y1), dst_x1 : dst_x1 + (src_x2 - src_x1)] = arr[src_y1:src_y2, src_x1:src_x2]
    return shifted, best_shift


def apply_panel_edits(
    arr: np.ndarray,
    swaps: List[str],
    flips: List[str],
    shifts: List[str],
) -> None:
    for spec in swaps:
        if ":" not in spec:
            raise ValueError(f"Invalid --swap '{spec}'. Expected 'panelA:panelB'.")
        a_name, b_name = spec.split(":", 1)
        if a_name not in UV_ISLANDS or b_name not in UV_ISLANDS:
            raise ValueError(f"Unknown panel name in --swap '{spec}'.")
        ax1, ay1, ax2, ay2 = UV_ISLANDS[a_name]
        bx1, by1, bx2, by2 = UV_ISLANDS[b_name]
        if (ax2 - ax1, ay2 - ay1) != (bx2 - bx1, by2 - by1):
            raise ValueError(f"Cannot swap panels of different sizes: {a_name} vs {b_name}.")
        tmp = arr[ay1:ay2, ax1:ax2].copy()
        arr[ay1:ay2, ax1:ax2] = arr[by1:by2, bx1:bx2]
        arr[by1:by2, bx1:bx2] = tmp

    for p_name in flips:
        if p_name not in UV_ISLANDS:
            raise ValueError(f"Unknown panel name in --flip-h '{p_name}'.")
        x1, y1, x2, y2 = UV_ISLANDS[p_name]
        arr[y1:y2, x1:x2] = arr[y1:y2, x1:x2][:, ::-1]

    for spec in shifts:
        parts = spec.split(":")
        if len(parts) != 3:
            raise ValueError(f"Invalid --shift-panel '{spec}'. Expected 'panel:dx:dy'.")
        p_name, dx_s, dy_s = parts
        if p_name not in UV_ISLANDS:
            raise ValueError(f"Unknown panel name in --shift-panel '{spec}'.")
        dx, dy = int(dx_s), int(dy_s)
        x1, y1, x2, y2 = UV_ISLANDS[p_name]
        panel = arr[y1:y2, x1:x2].copy()
        h, w = panel.shape[:2]
        out = np.zeros_like(panel)
        sx1, sy1 = max(0, -dx), max(0, -dy)
        sx2, sy2 = min(w, w - dx), min(h, h - dy)
        dx1, dy1 = max(0, dx), max(0, dy)
        if sx2 > sx1 and sy2 > sy1:
            out[dy1 : dy1 + (sy2 - sy1), dx1 : dx1 + (sx2 - sx1)] = panel[sy1:sy2, sx1:sx2]
        arr[y1:y2, x1:x2] = out


def chroma_key_and_despill(
    arr: np.ndarray,
    uv_mask: np.ndarray,
    key_rgb: Tuple[int, int, int],
    tolerance: float,
    despill_radius: int,
) -> Tuple[int, int]:
    """Key out target chroma color to true alpha=0 with hue safeguard and anti-fringe cleanup."""
    tr, tg, tb = [float(c) for c in key_rgb]
    target_arr = np.array([[[tr, tg, tb]]], dtype=np.float32)
    th_arr, ts_arr, _ = rgb_to_hsv_arrays(target_arr)
    target_h = float(th_arr[0, 0])
    target_s = float(ts_arr[0, 0])

    rgb_f = arr[..., :3].astype(np.float32)
    alpha = arr[..., 3]
    dist = np.sqrt(
        (rgb_f[..., 0] - tr) ** 2
        + (rgb_f[..., 1] - tg) ** 2
        + (rgb_f[..., 2] - tb) ** 2
    )

    is_magenta = (tr > 200 and tb > 200 and tg < 80)
    is_green = (tg > 200 and tr < 80 and tb < 80)
    is_blue = (tb > 200 and tr < 80 and tg < 80)

    h, s, _ = rgb_to_hsv_arrays(rgb_f)
    if target_s >= 0.15:
        hue_match = (s > 0.35) & (circular_hue_diff(h, target_h) <= 35.0)
        key_mask = uv_mask & (alpha > 0) & (((dist <= tolerance) & hue_match) | (dist <= tolerance * 0.5))
        # Also catch JPEG-darkened/compressed chroma slivers (e.g. neck dip at y=74..78 right below torso_top gutter)
        if is_magenta:
            r16, g16, b16 = arr[..., 0].astype(np.int16), arr[..., 1].astype(np.int16), arr[..., 2].astype(np.int16)
            compressed_key = uv_mask & (alpha > 0) & (s > 0.32) & (circular_hue_diff(h, 300.0) <= 38.0) & ((np.minimum(r16, b16) - g16) >= 24)
            key_mask |= compressed_key
        elif is_green:
            r16, g16, b16 = arr[..., 0].astype(np.int16), arr[..., 1].astype(np.int16), arr[..., 2].astype(np.int16)
            compressed_key = uv_mask & (alpha > 0) & (s > 0.32) & (circular_hue_diff(h, 120.0) <= 38.0) & ((g16 - np.maximum(r16, b16)) >= 24)
            key_mask |= compressed_key
    else:
        hue_match = np.ones_like(uv_mask, dtype=bool)
        key_mask = uv_mask & (alpha > 0) & (dist <= tolerance)

    keyed_count = int(key_mask.sum())
    arr[key_mask] = [0, 0, 0, 0]

    cleaned_count = 0

    # 3-pass neighbor cleanup (also bridging the 2px torso_top<->torso_front neck gutter)
    if keyed_count > 0 and (is_magenta or is_green):
        cur_keyed = key_mask.copy()
        # Bridge 2px gutter from torso_top bottom (y=71) to torso_front top (y=74) so neck dip fringe is always treated as adjacent
        top_neck_cols = cur_keyed[71, 231:359]
        if np.any(top_neck_cols):
            cur_keyed[72:74, 231:359] |= top_neck_cols[None, :]
        for _ in range(3):
            nb = dilate_mask(cur_keyed, 1) & ~cur_keyed & uv_mask & (arr[..., 3] > 0)
            r16 = arr[..., 0].astype(np.int16)
            g16 = arr[..., 1].astype(np.int16)
            b16 = arr[..., 2].astype(np.int16)
            if is_magenta:
                dark_fringe = nb & ((r16 - g16) > 10) & ((b16 - g16) > 10)
            else:
                dark_fringe = nb & ((g16 - r16) > 10) & ((g16 - b16) > 10)
            if not np.any(dark_fringe):
                break
            arr[dark_fringe] = [0, 0, 0, 0]
            cur_keyed |= dark_fringe
            cleaned_count += int(dark_fringe.sum())
        key_mask = cur_keyed & uv_mask

    if despill_radius > 0 and keyed_count > 0:
        dilated = dilate_mask(key_mask, despill_radius)
        ring = dilated & ~key_mask & uv_mask & (arr[..., 3] > 0)

        heavy_fringe = ring & (dist <= tolerance * 1.65) & hue_match
        if np.any(heavy_fringe):
            d_vals = dist[heavy_fringe]
            lo = tolerance * 0.9
            hi = tolerance * 1.65
            factor = np.clip((d_vals - lo) / max(1e-5, hi - lo), 0.0, 1.0)
            new_alpha = np.round(arr[..., 3][heavy_fringe].astype(np.float32) * factor).astype(np.uint8)
            new_alpha[new_alpha < 24] = 0
            arr[..., 3][heavy_fringe] = new_alpha
            zeroed = arr[..., 3] == 0
            arr[heavy_fringe & zeroed] = [0, 0, 0, 0]
            cleaned_count += int(heavy_fringe.sum())

        survive_ring = ring & (arr[..., 3] > 0)
        if np.any(survive_ring):
            clean_ref = uv_mask & (arr[..., 3] > 180) & ~ring
            clean_rgb = arr[..., :3].astype(np.float32)
            pad_rgb = np.pad(clean_rgb * clean_ref[..., None], ((1, 1), (1, 1), (0, 0)), mode="constant")
            pad_cnt = np.pad(clean_ref.astype(np.float32), ((1, 1), (1, 1)), mode="constant")
            sum_rgb = np.zeros_like(clean_rgb)
            sum_cnt = np.zeros(clean_ref.shape, dtype=np.float32)
            H, W = clean_ref.shape
            for dy in range(3):
                for dx in range(3):
                    if dy == 1 and dx == 1:
                        continue
                    sum_rgb += pad_rgb[dy : dy + H, dx : dx + W]
                    sum_cnt += pad_cnt[dy : dy + H, dx : dx + W]
            has_nb = sum_cnt > 0
            avg_rgb = np.zeros_like(clean_rgb)
            avg_rgb[has_nb] = sum_rgb[has_nb] / sum_cnt[has_nb, None]

            despilled = clean_rgb.copy()
            r, g, b = despilled[..., 0], despilled[..., 1], despilled[..., 2]
            spill_mask = np.zeros_like(survive_ring)

            if is_magenta:
                m = survive_ring & (np.minimum(r, b) > g)
                if np.any(m):
                    cap = g[m] + 0.25 * (np.maximum(r[m], b[m]) - g[m])
                    despilled[..., 0][m] = np.minimum(r[m], cap)
                    despilled[..., 2][m] = np.minimum(b[m], cap)
                    spill_mask |= m
            elif is_green:
                m = survive_ring & (g > np.maximum(r, b))
                if np.any(m):
                    cap = np.maximum(r[m], b[m])
                    despilled[..., 1][m] = np.minimum(g[m], cap)
                    spill_mask |= m
            elif is_blue:
                m = survive_ring & (b > np.maximum(r, g))
                if np.any(m):
                    cap = np.maximum(r[m], g[m])
                    despilled[..., 2][m] = np.minimum(b[m], cap)
                    spill_mask |= m
            else:
                spill_mask |= survive_ring & hue_match & (dist <= tolerance * 2.1)

            blend_mask = spill_mask & has_nb
            if np.any(blend_mask):
                despilled[blend_mask] = 0.5 * despilled[blend_mask] + 0.5 * avg_rgb[blend_mask]

            if np.any(spill_mask):
                arr[..., :3][spill_mask] = np.clip(np.round(despilled[spill_mask]), 0, 255).astype(np.uint8)
                cleaned_count += int(spill_mask.sum())

        # Strict final neutral-despill guarantee within 2px of keyed cutouts so zero purple/green halo survives
        if is_magenta or is_green:
            edge2 = dilate_mask(key_mask, 2) & ~key_mask & uv_mask & (arr[..., 3] > 0)
            if np.any(edge2):
                r16 = arr[..., 0].astype(np.int16)
                g16 = arr[..., 1].astype(np.int16)
                b16 = arr[..., 2].astype(np.int16)
                if is_magenta:
                    rem = edge2 & (np.minimum(r16, b16) > (g16 + 4))
                    if np.any(rem):
                        cap = np.clip(g16[rem] + 2, 0, 255).astype(np.uint8)
                        arr[..., 0][rem] = np.minimum(arr[..., 0][rem], cap)
                        arr[..., 2][rem] = np.minimum(arr[..., 2][rem], cap)
                        cleaned_count += int(rem.sum())
                elif is_green:
                    rem = edge2 & (g16 > (np.maximum(r16, b16) + 4))
                    if np.any(rem):
                        cap = np.clip(np.maximum(r16[rem], b16[rem]) + 2, 0, 255).astype(np.uint8)
                        arr[..., 1][rem] = np.minimum(arr[..., 1][rem], cap)
                        cleaned_count += int(rem.sum())

    return keyed_count, cleaned_count


def apply_neck_cutout(arr: np.ndarray) -> None:
    """Cut a smooth oval/U-shaped neck hole across Torso Top and upper center of Torso Front."""
    yy, xx = np.ogrid[:CANVAS_HEIGHT, :CANVAS_WIDTH]

    top_ellipse = ((xx - 295.0) / 18.0) ** 2 + ((yy - 56.0) / 28.0) ** 2 <= 1.0
    tx1, ty1, tx2, ty2 = UV_ISLANDS["torso_top"]
    top_bounds = (xx >= tx1) & (xx < tx2) & (yy >= ty1) & (yy < ty2)
    arr[top_ellipse & top_bounds] = [0, 0, 0, 0]

    front_dip = ((xx - 295.0) / 16.0) ** 2 + ((yy - 73.0) / 7.5) ** 2 <= 1.0
    fx1, fy1, fx2, fy2 = UV_ISLANDS["torso_front"]
    front_bounds = (xx >= fx1) & (xx < fx2) & (yy >= fy1) & (yy < 81)
    arr[front_dip & front_bounds] = [0, 0, 0, 0]


def apply_hand_cutout(arr: np.ndarray, height_px: int, r15_limb_end: int, allow_r15_cross: bool) -> None:
    """Cut bare hands strictly below the R15 wrist line on all 8 arm panels and both arm bottoms."""
    if height_px <= 0:
        return
    cut_y = 483 - height_px
    if not allow_r15_cross and cut_y < r15_limb_end:
        max_safe = 483 - r15_limb_end
        raise ValueError(
            f"--cutout-hands {height_px} crosses the R15 wrist joint line (y={r15_limb_end}). "
            f"Maximum safe value is {max_safe}px (use --allow-r15-cross to override)."
        )
    for name in ALL_LIMB_WRAP_PANELS:
        x1, _y1, x2, y2 = UV_ISLANDS[name]
        arr[cut_y:y2, x1:x2] = [0, 0, 0, 0]
    for name in LIMB_BOTTOM_PANELS:
        x1, y1, x2, y2 = UV_ISLANDS[name]
        arr[y1:y2, x1:x2] = [0, 0, 0, 0]


def clean_shirt_hands_auto(arr: np.ndarray) -> int:
    """Remove any dark bottom-edge residue below the transparent wrist gap across all 8 arm panels + arm bottoms."""
    removed = 0
    # Find the consensus top-most transparent hand row across all 8 arm wrap panels (searching y=446..483).
    gap_rows: List[int] = []
    for name in ALL_LIMB_WRAP_PANELS:
        x1, _y1, x2, y2 = UV_ISLANDS[name]
        sub_a = arr[446:y2, x1:x2, 3]
        # A row where >= 80% of pixels are already transparent marks the bare-hand cutout zone.
        trans_ratio = (sub_a == 0).mean(axis=1)
        hits = np.where(trans_ratio >= 0.80)[0]
        if len(hits) > 0:
            gap_rows.append(446 + int(hits[0]))

    if gap_rows:
        cut_y = int(round(float(np.median(gap_rows))))
        for name in ALL_LIMB_WRAP_PANELS:
            x1, _y1, x2, y2 = UV_ISLANDS[name]
            # Also drop any tinted/semi-transparent bottom fringe on row cut_y - 1 if it leans purple/dark shadow
            removed += int((arr[cut_y:y2, x1:x2, 3] > 0).sum())
            arr[cut_y:y2, x1:x2] = [0, 0, 0, 0]
            if cut_y - 1 >= 446:
                r = arr[cut_y - 1, x1:x2]
                purple = (r[:, 3] > 0) & (
                    ((r[:, 0].astype(np.int16) - r[:, 1].astype(np.int16)) > 10)
                    & ((r[:, 2].astype(np.int16) - r[:, 1].astype(np.int16)) > 10)
                )
                removed += int(purple.sum())
                r[purple] = [0, 0, 0, 0]
                arr[cut_y - 1, x1:x2] = r

    for name in LIMB_BOTTOM_PANELS:
        x1, y1, x2, y2 = UV_ISLANDS[name]
        removed += int((arr[y1:y2, x1:x2, 3] > 0).sum())
        arr[y1:y2, x1:x2] = [0, 0, 0, 0]
    return removed


def panel_alpha0_count(arr: np.ndarray, name: str) -> int:
    x1, y1, x2, y2 = UV_ISLANDS[name]
    return int((arr[y1:y2, x1:x2, 3] == 0).sum())


def run_template_verification(assets_dir: Path) -> Dict[str, object]:
    paths = get_template_paths(assets_dir)
    shirt_uv = verify_uv_islands(paths["shirt_clean"])
    pants_uv = verify_uv_islands(paths["pants_clean"])
    shirt_r15 = extract_r15_lines(paths["shirt_marked"], paths["shirt_clean"])
    pants_r15 = extract_r15_lines(paths["pants_marked"], paths["pants_clean"])
    if shirt_r15 != pants_r15:
        raise ValueError(f"R15 line mismatch between shirt ({shirt_r15}) and pants ({pants_r15}).")
    return {
        "canvas": [CANVAS_WIDTH, CANVAS_HEIGHT],
        "shirt_uv_islands": shirt_uv["count"],
        "shirt_drift_px": shirt_uv["drift_px"],
        "pants_uv_islands": pants_uv["count"],
        "pants_drift_px": pants_uv["drift_px"],
        "r15_lines": shirt_r15,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Post-process generated Roblox Classic 2D clothing into upload-ready 585x559 RGBA PNGs."
    )
    parser.add_argument("--input", type=Path, help="Input raw image path.")
    parser.add_argument("--output", type=Path, help="Output processed PNG path (shirt.png or pants.png).")
    parser.add_argument("--assets-dir", type=Path, default=DEFAULT_ASSETS_DIR, help="Path to skill assets/ directory.")
    parser.add_argument("--verify-templates", action="store_true", help="Verify clean templates and R15 marked lines, then exit.")
    parser.add_argument("--crop-1024", action="store_true", help="Pure 1:1 lossless 585x559 crop from a 1024x1024 padded template render (zero resizing if scale matches; auto-pack fallback otherwise).")
    parser.add_argument("--auto-pack", action="store_true", help="Detect and pack each of the 18 UV islands individually from a 1:1 raw image.")
    parser.add_argument("--clean-shirt-hands", action="store_true", help="Snap bare-hand cutouts evenly across all 8 arm panels and clear arm bottoms to exact alpha=0.")
    parser.add_argument("--chroma-key", type=str, default="#FF00FF", help="Chroma-key hex color to remove (default #FF00FF, or 'none').")
    parser.add_argument("--chroma-tolerance", type=float, default=60.0, help="RGB distance tolerance for chroma key (default 60.0).")
    parser.add_argument("--alpha-threshold", type=int, default=0, help="Zero out sparse near-transparent pixels with alpha < N (recommended 16 for native Nano Banana 3 transparent PNGs).")
    parser.add_argument("--despill-radius", type=int, default=2, help="Anti-fringe neighbor cleanup radius in px (default 2).")
    parser.add_argument("--snap-max-shift", type=int, default=6, help="Max global drift shift search in px (default 6; 0 disables).")
    parser.add_argument("--cutout-neck", action="store_true", help="Programmatically cut a smooth oval neck hole on Torso Top/Front.")
    parser.add_argument("--cutout-hands", type=int, default=0, help="Programmatically cut bottom N px of arm wrap panels + arm bottoms.")
    parser.add_argument("--allow-r15-cross", action="store_true", help="Allow --cutout-hands to exceed the R15 wrist line.")
    parser.add_argument("--swap", action="append", default=[], help="Swap two same-sized panels ('panelA:panelB'). Repeatable.")
    parser.add_argument("--flip-h", action="append", default=[], help="Horizontally flip a named UV panel. Repeatable.")
    parser.add_argument("--shift-panel", action="append", default=[], help="Shift pixels inside a panel ('panel:dx:dy'). Repeatable.")
    args = parser.parse_args()

    verify_report = run_template_verification(args.assets_dir)
    if args.verify_templates:
        print(json.dumps(verify_report, indent=2))
        return 0

    if not args.input or not args.output:
        parser.error("--input and --output are required unless --verify-templates is specified.")

    r15 = verify_report["r15_lines"]
    assert isinstance(r15, dict)
    uv_mask = build_uv_mask()
    did_auto_pack = False
    crop_info: Optional[Dict[str, object]] = None

    with Image.open(args.input) as raw_img:
        original_size = raw_img.size
        if args.crop_1024 and raw_img.size != CANVAS_SIZE:
            arr, crop_info = crop_1024_native(raw_img)
            did_auto_pack = True
        elif args.auto_pack and raw_img.size != CANVAS_SIZE:
            arr, did_auto_pack = auto_pack_raw_panels(raw_img)
        else:
            img = raw_img.convert("RGBA")
            if img.size != CANVAS_SIZE:
                img = img.resize(CANVAS_SIZE, Image.Resampling.BICUBIC)
            arr = np.array(img, dtype=np.uint8)

    effective_snap = 0 if did_auto_pack else args.snap_max_shift
    arr, drift_shift = snap_global_drift(arr, max_shift=effective_snap)
    apply_panel_edits(arr, args.swap, args.flip_h, args.shift_panel)

    arr[~uv_mask] = [0, 0, 0, 0]

    keyed_count = 0
    cleaned_count = 0
    key_rgb = parse_hex_color(args.chroma_key)
    if key_rgb is not None:
        keyed_count, cleaned_count = chroma_key_and_despill(
            arr=arr,
            uv_mask=uv_mask,
            key_rgb=key_rgb,
            tolerance=args.chroma_tolerance,
            despill_radius=args.despill_radius,
        )

    if args.alpha_threshold > 0:
        sparse = uv_mask & (arr[..., 3] > 0) & (arr[..., 3] < args.alpha_threshold)
        arr[sparse] = [0, 0, 0, 0]

    if args.cutout_neck:
        apply_neck_cutout(arr)
    if args.cutout_hands > 0:
        apply_hand_cutout(
            arr,
            height_px=args.cutout_hands,
            r15_limb_end=int(r15["limb_end"]),
            allow_r15_cross=args.allow_r15_cross,
        )
    hands_auto_cleaned = clean_shirt_hands_auto(arr) if args.clean_shirt_hands else 0

    arr[~uv_mask] = [0, 0, 0, 0]

    out_img = Image.fromarray(arr, mode="RGBA")
    assert out_img.size == CANVAS_SIZE, f"Output size assertion failed: {out_img.size}"
    assert out_img.mode == "RGBA", f"Output mode assertion failed: {out_img.mode}"
    assert np.all(arr[~uv_mask] == 0), "Non-UV pixel transparency assertion failed."

    args.output.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(args.output, format="PNG")

    summary = {
        "input": str(args.input),
        "input_size": list(original_size),
        "auto_packed": did_auto_pack,
        "crop_info": crop_info,
        "output": str(args.output),
        "output_size": list(out_img.size),
        "output_mode": out_img.mode,
        "drift_shift_px": list(drift_shift),
        "chroma_key": args.chroma_key,
        "chroma_pixels_keyed": keyed_count,
        "fringe_pixels_cleaned": cleaned_count,
        "hands_auto_cleaned_px": hands_auto_cleaned,
        "outside_uv_nonzero": int((arr[~uv_mask] != 0).sum()),
        "r15_lines": r15,
        "transparent_px": {
            "torso_top": panel_alpha0_count(arr, "torso_top"),
            "torso_front": panel_alpha0_count(arr, "torso_front"),
            "right_limb_front": panel_alpha0_count(arr, "right_limb_front"),
            "left_limb_front": panel_alpha0_count(arr, "left_limb_front"),
            "right_limb_bottom": panel_alpha0_count(arr, "right_limb_bottom"),
            "left_limb_bottom": panel_alpha0_count(arr, "left_limb_bottom"),
        },
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
