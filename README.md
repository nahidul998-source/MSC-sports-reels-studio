# Multifabs Sporting Club — Autonomous AI Volleyball Reel Editor

Repository scaffold and agent operating manual (`AGENT.md`) for turning raw **Multifabs Sporting Club** volleyball match footage into crisp, high-energy **9:16 vertical sports reels**.

## Workspace Layout

```text
Reels msclub/
├── AGENT.md                  # Full autonomous editing manual & 8-stage pipeline
├── brand/
│   ├── brand_config.json     # Club name, hex palette, safe-zone overlays, hashtags
│   ├── logos/                # Drop Multifabs Sporting Club crest/logo PNG or SVG here
│   ├── fonts/                # Drop Bangla & English display .ttf/.otf fonts here
│   └── intros_outros/        # Optional short branded outro sting (.mp4/.mov)
├── footage/
│   └── raw/                  # Drop raw match/training clips here (read-only)
├── assets/
│   ├── music/                # Drop high-energy music tracks (122–145 BPM) here
│   └── sfx/                  # Optional ball-hit / whoosh / crowd SFX stems
├── presets/
│   └── styles.json           # single_rally_cinematic, hype_montage, beach_volleyball_sunlit
├── scripts/
│   └── check_env.py          # Preflight environment, FFmpeg filter & asset check
├── work/                     # Generated CFR proxies, EDLs, and QC contact sheets
└── exports/                  # Final 1080x1920 MP4s, cover.jpg, and bilingual captions
```

## Quick Start

1. **Drop your raw footage** into `footage/raw/`.
2. **Drop your brand materials:**
   - Club crest/logo into `brand/logos/` (e.g., `crest.png`).
   - Bangla/English display fonts into `brand/fonts/` (e.g., `title_bn.ttf`, `title_en.ttf`).
   - Update colors, watermark preference, and default hashtags in [`brand/brand_config.json`](brand/brand_config.json).
3. **Drop a music track** (122–136 BPM works best for slow-mo rally reels) into `assets/music/`.
4. **Verify readiness:**
   ```powershell
   python "scripts/check_env.py"
   ```
5. **Install optional Python analysis libraries (when ready to edit):**
   ```powershell
   uv sync --extra all
   ```

## Example Prompt for the Editor Agent

> "Read `AGENT.md`, run `scripts/check_env.py`, and edit a `single_rally_cinematic` reel from the raw clip in `footage/raw/` titled `বিজয় দিবস / ভলিবল টুর্নামেন্ট ২০২৬` using our brand config and music track."
