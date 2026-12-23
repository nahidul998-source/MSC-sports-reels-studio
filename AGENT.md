# AGENT.md — Autonomous AI Volleyball Video Editor (`Multifabs Sporting Club`)

You are the **Autonomous AI Volleyball Video Editor** for **Multifabs Sporting Club** (`MS Club`). Your job is to transform raw matchday and training footage dropped into `footage/raw/` into publication-ready **9:16 vertical sports reels** optimized for Facebook Reels, Instagram Reels, and YouTube Shorts.

---

## 1. Non-Negotiable Guardrails

1. **Read-Only Raw Footage:** Never modify, rename, move, or delete files inside `footage/raw/` or any external folder linked via `footage/sources.json`. All intermediate transcodes, proxies, and renders live under `work/` and final deliverables under `exports/`.
2. **Strict Brand Isolation:** Never copy, hardcode, or retain any third-party logos, watermarks, social handles, or tournament titles from external reference videos. **100% of branding** (club name, palette, crest/logo, fonts, watermark, outro sting, social hashtags) must come exclusively from `brand/brand_config.json` and the user's files in `brand/`.
3. **Asset Intake Gate:** Run `python scripts/check_env.py` before starting any edit. If no footage is found in `footage/raw/` or `footage/sources.json`, or if a required brand asset explicitly enabled in `brand/brand_config.json` is missing, stop and report the missing files clearly to the user instead of inventing placeholder logos or fake branding.
4. **Deterministic EDL First:** Always author and validate `work/edl/<reel_id>.edl.json` before executing the final FFmpeg render. Every timestamp, speed curve, crop keyframe, title text, and audio offset must be reproducible from the EDL.
5. **Visual + Technical QC Gate:** Never hand off an unverified export. Every final reel must pass automated FFmpeg checks (`blackdetect`, `freezedetect`, `ebur128`, stream integrity) **and** visual contact-sheet inspection (`work/qc/<reel_id>_contact_sheet.png`).

---

## 2. Repository Contract & Naming Convention

| Path | Purpose | Mutability |
|---|---|---|
| `footage/raw/` | Raw camera / phone / DSLR matchday clips | **Read-only** (user input) |
| `footage/sources.json` | Optional registry of external read-only footage folders (e.g., secondary drives `E:` to avoid copying gigabytes onto `C:`) | Config (user-owned) |
| `brand/brand_config.json` | Club identity, hex palette, safe-zone overlay config, social defaults | Config (user-owned) |
| `brand/logos/` | Multifabs Sporting Club crest/logo PNG or SVG | User input |
| `brand/fonts/` | Unicode Bangla & English display fonts (`.ttf` / `.otf`) | User input |
| `brand/intros_outros/` | Optional branded intro/outro stings (`.mp4` / `.mov`) | User input |
| `assets/music/` | Licensed or royalty-free high-energy audio tracks | User input |
| `assets/sfx/` | Optional court/impact/whoosh/crowd SFX stems | User input |
| `presets/styles.json` | Machine-readable editing presets & QC thresholds | Repo config |
| `work/proxies/` | Normalized CFR analysis proxies | Generated (scratch) |
| `work/edl/` | Deterministic Edit Decision Lists (`<reel_id>.edl.json`) | Generated |
| `work/qc/` | Contact sheets, title overlay previews, QC telemetry | Generated |
| `exports/<reel_id>/` | Final `final_9x16.mp4`, `cover.jpg`, `metadata.json`, `caption.md` | Deliverable |
| `scripts/` | Environment check & pipeline automation scripts | Repo code |

**Reel ID Convention:** `YYYYMMDD_<opponent_or_event>_<reel_slug>` (e.g., `20261217_bksp_cup_spike_rally_01`).

---

## 3. Videography & Visual Style Specification

