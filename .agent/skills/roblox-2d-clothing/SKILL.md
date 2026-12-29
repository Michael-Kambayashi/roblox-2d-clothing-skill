---
name: roblox-2d-clothing
description: >-
  Design, generate, and post-process 100% upload-ready Roblox Classic 2D Clothing
  (shirt.png and pants.png) at exact 585x559 RGBA resolution with 8-bit alpha
  transparency, R15 joint safety, and accurate UV seam alignment. Use when
  generating or editing Roblox Classic shirts, pants, suits, uniforms, or 2D
  avatar outfits with Nano Banana 3 (image-generator).
---

# Roblox Classic 2D Clothing Generator Skill

This skill packages the exact Roblox Classic 2D clothing templates, UV island specifications, R15 joint-safety extraction, and automatic panel-packing / chroma-key post-processing scripts.

## Skill Directory Layout

```text
.agent/skills/roblox-2d-clothing/
├── SKILL.md
├── assets/
│   ├── template_shirt_1024_crop.png   # PRIMARY for Nano Banana 3 (exact 585x559 1:1 centered inside 1024x1024 -> zero-resize crop!)
│   ├── template_pants_1024_crop.png
│   ├── template_shirt_clean.png       # 585x559 clean color-block UV template (used for Python UV verification)
│   ├── template_pants_clean.png
│   ├── template_shirt_transparent.png # Official template with transparent 18 UV windows
│   ├── template_pants_transparent.png
│   ├── template_shirt_marked.png      # ONLY marked templates go to Python (R15 extraction)
│   └── template_pants_marked.png
├── examples/
│   ├── example_shirt.png              # Reference tailoring & grainy pixel style (585x559 RGBA)
│   ├── example_pants.png
│   └── example_preview.png            # Reference folded render
└── scripts/
    ├── uv_spec.py                     # Shared 18-island UV map & R15 line extractor
    ├── generate_direct.py             # PRIMARY: Direct Gemini API Nano Banana 3 (native transparent PNG + hard-mask Torso->Leg Seam Bridge)
    └── process_template.py            # Pure 1:1 crop (--crop-1024), auto-pack, UV mask, alpha threshold, chroma-key fallback
```

---

## 1. Critical Template & Output Rules

- **PRIMARY WORKFLOW — Direct Gemini API (`scripts/generate_direct.py`, `gemini-nano-banana-3` on `v1beta`):**
  - Calls `gemini-nano-banana-3` directly via `google-genai >= 3.8.0` (`api_version="v1beta"`) with `response_format={"type": "image", "background": "transparent", "mime_type": "image/png", "aspect_ratio": "1:1", "image_size": "1K"}`.
  - **Native lossless 8-bit RGBA PNG transparency:** ZERO `#FF00FF` purple chroma-keying, ZERO pink collar halos, ZERO jagged chroma-key cuff notches, ZERO `.jpg` compression loss, and up to **14 reference images**.
  - **Hard-Mask 1:1 Scale Lock + Torso-to-Leg Seam Bridge:** Uses `image_metadata` hard masks (`reference_type="base_image"` + `"mask"`) locked to exact `1:1` (`585x559` inside `1024x1024`) AND stamps the exact bottom `3px` of `shirt.png`'s Torso panels onto the top `3px` of the corresponding Leg wrap panels (locked black in the hard mask) so pants pinstripes and open jacket splits align **0px seam jump** with the shirt torso!
- **FALLBACK WORKFLOW (When No `GEMINI_API_KEY` Is Configured — AGY Built-in `image-generator`):**
  - Pass `template_shirt_1024_crop.png` / `template_pants_1024_crop.png` to `image-generator` and process with `process_template.py --crop-1024 --chroma-key "#FF00FF" --clean-shirt-hands`.
  - *Why chroma-key is only needed in this fallback:* AGY's built-in `generate_image` wrapper always outputs lossy `image/jpeg` (`.jpg`, RGB only, max 3 reference images) with no alpha channel.
- **NEVER feed `template_*_marked.png` to Nano Banana 3**—it will accidentally bake faint `FRONT`, `L`, `B`, `R`, `F` letters or white dashed lines into the clothing texture.
- **ONLY use `template_*_marked.png` in Python** for extracting exact R15 joint Y-coordinates.
- **Raw Image Delivery Rule:** Save Nano Banana intermediate outputs as `shirt_raw.png` and `pants_raw.png` directly inside `outfits/<name>/` alongside the final upload-ready `585x559` RGBA `shirt.png` and `pants.png` so the user can inspect and reuse them.
- **No In-Agent Preview Rendering:** Do **NOT** render folded R6/R15 preview sheets—the user previews `shirt.png` and `pants.png` externally to conserve tokens.

