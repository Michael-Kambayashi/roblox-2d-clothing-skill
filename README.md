# Roblox Classic 2D Clothing — Agent Skill

A reusable **Agent Skill** (`roblox-2d-clothing`) for designing, generating, and post-processing upload-ready **Roblox Classic 2D Clothing** (`shirt.png` and `pants.png`) at exact `585x559` RGBA resolution with 8-bit alpha transparency, accurate 18-island UV alignment, and R6/R15 joint-safety verification.

## Features

- **Direct Nano Banana 3 Native Transparency (`generate_direct.py`):** Calls `gemini-nano-banana-3` directly via `google-genai` (`v1beta`) with lossless `image/png` + `background="transparent"` and hard-mask editing (`image_metadata`)—zero `#FF00FF` purple chroma-keying, zero pink collar halos, zero JPEG loss, and up to 14 reference images.
- **Torso-to-Leg Seam-Bridge Locking:** Automatically stamps the exact bottom `3px` of `shirt.png`'s Torso panels onto the top `3px` of the matching Leg wrap panels (locked black in the hard mask) so pants pinstripes and jacket splits continue downward with **0px waist misalignment**.
- **Exact 18-Island 1:1 Zero-Resize Cropping:** Includes `1024x1024` padded native-scale templates (`template_*_1024_crop.png`) so Nano Banana 3 paints at exact `585x559` native pixel dimensions and `process_template.py --crop-1024` crops cleanly with **zero resizing/blur** (with automatic `--auto-pack` fallback if scaled).
- **Classic Roblox Tailoring Rules:** Built-in prompt rules for grainy/slightly-pixelated matte woven textures, clean R6 `Torso Back` top edges (no curved U-collar line), mirrored cuff buttons, curved jacket tails, and flat matte low-profile stylized shoes.
- **Style & Pixelization Lookbook:** Includes [Roblox_2D_Clothing_Style_Guide.pdf](./Roblox_2D_Clothing_Style_Guide.pdf) covering 8 art styles (`S1`–`S8`) and 4 pixelization modes (`M0`–`M3`), defaulting to **S1 (Heritage Pixel-Tailored) + M1 (Selective Hybrid)**.
- **WebGUI UI Mockup Templates:** Design mockups for the planned **BloxTailor** white ultra-rounded WebGUI studio (with R6/R15 drop-in 3D viewer and Substance-style procedural layer studio) live in [`design/ui_mockups/`](./design/ui_mockups/).

## Repository Structure

```text
.
├── .agent/skills/roblox-2d-clothing/
│   ├── SKILL.md                          # Agent skill instructions & UV/tailoring spec
│   ├── assets/
│   │   ├── template_shirt_1024_crop.png  # Primary 1024x1024 padded 1:1 crop template (zero-resize)
│   │   ├── template_pants_1024_crop.png
│   │   ├── template_shirt_clean.png      # 585x559 clean color-block UV template
│   │   ├── template_pants_clean.png
│   │   ├── template_shirt_transparent.png
│   │   ├── template_pants_transparent.png
│   │   ├── template_shirt_marked.png     # Marked template (Python R15 coordinate extraction)
│   │   └── template_pants_marked.png
│   ├── examples/
│   │   ├── example_shirt.png             # Reference tailoring & grainy pixel style
│   │   ├── example_pants.png
│   │   └── example_preview.png
│   └── scripts/
│       ├── uv_spec.py                    # Shared 18-island UV map & R15 line extractor
│       ├── generate_direct.py            # Direct Gemini API Nano Banana 3 (transparent PNG + seam bridge)
│       └── process_template.py           # 1:1 crop, auto-pack, UV mask, alpha threshold, chroma-key
├── design/ui_mockups/                    # Nano Banana UI mockup templates for upcoming WebGUI
├── outfits/                              # Generated outfit runs (raw + final 585x559 RGBA PNGs)
├── Roblox_2D_Clothing_Style_Guide.pdf    # 5-page Style & Pixelization Lookbook
└── README.md
```

## Quick Start

Requires Python 3.10+ with `Pillow`, `numpy`, `google-genai >= 3.8.0`, and `python-dotenv`.

### 1. Direct Nano Banana 3 Generation (Recommended — True Transparent PNG + Seam Bridge)

Copy `.env.example` to `.env`, add your Google AI Studio `GEMINI_API_KEY`, and run:

```powershell
python ".agent/skills/roblox-2d-clothing/scripts/generate_direct.py" `
  --mode full `
  --ref "path/to/reference.jpg" `
  --out-dir "outfits/my_suit" `
  --style S1 `
  --pixel-mode M1 `
  --description "1930s dark espresso-brown wool 3-piece pinstripe suit with warm-gold pinstripes, champagne-gold micro-dot tie, ivory spread collar, white pocket square, silver belt buckle, ivory cuffs, 3 sleeve buttons, and flat matte shoes."
```

### 2. Standalone Post-Processing Script

```powershell
# Verify bundled clean & marked templates (18 UV islands, 0px drift)
python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" --verify-templates

# Process generated shirt_raw.png -> upload-ready 585x559 RGBA shirt.png (pure 1:1 crop, zero resizing)
python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" `
  --input "outfits/my_suit/shirt_raw.png" `
  --output "outfits/my_suit/shirt.png" `
  --crop-1024 `
  --chroma-key "#FF00FF" `
  --chroma-tolerance 75 `
  --despill-radius 3 `
  --clean-shirt-hands

# Process generated pants_raw.png -> upload-ready 585x559 RGBA pants.png (pure 1:1 crop, zero resizing)
python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" `
  --input "outfits/my_suit/pants_raw.png" `
  --output "outfits/my_suit/pants.png" `
  --crop-1024 `
  --chroma-key "#FF00FF" `
  --chroma-tolerance 75 `
  --despill-radius 3
```

## Using as an Agent Skill

Copy `.agent/skills/roblox-2d-clothing/` into any workspace where your agent discovers skills under `.agent/skills/` (or `.agents/skills/`). Provide a reference outfit photo and ask for your desired style (`S1`–`S8`) and pixelization mode (`M0`–`M3`).

## Roadmap

- [ ] Build the **BloxTailor** WebGUI from `design/ui_mockups/`
- [ ] Interactive R6 & R15 3D drop-in viewer
- [ ] Substance-style procedural stitch, seam, fabric weave & hardware layer studio