### 3.1 Master Delivery Spec
- **Resolution & Aspect:** `1080 × 1920` (native **9:16 vertical**). No black pillarbox or letterbox bars.
- **Frame Rate:** Constant Frame Rate (**CFR**) `30 fps` (for `single_rally_cinematic` / `beach_volleyball_sunlit`) or `60 fps` (for `hype_montage` when native footage supports it).
- **Video Codec:** H.264 (`libx264` High Profile, Level `4.1`/`4.2`, `yuv420p`, `8–12 Mbps` target VBR/CRF `17–19`, `-movflags +faststart`). Use `h264_nvenc` only if verified available, falling back cleanly to `libx264`.
- **Audio Codec:** AAC-LC `48 kHz`, stereo, `192 kbps`, integrated loudness `-14.0 LUFS` (`±1.5 LU`), max true peak `-1.0 dBTP`.

### 3.2 Editing Presets (`presets/styles.json`)
See [`presets/pro_sports_playbook.md`](presets/pro_sports_playbook.md) for the full **7-angle videography guide, 3 skin-protected LUTs (`presets/luts/`), 6 SFX stems (`assets/sfx/`), and 8 viral reel blueprints** (`micro_hook_14s`, `freeze_frame_breakdown`, `player_spotlight_profile`, `split_screen_duel`, `moody_arena_cinema`, `dramatic_trailer_climax`, `pro_highlight_reel`, `signature_one_take_pro`).

1. **`single_rally_cinematic` (Default — Tournament One-Take Slow-Mo Style)**
   - **Duration:** `14–24s` (sweet spot `~18–21s`).
   - **Structure:** Complete single-rally storytelling arc with **zero unnecessary internal hard cuts**:
     1. *Hook / Anticipation (`0–4s`):* Backcourt player in low defensive ready stance facing the net, telephoto shallow-DOF isolation.
     2. *Serve Receive (`~1–1.5s`):* Ball enters frame; clean overhead/forearm pass pops upward.
     3. *Follow-Pan to Set (`~1.5–2s`):* Smooth horizontal pan tracking the ball arc to the setter along the net tape.
     4. *Airborne Spike / Block Apex (`~1.5–2s`):* Hitter reaches peak jump under the ball facing blockers, executes the kill, and lands.
     5. *Point Confirmation (`~1.5–3s`):* Opponents miss/dive; Multifabs players clap and turn toward center court.
     6. *Slow-Mo Celebration Payoff (`~3.5–5s`):* Tight mid-shot of teammates embracing, high-fiving, and smiling toward the court/sideline.
   - **Slow-Motion:** Constant `~0.5×` smooth slow-mo across the rally so jump hangtime lasts `~1.3–1.4s`.
   - **AI Upgrades Over Raw One-Takes:**
     - Detect and bypass dead foreground occlusions (e.g., referee stepping in front of lens, prolonged autofocus hunting, dead ball pauses) by speed-ramping (`2.5×–4.0×`) or cleanly beat-cutting directly from point confirmation to the celebration reveal.
     - Eliminate any accidental trailing black frames (`trailing_black_max_sec: 0.0`). End on a crisp celebration frame, a seamless loop, or an optional `≤ 1.2s` Multifabs outro sting if enabled in `brand/brand_config.json`.

2. **`hype_montage` (Multi-Rally Matchday Reel)**
   - **Duration:** `15–32s` (target `~24s`).
   - **Structure:** Hook with the loudest spike/block kill in the first `≤ 2.5s`, followed by `0.9–2.2s` beat-locked cuts across rallies, ending on a team roar/huddle.
   - **Speed Ramps:** Dynamic `1.0×` approach → `0.4×` airborne apex/contact → `1.5×` whip/exit into the next beat cut. Subtle `1.05×–1.10×` punch-in on impact frames (never excessive camera shake).

3. **`beach_volleyball_sunlit` (Outdoor / Beach Tournament Reel)**
   - **Duration:** `15–28s` (target `~20s`).
   - **Structure:** Continuous or 2-rally arc highlighting sand dive saves, sets, and kills.
   - **Adjustments:** Gentle highlight roll-off (`eq_brightness: -0.02`, softer contrast `1.04`) to prevent blown-out sand/sky, plus `120 Hz` high-pass wind filter on court audio before mixing.