---

## 2. Canvas & File Specifications

- **Format:** PNG (`RGBA`, 8-bit alpha channel)
- **Exact Dimensions:** `585 x 559` pixels (strict Roblox upload requirement)
- **Non-UV Background:** 100% transparent (`RGBA(0,0,0,0)`) outside the 18 UV islands.
- **Layering Order in Roblox:** Classic Shirts render **on top of** Classic Pants on the Torso. For full outfits (especially suits/coats), duplicate the torso onto `pants.png` as well, and continue long jacket tails/coat hems from the bottom of the Torso onto the upper Legs of `pants.png`.

---

## 3. Exact `585x559` UV Island Bounding Boxes `(x1, y1, x2, y2)`

*(Leave 2px transparent gutters between adjacent islands; `x2`/`y2` are exclusive Python slice bounds. Dynamically verified with 0px drift against `assets/template_shirt_clean.png` and `assets/template_pants_clean.png`.)*

### TORSO (Shared layout for Shirt & Pants)
| Island | Key in `uv_spec.py` | Box `(x1, y1, x2, y2)` | Size |
| :--- | :--- | :--- | :--- |
| Top (UP / Shoulders & Neck) | `torso_top` | `(231, 8, 359, 72)` | `128x64` |
| Right Side (R — Avatar's Right / Viewer's Left) | `torso_right` | `(165, 74, 229, 202)` | `64x128` |
| Front (FRONT — Chest) | `torso_front` | `(231, 74, 359, 202)` | `128x128` |
| Left Side (L — Avatar's Left / Viewer's Right) | `torso_left` | `(361, 74, 425, 202)` | `64x128` |
| Back (BACK) | `torso_back` | `(427, 74, 555, 202)` | `128x128` |
| Bottom (DOWN / Waist-Crotch underside) | `torso_bottom` | `(231, 204, 359, 268)` | `128x64` |

### RIGHT LIMB (Right Arm on Shirt / Right Leg on Pants — Lower-Left section)
*Panel order left-to-right: `Inner (L)` -> `Back (B)` -> `Outer (R)` -> `Front (F)`*

| Island | Key in `uv_spec.py` | Box `(x1, y1, x2, y2)` | Size |
| :--- | :--- | :--- | :--- |
| Top (U) | `right_limb_top` | `(217, 289, 281, 353)` | `64x64` |
| Inner Side (L — Faces Torso / Armpit or Inner Thigh) | `right_limb_inner` | `(19, 355, 83, 483)` | `64x128` |
| Back (B) | `right_limb_back` | `(85, 355, 149, 483)` | `64x128` |
| Outer Side (R — Faces Outward) | `right_limb_outer` | `(151, 355, 215, 483)` | `64x128` |
| Front (F) | `right_limb_front` | `(217, 355, 281, 483)` | `64x128` |
| Bottom (D — Hand palm or Shoe sole) | `right_limb_bottom` | `(217, 485, 281, 549)` | `64x64` |

### LEFT LIMB (Left Arm on Shirt / Left Leg on Pants — Lower-Right section)
*Panel order left-to-right (MIRRORED): `Front (F)` -> `Outer (L)` -> `Back (B)` -> `Inner (R)`*

| Island | Key in `uv_spec.py` | Box `(x1, y1, x2, y2)` | Size |
| :--- | :--- | :--- | :--- |
| Top (U) | `left_limb_top` | `(308, 289, 372, 353)` | `64x64` |
| Front (F) | `left_limb_front` | `(308, 355, 372, 483)` | `64x128` |
| Outer Side (L — Faces Outward) | `left_limb_outer` | `(374, 355, 438, 483)` | `64x128` |
| Back (B) | `left_limb_back` | `(440, 355, 504, 483)` | `64x128` |
| Inner Side (R — Faces Torso / Armpit or Inner Thigh) | `left_limb_inner` | `(506, 355, 570, 483)` | `64x128` |
| Bottom (D — Hand palm or Shoe sole) | `left_limb_bottom` | `(308, 485, 372, 549)` | `64x64` |

---

## 4. R15 Joint & Articulation Zones (Extracted from `template_*_marked.png`)

Exact verified 1px white dotted-line rows from the bundled marked templates (always extracted dynamically at runtime by `uv_spec.extract_r15_lines`):

- **Torso Waist Split (`y = 170` — offset `+96` inside torso):** UpperTorso (`y: 74..170`) holds chest logos, lapels, ties, pockets, and jacket buttons; LowerTorso (`y: 170..202`) holds belts, buckles, waistbands, and tucked hems.
- **Limb Mid-Joint (`y = 407` — offset `+52` inside limb):** Marks the **Elbow** (Shirt) and **Knee** (Pants). Short sleeves and shorts end at or above `y = 407`.
- **Limb End-Joint (`y = 446` — offset `+91` inside limb):** Marks the **Wrist/Hand** (Shirt) and **Ankle/Foot** (Pants). For R15-safe outfits, bare-hand cutouts, cuffs, gloves, and shoes stay below `y = 446`.

