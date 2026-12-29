"""Direct Nano Banana 3 (`gemini-nano-banana-3`) generator for Roblox Classic 2D clothing via Gemini API.

Uses v1beta native lossless RGBA PNG (`background="transparent"`, `mime_type="image/png"`) so NO magenta
chroma-keying or lossy JPEG compression is needed, plus exact 1:1 1024x1024 centered cropping (zero resizing)
and a Hard-Mask Torso-to-Leg Seam Bridge so pants pinstripes and jacket tails align pixel-for-pixel with the shirt.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from uv_spec import (  # noqa: E402
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    DEFAULT_ASSETS_DIR,
    UV_ISLANDS,
)

OX_1024 = (1024 - CANVAS_WIDTH) // 2   # 219
OY_1024 = (1024 - CANVAS_HEIGHT) // 2  # 232

STYLE_PROMPTS: Dict[str, str] = {
    "S1": (
        "S1 Heritage Pixel-Tailored: authentic Classic Roblox grainy matte woven fabric, "
        "crisp 1px tonal pixel stitching, tactile wool/tweed micro-grain, zero glossy plastic sheen."
    ),
    "S2": (
        "S2 Clean Boutique Vector-Matte: ultra-clean flat matte Roblox tailoring, sharp thin seam lines, "
        "minimal noise, crisp smooth matte tonal blocks."
    ),
    "S3": (
        "S3 Vintage Painterly / Soft Gouache: rich hand-painted matte cloth folds, warm illustrated "
        "gouache brushstrokes, soft artistic tonal shading."
    ),
    "S4": (
        "S4 Heavy Grain / Rugged Tactile: high-contrast coarse woven canvas/wool texture, pronounced "
        "tactile grain and bold rugged stitching, strictly matte."
    ),
    "S5": (
        "S5 Crisp 16-Bit Retro Pixel Art: deliberate pixel-art clusters, limited crisp color ramps, "
        "checkerboard dithering in shadows, sharp dark pixel outlines."
    ),
    "S6": (
        "S6 Cel-Shaded / Stylized Anime: confident clean dark ink linework, crisp 2-tone hard-edged "
        "cel shadows, bold graphic silhouettes."
    ),
    "S7": (
        "S7 Fine Matte Micro-Weave: ultra-fine tailored wool twill micro-weave with natural cloth drape, "
        "strictly matte with zero glossy specular glare."
    ),
    "S8": (
        "S8 Classic Blox Minimalist: iconic clean flat old-school Roblox aesthetic, bold simple geometric "
        "shapes, minimal crisp shading."
    ),
}

PIXEL_MODE_PROMPTS: Dict[str, str] = {
    "M0": "M0 Smooth Matte (0% pixelation): smooth clean anti-aliased edges and continuous matte shading.",
    "M1": (
        "M1 Selective Hybrid: crisp 1-2px pixel stair-stepping along diagonal lapels, ties, pocket flaps, "
        "and buttons plus tactile fabric grain, while keeping horizontal/vertical hardware (belt buckle, "
        "collar shadow, straight shirt cuffs) clean and smooth."
    ),
    "M2": "M2 Uniform Fine 1px: consistent native 128x128 1px Roblox pixel grid and micro-grain uniformly across every element.",
    "M3": "M3 Exaggerated Chunky Pixel: bold ~2px pixel clusters and quantized color ramps across fabric and hardware.",
}


def load_env_file() -> None:
    """Load GEMINI_API_KEY from workspace .env without printing or logging secrets."""
    candidates = [
        Path.cwd() / ".env",
        SKILL_DIR.parent.parent.parent / ".env",
    ]
    try:
        from dotenv import load_dotenv

        for env_path in candidates:
            if env_path.exists():
                load_dotenv(env_path, override=False)
                return
    except ImportError:
        for env_path in candidates:
            if env_path.exists():
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k and k not in os.environ:
                        os.environ[k] = v
                return


def encode_png_b64(path: Path) -> Tuple[str, str]:
    ext = path.suffix.lower()
    mime = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"
    return base64.b64encode(path.read_bytes()).decode("ascii"), mime


def build_uv_hard_mask_1024(
    editable_islands: List[str],
    out_path: Path,
    locked_top_rows: Optional[Dict[str, int]] = None,
) -> Path:
    """Create a 1024x1024 lossless PNG hard mask (white=edit, black=preserve) aligned to the 1:1 crop frame."""
    mask = Image.new("RGB", (1024, 1024), (0, 0, 0))
    draw = ImageDraw.Draw(mask)
    locked_top_rows = locked_top_rows or {}
    for name in editable_islands:
        x1, y1, x2, y2 = UV_ISLANDS[name]
        lock_h = locked_top_rows.get(name, 0)
        ey1 = y1 + lock_h
        if ey1 < y2:
            draw.rectangle(
                [OX_1024 + x1, OY_1024 + ey1, OX_1024 + x2 - 1, OY_1024 + y2 - 1],
                fill=(255, 255, 255),
            )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mask.save(out_path, format="PNG")
    return out_path


def build_pants_seam_bridge(
    shirt_png: Path,
    assets_dir: Path,
    base_out: Path,
    mask_out: Path,
    seam_rows: int = 3,
) -> Tuple[Path, Path]:
    """Build a 1024x1024 pants base image + hard mask with exact Torso-to-Leg seam pixels locked in place.

    - Copies all 6 processed Torso panels from `shirt.png` directly onto the 1024x1024 base canvas (locked black in mask).
    - Stamps the exact bottom `seam_rows` pixels of each Torso panel onto the top `seam_rows` pixels of the matching
      R6/R15 Leg wrap panels (locked black in mask!) so every pinstripe and open jacket split continues with 0px jump:
        Torso Front left 64px  -> Right Leg Front top
        Torso Front right 64px -> Left Leg Front top
        Torso Right 64px       -> Right Leg Outer top
        Torso Left 64px        -> Left Leg Outer top
        Torso Back left 64px   -> Left Leg Back top
        Torso Back right 64px  -> Right Leg Back top
    - Leaves the rest of the 12 leg islands filled with the clean template blocks and white (editable) in the hard mask.
    """
    shirt = Image.open(shirt_png).convert("RGBA")
    if shirt.size != (CANVAS_WIDTH, CANVAS_HEIGHT):
        raise ValueError(f"shirt_png must be {CANVAS_WIDTH}x{CANVAS_HEIGHT}, got {shirt.size}")

    # Start with a transparent 1024x1024 RGBA base (outside UV is true alpha=0!)
    base = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    clean_pants = Image.open(assets_dir / "template_pants_clean.png").convert("RGBA")

    # 1. Paste all 6 torso panels from shirt.png verbatim (locked in hard mask)
    torso_names = [
        "torso_top",
        "torso_right",
        "torso_front",
        "torso_left",
        "torso_back",
        "torso_bottom",
    ]
    for name in torso_names:
        x1, y1, x2, y2 = UV_ISLANDS[name]
        crop = shirt.crop((x1, y1, x2, y2))
        base.paste(crop, (OX_1024 + x1, OY_1024 + y1))

    # 2. Paste clean color blocks for all 12 leg islands as spatial guides
    leg_names = [n for n in UV_ISLANDS if n not in torso_names]
    for name in leg_names:
        x1, y1, x2, y2 = UV_ISLANDS[name]
        crop = clean_pants.crop((x1, y1, x2, y2))
        base.paste(crop, (OX_1024 + x1, OY_1024 + y1))

    # 3. Stamp exact Torso bottom `seam_rows` pixels onto the top `seam_rows` of the 6 matching Leg wrap panels!
    s = max(2, min(12, seam_rows))
    seam_transfers = [
        # (src_box_in_585x559, dst_island_name)
        ((231, 202 - s, 295, 202), "right_limb_front"),  # Torso Front left half  -> Right Leg Front
        ((295, 202 - s, 359, 202), "left_limb_front"),   # Torso Front right half -> Left Leg Front
        ((165, 202 - s, 229, 202), "right_limb_outer"),  # Torso Right            -> Right Leg Outer
        ((361, 202 - s, 425, 202), "left_limb_outer"),   # Torso Left             -> Left Leg Outer
        ((427, 202 - s, 491, 202), "left_limb_back"),    # Torso Back left half   -> Left Leg Back
        ((491, 202 - s, 555, 202), "right_limb_back"),   # Torso Back right half  -> Right Leg Back
    ]
    locked_top_rows: Dict[str, int] = {}
    for src_box, dst_name in seam_transfers:
        dx1, dy1, _dx2, _dy2 = UV_ISLANDS[dst_name]
        strip = shirt.crop(src_box)
        base.paste(strip, (OX_1024 + dx1, OY_1024 + dy1))
        locked_top_rows[dst_name] = s

    base_out.parent.mkdir(parents=True, exist_ok=True)
    base.save(base_out, format="PNG")

    # Hard mask: white ONLY on editable leg regions (all 6 torso panels + stamped top-6px seam strips are black/preserved)
    build_uv_hard_mask_1024(leg_names, mask_out, locked_top_rows=locked_top_rows)
    return base_out, mask_out


def build_shirt_transparent_base(assets_dir: Path, base_out: Path, mask_out: Path) -> Tuple[Path, Path]:
    """Build a 1024x1024 transparent RGBA shirt base (18 UV blocks centered at 1:1) + matching hard mask."""
    clean_shirt = Image.open(assets_dir / "template_shirt_clean.png").convert("RGBA")
    base = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    for name, (x1, y1, x2, y2) in UV_ISLANDS.items():
        base.paste(clean_shirt.crop((x1, y1, x2, y2)), (OX_1024 + x1, OY_1024 + y1))
    base_out.parent.mkdir(parents=True, exist_ok=True)
    base.save(base_out, format="PNG")
    build_uv_hard_mask_1024(list(UV_ISLANDS.keys()), mask_out)
    return base_out, mask_out


def build_shirt_prompt(description: str, style_id: str, pixel_mode: str) -> str:
    return (
        "Edit ONLY the white-masked 18 rectangular UV islands of the base Roblox Classic Shirt template "
        "in-place at exact 1:1 pixel scale (keeping every pixel outside the 18 UV islands 100% transparent). "
        "Produce a flat 2D orthographic Roblox Classic Shirt UV texture map with TRUE ALPHA TRANSPARENCY "
        "for all empty/bare-skin zones (DO NOT draw magenta/purple chroma-key, DO NOT draw checkerboard patterns, "
        "DO NOT draw solid white in empty skin holes — leave bare skin areas genuinely transparent alpha=0!).\n\n"
        f"STYLE: {STYLE_PROMPTS[style_id]}\n"
        f"PIXELIZATION: {PIXEL_MODE_PROMPTS[pixel_mode]}\n"
        f"OUTFIT DESIGN: {description}\n\n"
        "STRICT UV & TAILORING RULES:\n"
        "- ZERO 3D render, ZERO perspective, ZERO text, ZERO labels, ZERO dotted lines, ZERO zooming/rescaling.\n"
        "- Torso TOP: shoulders & collar wrapping around a clean transparent oval neck cutout dipping slightly into Torso FRONT.\n"
        "- Torso FRONT: breast pocket/pocket square on viewer's right (avatar's left); jacket buttons on viewer's left; "
        "hip pockets aligned horizontally across Torso Right & Left side borders.\n"
        "- Torso BACK: COMPLETELY CLEAN top edge — NO curved U-shaped collar or neckline arc on the top of Torso Back; "
        "run fabric/stripes uninterrupted to the top border.\n"
        "- Right Arm (lower-left: Inner, Back, Outer, Front) & Left Arm (lower-right, MIRRORED: Front, Outer, Back, Inner): "
        "place sleeve cuff buttons near the Back-facing edge of BOTH Outer panels (left edge of Right Arm Outer, right edge of Left Arm Outer); "
        "align shirt cuffs horizontally across all 8 arm wrap panels; leave the bottom ~14-18px bare-hand zone AND both Arm Bottom squares "
        "100% genuinely transparent (alpha=0) with crisp razor-straight bottom cuff edges."
    )


def build_pants_prompt(description: str, style_id: str, pixel_mode: str) -> str:
    return (
        "Edit ONLY the white-masked leg regions of the base Roblox Classic Pants template in-place at exact 1:1 pixel scale. "
        "All 6 torso panels AND the top 3px seam strips on the 6 leg wrap panels are ALREADY LOCKED from the matching shirt — "
        "continue EVERY SINGLE pinstripe, fabric weave, color, and open jacket front split seamlessly downward from those exact "
        "locked top seam pixels with 0px misalignment! Keep every pixel outside the 18 UV islands 100% transparent.\n\n"
        f"STYLE: {STYLE_PROMPTS[style_id]}\n"
        f"PIXELIZATION: {PIXEL_MODE_PROMPTS[pixel_mode]}\n"
        f"OUTFIT DESIGN: {description}\n\n"
        "STRICT UV & SHOE RULES:\n"
        "- ZERO 3D render, ZERO perspective, ZERO text, ZERO labels, ZERO dotted lines, ZERO zooming/rescaling.\n"
        "- Continue open jacket tails cleanly across Leg Tops and the upper ~22% of Leg Back, Outer, and Front panels, "
        "curving upward smoothly toward the inner-front edges (right edge of Right Leg Front, left edge of Left Leg Front) "
        "to reveal matching trousers below.\n"
        "- SHOES (bottom ~12-16px of all 8 leg wrap panels): strictly FLAT, MATTE, LOW-PROFILE, subtly pixelated Classic Roblox shoes "
        "tucked under a gently arched trouser cuff hem, drawn with subtle 1px dark-on-dark pixel seams ONLY — STRICTLY NO glossy 3D leather "
        "sheen, NO white specular toe highlights, NO tall photorealistic Oxfords. Matching flat matte dark pixel soles on both Leg Bottom squares."
    )


def call_nano_banana_direct(
    base_image: Path,
    mask_image: Path,
    extra_refs: List[Path],
    prompt: str,
    out_raw_png: Path,
    thinking_level: str = "high",
    image_size: str = "1K",
) -> Path:
    """Call `gemini-nano-banana-3` directly via `google-genai` v1beta with lossless transparent PNG + hard mask."""
    from google import genai

    if not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError(
            "GEMINI_API_KEY not found in environment or .env file. "
            "Add GEMINI_API_KEY=your_key to a local .env file (gitignored) and retry."
        )

    client = genai.Client(http_options={"api_version": "v1beta", "timeout": 300_000})

    base_b64, base_mime = encode_png_b64(base_image)
    mask_b64, mask_mime = encode_png_b64(mask_image)

    contents: List[Dict[str, object]] = [
        {
            "type": "image",
            "mime_type": base_mime,
            "data": base_b64,
            "annotations": [{"type": "image_metadata", "reference_type": "base_image"}],
        },
        {
            "type": "image",
            "mime_type": mask_mime,
            "data": mask_b64,
            "annotations": [{"type": "image_metadata", "reference_type": "mask"}],
        },
    ]
    for ref in extra_refs:
        rb64, rmime = encode_png_b64(ref)
        contents.append({"type": "image", "mime_type": rmime, "data": rb64})
    contents.append({"type": "text", "text": prompt})

    interaction = client.interactions.create(
        model="gemini-nano-banana-3",
        input=contents,
        response_modalities=["text", "image"],
        generation_config={"thinking_level": thinking_level},
        response_format={
            "type": "image",
            "background": "transparent",
            "mime_type": "image/png",
            "aspect_ratio": "1:1",
            "image_size": image_size,
        },
    )

    if not interaction.output_image or not interaction.output_image.data:
        raise RuntimeError(
            f"Nano Banana 3 did not return an image. Status={interaction.status}, text={interaction.output_text}"
        )

    out_raw_png.parent.mkdir(parents=True, exist_ok=True)
    out_raw_png.write_bytes(base64.b64decode(interaction.output_image.data))
    return out_raw_png


def post_process_direct(raw_png: Path, final_png: Path, is_shirt: bool) -> None:
    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "process_template.py"),
        "--input",
        str(raw_png),
        "--output",
        str(final_png),
        "--crop-1024",
        "--chroma-key",
        "none",
        "--alpha-threshold",
        "16",
    ]
    if is_shirt:
        cmd.append("--clean-shirt-hands")
    subprocess.run(cmd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate upload-ready 585x559 Roblox Classic 2D clothing directly via Nano Banana 3 (native transparent PNG + hard-mask seam bridge)."
    )
    parser.add_argument("--mode", choices=["shirt", "pants", "full"], default="full", help="What to generate.")
    parser.add_argument("--ref", type=Path, required=True, help="Outfit reference photo path.")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output folder (saves *_raw.png and final 585x559 *.png).")
    parser.add_argument("--description", type=str, required=True, help="Detailed outfit design description.")
    parser.add_argument("--style", choices=list(STYLE_PROMPTS.keys()), default="S1", help="Lookbook style preset (default S1).")
    parser.add_argument("--pixel-mode", choices=list(PIXEL_MODE_PROMPTS.keys()), default="M1", help="Lookbook pixelization mode (default M1).")
    parser.add_argument("--style-ref", type=Path, default=None, help="Optional extra style reference image.")
    parser.add_argument("--shirt-png", type=Path, default=None, help="Existing 585x559 shirt.png (required when --mode pants).")
    parser.add_argument("--assets-dir", type=Path, default=DEFAULT_ASSETS_DIR, help="Path to skill assets/ directory.")
    parser.add_argument("--thinking-level", choices=["minimal", "medium", "high"], default="high", help="Nano Banana 3 thinking level (default high).")
    parser.add_argument("--seam-rows", type=int, default=3, help="Locked Torso->Leg top seam bridge height in px (default 3).")
    parser.add_argument("--dry-run", action="store_true", help="Build base images, hard masks, and prompts locally without calling the Gemini API.")
    args = parser.parse_args()

    load_env_file()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = args.out_dir / "_direct_guides"
    work_dir.mkdir(parents=True, exist_ok=True)

    report: Dict[str, object] = {
        "mode": args.mode,
        "style": args.style,
        "pixel_mode": args.pixel_mode,
        "dry_run": args.dry_run,
        "has_api_key": bool(os.environ.get("GEMINI_API_KEY")),
    }

    shirt_final = args.shirt_png or (args.out_dir / "shirt.png")

    if args.mode in ("shirt", "full"):
        shirt_base, shirt_mask = build_shirt_transparent_base(
            args.assets_dir, work_dir / "shirt_base_1024.png", work_dir / "shirt_mask_1024.png"
        )
        shirt_prompt = build_shirt_prompt(args.description, args.style, args.pixel_mode)
        extra_refs = [args.ref]
        if args.style_ref:
            extra_refs.append(args.style_ref)
        else:
            ex_shirt = SKILL_DIR / "examples" / "example_shirt.png"
            if ex_shirt.exists():
                extra_refs.append(ex_shirt)
        report["shirt_base"] = str(shirt_base)
        report["shirt_mask"] = str(shirt_mask)
        if not args.dry_run:
            shirt_raw = call_nano_banana_direct(
                base_image=shirt_base,
                mask_image=shirt_mask,
                extra_refs=extra_refs,
                prompt=shirt_prompt,
                out_raw_png=args.out_dir / "shirt_raw.png",
                thinking_level=args.thinking_level,
            )
            post_process_direct(shirt_raw, shirt_final, is_shirt=True)
            report["shirt_raw"] = str(shirt_raw)
            report["shirt_png"] = str(shirt_final)

    if args.mode in ("pants", "full"):
        if not shirt_final.exists():
            if args.dry_run:
                report["pants_seam_bridge_note"] = f"Skipped seam bridge in dry-run because {shirt_final} does not exist yet."
            else:
                raise FileNotFoundError(f"shirt.png not found at {shirt_final}; required to build pants seam bridge.")
        else:
            pants_base, pants_mask = build_pants_seam_bridge(
                shirt_png=shirt_final,
                assets_dir=args.assets_dir,
                base_out=work_dir / "pants_seam_bridge_1024.png",
                mask_out=work_dir / "pants_mask_1024.png",
                seam_rows=args.seam_rows,
            )
            pants_prompt = build_pants_prompt(args.description, args.style, args.pixel_mode)
            extra_refs = [args.ref]
            ex_pants = SKILL_DIR / "examples" / "example_pants.png"
            if ex_pants.exists():
                extra_refs.append(ex_pants)
            if args.style_ref:
                extra_refs.append(args.style_ref)
            report["pants_seam_bridge_base"] = str(pants_base)
            report["pants_mask"] = str(pants_mask)
            if not args.dry_run:
                pants_raw = call_nano_banana_direct(
                    base_image=pants_base,
                    mask_image=pants_mask,
                    extra_refs=extra_refs,
                    prompt=pants_prompt,
                    out_raw_png=args.out_dir / "pants_raw.png",
                    thinking_level=args.thinking_level,
                )
                pants_final = args.out_dir / "pants.png"
                post_process_direct(pants_raw, pants_final, is_shirt=False)
                report["pants_raw"] = str(pants_raw)
                report["pants_png"] = str(pants_final)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