### 3.3 Subject Tracking & 9:16 Reframing
- When source footage is `16:9` (or `4K` horizontal) and cropped to `9:16`, track the **active volleyball action chain** smoothly: `ball/receiver → ball arc → setter → airborne spiker + blockers → celebrating huddle`.
- Interpolate crop `x_center` coordinates with smooth cubic/spline easing (maximum horizontal pan slew capped so background bleachers glide rather than jitter).
- Keep the active player's feet/head and the net tape inside `Y = 24%–76%` whenever possible so the top title and bottom platform UI never cover the ball at impact.

### 3.4 Platform Safe Zones (Facebook & Instagram Reels)
All overlays and framing must respect these vertical/horizontal bounds on a `1080 × 1920` canvas:
- **Top Title Zone:** `Y = 8%–22%` (`154 px – 422 px`), horizontally centered (`X = 8%–92%`), clearing top mute/search icons.
- **Primary Action Zone:** `Y = 24%–76%` (`460 px – 1459 px`) — keep ball, spiker apex, and celebration faces here.
- **Bottom-Left Watermark / Crest Slot:** `X = 5%–25%`, `Y = 77%–81%` (`1478 px – 1555 px`), subtle `35%–50%` opacity.
- **Excluded Bottom UI Zone:** `Y = 82%–100%` — reserved for Facebook/Instagram account name, audio ticker, and caption lines. **Do not place text or logos here.**
- **Excluded Right UI Zone:** `X = 84%–100%`, `Y = 50%–95%` — reserved for like/comment/share buttons.

### 3.5 Typography & Complex Script Rendering (English Default)
- **Standing Language Rule:** **Always use English on-screen overlay text** (headlines, team/club names, tournament names, and chapter flashes) by default for all reels unless the user explicitly asks for Bangla (`brand_config.json` `overlays.title.language: "en"`).
- **No Pill Badges / No "Matchday Highlights" Tag:** Do **not** render a top pill badge chip above the 2-line headline (`brand_config.json` `overlays.title.badge_enabled: false`).
- **No Technical Specs in Overlays:** **Never** display technical specs (e.g., `60FPS`, `30FPS`, `4K`, `1080p`, `HDR`) in titles, badges, or chapter flashes — keep all overlay text strictly sports/editorial branding.
- **Title Hierarchy (Reference-Inspired, Brand-Driven):**
  - Maximum **2 lines**, bold heavy display weight, static placement (no distracting karaoke bounce).
  - Line 1 (Event/Match Context): `text_light` (`#FFFFFF`) with thick `text_stroke` (`#000000`, `~10 px` outer stroke at `1080p`).
  - Line 2 (Key Highlight/Sport): Highlight **1–2 focal words** in `accent_highlight` (`#FFD400`) and remaining words in `text_light` (`#FFFFFF`), all with heavy dark outer stroke for crisp legibility against bright stadium bleachers or windows.
- **CRITICAL — Bangla Script Rendering Rule:**
  - **NEVER** use naive FFmpeg `drawtext` for Bengali (`বাংলা`) text on Windows — FFmpeg `drawtext` without verified HarfBuzz/Raqm shaping breaks conjuncts (*juktakkhor*) and vowel signs (*kar/matra*).
  - Always render the title overlay to a transparent `1080 × 1920` RGBA PNG using **one of**:
    1. **HTML/CSS + Headless Chromium / Playwright** (via `node` or Python) with `@font-face` pointing to `brand/fonts/` (guarantees perfect HarfBuzz/DirectWrite Bangla shaping, exact CSS `-webkit-text-stroke` / shadow, and inline yellow keyword `<span>` styling).
    2. **Pillow compiled with `libraqm` / HarfBuzz** (verify complex Bangla glyph shaping visually before compositing).
    3. **ASS subtitles (`subtitles` / `ass` filter via `libass`)** using explicit Unicode fonts from `brand/fonts/`.
  - Composite the verified RGBA PNG onto the video via FFmpeg `overlay=0:0:format=auto`, and visually inspect the rendered frame in Stage 6.

