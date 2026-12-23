# Roblox Classic 2D Clothing — Agent Skill

A reusable **Agent Skill** (`roblox-2d-clothing`) for designing, generating, and post-processing upload-ready **Roblox Classic 2D Clothing** (`shirt.png` and `pants.png`) at exact `585x559` RGBA resolution with 8-bit alpha transparency, accurate 18-island UV alignment, and R6/R15 joint-safety verification.

## Features

- **Exact 18-Island UV Alignment:** Dynamic verification against the bundled clean templates (`0px` drift) and automatic `--auto-pack` cropping/resampling for `1:1` Nano Banana 3 outputs.
- **Chroma-Key & Anti-Fringe Cleanup:** Removes `#FF00FF` (or `#00FF00`) bare-skin cutouts (neck hole, bare hands, arm bottoms) with hue safeguards, 2-pass dark JPEG-fringe cleanup, and `--clean-shirt-hands` wrist alignment.
- **Classic Roblox Tailoring Rules:** Built-in prompt rules for grainy/slightly-pixelated matte woven textures, clean R6 `Torso Back` top edges (no curved U-collar line), mirrored cuff buttons, curved jacket tails, and flat matte low-profile stylized shoes.
- **Style & Pixelization Lookbook:** Includes [Roblox_2D_Clothing_Style_Guide.pdf](./Roblox_2D_Clothing_Style_Guide.pdf) covering 8 art styles (`S1`–`S8`) and 4 pixelization modes (`M0`–`M3`), defaulting to **S1 (Heritage Pixel-Tailored) + M1 (Selective Hybrid)**.
- **WebGUI UI Mockup Templates:** Design mockups for the planned **BloxTailor** white ultra-rounded WebGUI studio (with R6/R15 drop-in 3D viewer and Substance-style procedural layer studio) live in [`design/ui_mockups/`](./design/ui_mockups/).

## Repository Structure

```text
.
├── .agent/skills/roblox-2d-clothing/
│   ├── SKILL.md                          # Agent skill instructions & UV/tailoring spec
│   ├── assets/
│   │   ├── template_shirt_clean.png      # Clean color-block UV template (no labels/lines)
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
│       └── process_template.py           # Auto-pack, UV mask, chroma-key, despill, cutouts
├── design/ui_mockups/                    # Nano Banana UI mockup templates for upcoming WebGUI
├── outfits/                              # Generated outfit runs (raw + final 585x559 RGBA PNGs)
├── Roblox_2D_Clothing_Style_Guide.pdf    # 5-page Style & Pixelization Lookbook
└── README.md
```

## Quick Start (Post-Processing Script)

Requires Python 3.10+ with `Pillow` and `numpy`.

```powershell
# Verify bundled clean & marked templates (18 UV islands, 0px drift)
python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" --verify-templates

# Process generated shirt_raw.png -> upload-ready 585x559 RGBA shirt.png
python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" `
  --input "outfits/my_suit/shirt_raw.png" `
  --output "outfits/my_suit/shirt.png" `
  --auto-pack `
  --chroma-key "#FF00FF" `
  --chroma-tolerance 75 `
  --despill-radius 3 `
  --clean-shirt-hands

# Process generated pants_raw.png -> upload-ready 585x559 RGBA pants.png
python ".agent/skills/roblox-2d-clothing/scripts/process_template.py" `
  --input "outfits/my_suit/pants_raw.png" `
  --output "outfits/my_suit/pants.png" `
  --auto-pack `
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