---

## 5. Critical UV Folding & Tailoring Rules

1. **Neck Hole Cutout:** Centered on Torso Top `(231, 8, 359, 72)` with a smooth oval/U-shape dipping slightly into the top-center of Torso Front `(231, 74, 359, 202)`. Must be transparent (`alpha = 0`) for bare skin.
2. **Asymmetrical Front Details (Viewer vs. Avatar Perspective):**
   - Breast pockets / pocket squares go on the **avatar's left** = **viewer's right** side of Torso Front (`x ≈ 315..350`).
   - Traditional men's jacket buttons go on the **viewer's left** (`x ≈ 270..290`) with buttonholes on the **viewer's right** (`x ≈ 300..320`).
3. **Horizontal Seam Continuity:**
   - Belts, pockets, stripes, hems, cuffs, and shoes sit at the **exact same Y-pixel height** across all 4 wrap-around panels.
   - Side pocket flaps crossing from Torso Front onto Torso Right/Left Sides align across `x=229 <-> 231` and `x=359 <-> 361`.
4. **Mirrored Arm/Leg Detailing:**
   - **Outer Side cuff buttons / patches / trouser stripes:** Right Limb Outer `(151, 355, 215, 483)` near the **left edge** (toward Back); Left Limb Outer `(374, 355, 438, 483)` near the **right edge** (toward Back).
   - **Armpit gussets / underarm seams:** Inner Side panels Right `(19, 355, 83, 483)` and Left `(506, 355, 570, 483)`.
5. **Long Jackets / Coats Extending onto Pants:**
   - Paint the coat tail onto both Leg **Top** panels and the top `20-35px` of Leg **Front, Outer, and Back** panels, curving upward toward the **inner-front edge** (right edge of Right Leg Front `x=281`, left edge of Left Leg Front `x=308`).
6. **Hands, Cuffs & Shoes:**
   - **Bare hands (`shirt.png`):** Bottom `~16-24px` of all 8 arm wrap panels AND both Arm Bottom panels completely transparent (`alpha = 0`). Place dress cuffs (`~8-12px`) right above the transparent hand cutout.
   - **Shoes (`pants.png`) — Flat, Matte & Stylized:** Paint low-profile, flat-shaded, matte, subtly pixelated shoes (`~12-18px` tall at the bottom of all 4 leg wrap panels beneath a gently arched trouser cuff hem, matching `examples/example_pants.png`). Use subtle dark-on-dark 1px pixel seam lines only—**NEVER** glossy 3D leather sheen, bright specular highlights, or hyper-realistic sculpted boots/oxfords. Draw matching flat matte dark pixel shoe soles on both Leg Bottom panels.
7. **Classic Roblox Texture Aesthetic (Grainy & Slightly Pixelated):**
   - Render clothing with authentic Classic Roblox pixel-tailoring craft (matching `examples/example_shirt.png` and `examples/example_pants.png`): matte fabric with subtle woven grain/noise, crisp 1px tonal pixel stitching, and a slightly pixelated yet cohesive look.
   - Avoid overly smooth airbrushed digital painting, glossy highlights, plastic sheen, or photorealistic 3D rendering.
8. **Clean Torso Back Top Edge (R6 Rule):**
   - Do **NOT** draw a curved U-shaped collar or neckline along the top edge of `Torso Back` `(427, 74, 555, 202)` — on R6 avatars the neck/collar lives on `Torso Top` only. Keep `Torso Back` clean and uninterrupted up to its top border (subtle vertical center seam/vent or waist darts only).

---

## 6. Generation & Post-Processing Workflow

### Path A (Recommended): Direct Gemini API (`scripts/generate_direct.py`) — True Transparent PNG + Seam Bridge
Requires `google-genai >= 3.8.0` and `GEMINI_API_KEY` in environment or workspace `.env`:

```powershell
# Generate BOTH shirt.png and seam-bridged pants.png in one command (native lossless RGBA PNG, zero purple chroma-key, zero resizing!)
python ".agent/skills/roblox-2d-clothing/scripts/generate_direct.py" `
  --mode full `
  --ref "path/to/reference_photo.jpg" `
  --out-dir "outfits/my_suit" `
  --style S1 `
  --pixel-mode M1 `
  --description "1930s dark espresso-brown wool 3-piece pinstripe suit with warm-gold pinstripes, champagne-gold micro-dot tie, ivory spread collar, white pocket square, silver belt buckle, ivory cuffs, 3 sleeve buttons, and flat matte shoes."
```