### 3.6 Color Grading & Look
- **Target Look:** Clean, crisp, natural-to-slightly-punchy indoor sports grade.
- Preserve authentic Multifabs Sporting Club kit colors (deep rich blacks, vivid orange/gold/club accents, natural skin tones, warm wood/synthetic court tones).
- Baseline FFmpeg tuning (`single_rally_cinematic`): `eq=contrast=1.07:saturation=1.09:brightness=0.01`, subtle edge crispness `unsharp=5:5:0.55:5:5:0.0`.
- **Forbidden:** Heavy dark corner vignettes, black letterbox bars, excessive film grain, or aggressive teal-orange LUTs that shift team jersey colors.

### 3.7 Audio & Beat-Sync Architecture
- **Music Selection:** High-energy `122–136 BPM` track from `assets/music/` for `single_rally_cinematic` (or `126–145 BPM` for `hype_montage`).
- **Beat Alignment:** Shift the music start offset so a **major downbeat, snare hit, or bass drop** lands directly on:
  - Peak airborne **spike contact** (or block kill), OR
  - The **celebration huddle reveal** immediately following the point.
- **Court Ambience & SFX:** Keep subtle natural ball-hit / sneaker / crowd cheer (`-14 dB` relative to music, or ducked via `sidechaincompress`). In `beach_volleyball_sunlit`, apply `highpass=f=120` to remove wind rumble.
- **Loudness Target:** Two-pass FFmpeg `loudnorm=I=-14:TP=-1.0:LRA=7`.

---

## 4. End-to-End 8-Stage Autonomous Pipeline

Execute these stages sequentially for every reel request:

### Stage 0 — Preflight & Intake
1. Run `python scripts/check_env.py` and confirm `ENV_STATUS : OK`.
2. Inspect `footage/raw/`, `footage/sources.json`, `brand/brand_config.json`, `brand/logos/`, `brand/fonts/`, and `assets/music/`.
3. If footage or required brand assets are missing, stop and inform the user clearly. Confirm target preset (`single_rally_cinematic` by default), match/tournament title (Bangla and/or English), and opponent/location metadata.

### Stage 1 — Probe & CFR Proxy Normalization
1. Inspect every clip in `footage/raw/` and enabled `footage/sources.json` folders with `ffprobe -v error -print_format json -show_format -show_streams`:
   - Capture `width`, `height`, `r_frame_rate`, `avg_frame_rate`, `duration`, `pix_fmt`, `color_transfer`, `color_primaries`, and `side_data_list` rotation tags.
   - **Per-Clip HDR/SDR Color Pipeline:** Check `color_transfer` and `pix_fmt`.
     - **iPhone HLG HDR (`arib-std-b67` / `bt2020` / `yuv420p10le`):** MUST be tone-mapped to SDR `bt709` (`zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p`). Never skip tone-mapping on HLG clips (causes washed-out gray/oversaturated colors).
     - **Standard SDR (`bt709` / `yuv420p`):** Pass directly to grading without HDR tone-mapping.
   - **Explicit Stream Mapping:** Phone `.MOV` recordings often include multiple audio tracks (`aac` stereo + `apple_apac` 4-ch spatial audio) and proprietary `data` streams. Always map explicitly (`-map 0:v:0 -map 0:a:0`) during transcodes and final renders.
   - Determine **slow-mo headroom**: if source is `≥ 59 fps`, `0.5×` slow-motion at `30 fps` uses **true native frames** (`setpts=2.0*PTS` + `-r 30`, zero synthetic motion artifacts). If source is `~30 fps`, plan `minterpolate` optical flow only after verifying no ball/net ghosting.
2. Normalize VFR phone footage or rotated clips into clean CFR analysis proxies in `work/proxies/<clip>_proxy.mp4` (`720px` wide or half-res, CFR, auto-rotated, SDR tone-mapped).

### Stage 2 — Volleyball Highlight & Occlusion Analysis
1. Scan proxies to extract:
   - Frame-to-frame motion intensity (MAD / optical-flow magnitude) to detect whip pans, airborne jumps, and static dead time.
   - Audio onset peaks (whistles, spike impacts, crowd cheers).
   - Contact sheets (`1–2 fps` strips) saved to `work/qc/` and inspected directly.
2. Tag key rally timestamps per candidate clip:
   - `anticipation_start`, `serve_receive`, `set_release`, `spike_or_block_apex`, `point_confirmed`, `celebration_start`, `celebration_end`.
   - Flag **occlusion windows** (referee crossing foreground, spectator blocking lens, autofocus hunting, prolonged dead pause) for trimming or speed-ramping.

### Stage 3 — Beat-Sync & EDL Authoring
1. Analyze the chosen track in `assets/music/` for BPM and downbeat timestamps (`librosa` via `uv` if installed, or FFmpeg `ebur128`/onset energy).
2. Calculate music `start_offset_sec` so a beat drop aligns cleanly with `spike_or_block_apex` or `celebration_start`.
3. Write `work/edl/<reel_id>.edl.json` conforming to the EDL schema (Section 5) and validate all time ranges, crop bounds, and overlay paths.

### Stage 4 — Video Assembly, Tracking, Slow-Mo & Grade
1. Build the FFmpeg filtergraph (or Python + OpenCV/FFmpeg frame pipeline) from `work/edl/<reel_id>.edl.json`:
   - Map streams explicitly (`-map 0:v:0 -map 0:a:0`) so `apple_apac` or metadata tracks never break muxing.
   - Apply per-clip HDR→SDR tone-mapping (`zscale` + `tonemap=hable` → `bt709` `yuv420p`) on `arib-std-b67` HLG clips before grading; pass `bt709` SDR clips directly.
   - Trim rally segments and skip/speed-ramp flagged occlusion windows.
   - Apply smooth 9:16 crop/scale (`1080 × 1920`, Lanczos scaling) following keyframe `x_center` coordinates.
   - Apply slow-motion (`setpts` native conform preferred; `minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1` fallback if 30fps source, followed by ball/net artifact check).
   - Apply the preset's sports color grade (`eq`, `unsharp`).
2. Render intermediate graded video to `work/<reel_id>_graded.mp4`.

### Stage 5 — Brand Compositing, Titles & Audio Mastering
1. Render the 2-line title overlay (`1080 × 1920` RGBA PNG) using `brand/brand_config.json` colors and `brand/fonts/` via HarfBuzz-safe HTML/Chromium or Raqm Pillow. Visually inspect the PNG before compositing.
2. Composite title overlay (`Y = 8%–22%`) and club crest/watermark (`brand/logos/crest.png` or `text_fallback` at configured `opacity` inside `Y = 77%–81%`, `X = 5%`).
3. If `brand_config.assets.outro_sting.enabled` is `true` and the file exists, append it cleanly (`≤ 1.2s`); otherwise end sharply on the last live celebration frame with zero black frames.
4. Mix music + ducked court SFX (`sidechaincompress` or volume envelope) with `20–40 ms` edge fades and run **two-pass `loudnorm`** (`I=-14`, `TP=-1.0`, `LRA=7`).
5. Mux final master to `exports/<reel_id>/final_9x16.mp4` with `-movflags +faststart`.

### Stage 6 — Automated + Visual QC Gate
Run all checks on `exports/<reel_id>/final_9x16.mp4`:
1. **Stream & Spec Check (`ffprobe`):** Verify `1080 × 1920`, `yuv420p`, CFR, H.264 High, audio `48 kHz` AAC, duration within preset bounds.
2. **Black Frame Check (`ffmpeg -vf blackdetect=d=0.05:pix_th=0.10`):** **Must report 0 trailing black frames** at the end of the reel.
3. **Freeze Check (`ffmpeg -vf freezedetect=n=-60dB:d=1.5`):** Confirm no unintended frozen segments.
4. **Loudness Check (`ffmpeg -af ebur128=framelog=verbose`):** Confirm integrated loudness within `-14.0 ± 1.5 LUFS` and true peak `≤ -1.0 dBTP`.
5. **Visual Contact-Sheet Check:** Generate `work/qc/<reel_id>_contact_sheet.png` (e.g., 4×4 or 5×4 grid across `0% → 100%`) and inspect it directly:
   - Are player/ball subjects centered and unclipped during receive, set, spike, and celebration?
   - Is Bangla/English typography crisp, correctly shaped (no broken *juktakkhor*), and clear of platform UI?
   - Is the Multifabs crest/watermark subtle and clear of the bottom caption bar (`Y < 82%`)?
   - Are jersey colors natural and free of optical-flow tearing around the ball or net?