What `generate_direct.py` does automatically:
1. Builds a transparent `1024x1024` 1:1 shirt base + hard mask (`white` strictly inside the 18 UV rectangles) and calls `gemini-nano-banana-3` on `v1beta` with `background="transparent"`, `mime_type="image/png"`, `image_size="1K"`.
2. Saves `shirt_raw.png`, crops 1:1 lossless (`--crop-1024 --chroma-key none --alpha-threshold 16 --clean-shirt-hands`) to exact `585x559` RGBA `shirt.png`.
3. Builds a **Torso-to-Leg Seam-Bridge** `1024x1024` base + hard mask locking all 6 Torso panels from `shirt.png` **plus** stamping the bottom `3px` of Torso Front/Right/Left/Back directly onto the top `3px` of the 6 corresponding Leg wrap panels (locked black in the hard mask!).
4. Calls `gemini-nano-banana-3` to paint the legs downward from those exact locked pixels (`pants_raw.png`) and crops 1:1 lossless to `pants.png`.

### Path B (Fallback without `GEMINI_API_KEY`): Built-in `image-generator` Subagent
Always generate `shirt.png` and `pants.png` in **two separate Nano Banana 3 (`image-generator`) calls**, saving the raw outputs visibly inside `outfits/<name>/`:

1. **Plan the Design:** Define fabric textures, palette, style/pixelization mode (from `Roblox_2D_Clothing_Style_Guide.pdf`), seam Y-heights, transparent skin zones, and a chroma-key color not present in the outfit (`#FF00FF` default or `#00FF00`).
2. **Generate raw shirt (`outfits/<name>/shirt_raw.png`):** Pass **at most 3** reference images: `assets/template_shirt_1024_crop.png`, the user's outfit reference photo, and `examples/example_shirt.png` (or the chosen lookbook style tile). Request:
   - **Strict 1:1 scale lock:** Paint strictly in-place inside the centered `585x559` guide box of `template_shirt_1024_crop.png`—DO NOT zoom in or enlarge the panels; keep the outer `#14161C` slate margin and thin gray `587x561` frame untouched so Python can crop `(219, 232, 804, 791)` at 1:1 native resolution with ZERO resizing.
   - Exact flat 2D orthographic UV layout (zero 3D render, zero labels/text/avatars/dotted lines).
   - Chosen style & pixelization mode + matte fabric.
   - Clean `Torso Back` top edge (NO curved U-collar line).
   - Solid flat `#FF00FF` bare skin cutouts (neck oval, lower arm hands, Arm Bottom squares).
3. **Generate raw pants (`outfits/<name>/pants_raw.png`):** Pass **at most 3** reference images: `assets/template_pants_1024_crop.png`, `outfits/<name>/shirt_raw.png`, and `examples/example_pants.png` (for jacket tail & flat matte stylized shoe style). Request the same strict 1:1 unzoomed scale lock inside the centered `585x559` box, matching torso (clean `Torso Back`), curved coat tails, and flat matte low-profile stylized shoes + soles.
4. **Post-Process (`scripts/process_template.py`) — pure 1:1 crop (`--crop-1024`) to `shirt.png` & `pants.png`:**
   ```powershell
   # Shirt -> exact 585x559 RGBA (pure 1:1 lossless crop, zero resizing!)
   python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" `
     --input "outfits/<name>/shirt_raw.png" `
     --output "outfits/<name>/shirt.png" `
     --crop-1024 `
     --chroma-key "#FF00FF" `
     --chroma-tolerance 75 `
     --despill-radius 3 `
     --clean-shirt-hands

   # Pants -> exact 585x559 RGBA (pure 1:1 lossless crop, zero resizing!)
   python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" `
     --input "outfits/<name>/pants_raw.png" `
     --output "outfits/<name>/pants.png" `
     --crop-1024 `
     --chroma-key "#FF00FF" `
     --chroma-tolerance 75 `
     --despill-radius 3
   ```
   *(For legacy full-bleed `1024x1024` raw images generated from `template_*_clean.png`, `--crop-1024` automatically falls back to `--auto-pack`.)*
   Useful optional flags: `--auto-pack`, `--cutout-neck`, `--cutout-hands N`, `--swap panelA:panelB`, `--flip-h panel`, `--shift-panel panel:dx:dy`.
5. **Deliver:** Return clickable links to `shirt.png`, `pants.png`, `shirt_raw.png`, and `pants_raw.png` (verifying both final PNGs passed the script's `585x559` `RGBA` & `outside_uv_nonzero=0` assertions). The user handles previewing on their own website.