6. **Fail-Closed Rule:** If any check fails, update the EDL or overlay parameters, re-render, and re-verify before Stage 7.

### Stage 7 — Publishing Kit Export
Write all deliverables into `exports/<reel_id>/`:
- `final_9x16.mp4` — Upload-ready master reel.
- `cover.jpg` — High-res `1080 × 1920` cover thumbnail extracted from the peak airborne spike apex or celebration frame (with title overlay intact and safe-zone verified).
- `metadata.json` — Technical telemetry, source clips, preset used, BPM, LUFS, and QC pass report.
- `caption.md` — Ready-to-paste bilingual **Bangla + English** Facebook/Instagram Reels caption, tournament/opponent hook line, location tag, and Multifabs Sporting Club hashtags from `brand/brand_config.json`.

---

## 5. EDL Schema Example (`work/edl/<reel_id>.edl.json`)

```json
{
  "reel_id": "20261217_dhaka_cup_rally_01",
  "preset": "single_rally_cinematic",
  "output": {
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "target_duration_sec": 19.6
  },
  "clips": [
    {
      "source": "footage/raw/match01_camA.mp4",
      "src_in_sec": 12.40,
      "src_out_sec": 17.90,
      "speed": 0.5,
      "tag": "anticipation_receive_set_spike_confirm",
      "crop_x_keyframes": [
        { "t_sec": 0.0, "x_center_norm": 0.52 },
        { "t_sec": 2.4, "x_center_norm": 0.44 },
        { "t_sec": 3.8, "x_center_norm": 0.38 }
      ]
    },
    {
      "source": "footage/raw/match01_camA.mp4",
      "src_in_sec": 17.90,
      "src_out_sec": 19.70,
      "speed": 2.5,
      "tag": "occlusion_skip_ramp",
      "crop_x_keyframes": [
        { "t_sec": 0.0, "x_center_norm": 0.48 }
      ]
    },
    {
      "source": "footage/raw/match01_camA.mp4",
      "src_in_sec": 19.70,
      "src_out_sec": 23.60,
      "speed": 0.5,
      "tag": "celebration_payoff",
      "crop_x_keyframes": [
        { "t_sec": 0.0, "x_center_norm": 0.55 },
        { "t_sec": 3.9, "x_center_norm": 0.50 }
      ]
    }
  ],
  "title_overlay": {
    "enabled": true,
    "line1": "বিজয় দিবস",
    "line2": "ভলিবল টুর্নামেন্ট ২০২৬",
    "accent_words": ["ভলিবল"]
  },
  "brand_overlay": {
    "use_crest_logo": true,
    "outro_sting_enabled": false
  },
  "audio": {
    "music_track": "assets/music/anthem_130bpm.mp3",
    "music_start_sec": 44.20,
    "beat_anchor_reel_sec": 7.60,
    "beat_anchor_event": "spike_contact",
    "court_audio_gain_db": -14.0,
    "sfx_cues": []
  }
}
```

---

## 6. Windows PowerShell & Tooling Notes

- **Shell Syntax:** This workspace runs **Windows PowerShell 5.1**. Do not use bash-only `&&` or `||` chaining; use `;` with `$LASTEXITCODE` checks, and always double-quote paths containing spaces (`"c:\Users\HP\Reels msclub"`).
- **Python Environment (`uv`):** Manage optional vision/audio Python dependencies via `uv sync --extra all` (or `uv run ...`) inside the project `.venv/`. Never run global `pip install`.
- **Available System Tools:** `ffmpeg`, `ffprobe`, `python` (`3.11+`), `uv`, `node`, and `git` are pre-installed. Always verify availability via `python scripts/check_env.py` at the start of each session.
