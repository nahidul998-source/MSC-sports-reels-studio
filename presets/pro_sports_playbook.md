# Pro Volleyball Videography, Angles & Viral Reel Playbook (`Multifabs Sporting Club`)

Complete studio reference for shooting angles, color grading, VFX, sound design, and repeatable viral sports reel formats inspired by Volleyball World / FIVB and top pro sports editors.

---

## 1. Multi-LUT Skin-Protected Color Engine (`presets/luts/`)
- **Never apply `tonemap=hable:desat>0` before a 3D LUT** (bleaches bright skin/red jerseys toward gray). Always use `tonemap=tonemap=hable:desat=0` + calibrated 33×33×33 `.cube` LUT + halo-free `cas` sharpening (`0.30–0.34`).
- **Available Looks:**
  1. **`msclub_pro_skin_indoor.cube`** — Clean bright FIVB / Volleyball World indoor broadcast look (natural South Asian skin warmth, controlled orange court spill, rich emerald/crimson jersey pop).
  2. **`msclub_moody_arena_cinema.cube`** — High-drama dark arena hype look (deeper shadow crush, cooler slate-blue gym shadows, stronger floor taming so athletes pop like floodlit stars).
  3. **`msclub_sunlit_outdoor.cube`** — Daylight/beach volleyball look (soft highlight roll-off above `0.74`, crisp sky blues, warm golden skin).

---

## 2. The 7 Essential Volleyball Camera Angles (Shoot & Edit Guide)

| # | Angle | How to Capture | How to Edit in 9:16 |
|---|---|---|---|
| **1** | **Low-Angle Baseline Hero** | Crouch at court level behind the baseline, angling slightly upward (`24–35mm` equiv.). | Makes jumps look towering. Slow down to `0.45×–0.55×` at jump apex; pair with impact shake + sub-boom. |
| **2** | **Tight Net-Tape Telephoto** | Position along the net sideline/referee stand (`50–85mm` / `3×–5×` zoom). | Pure jousts, double blocks, and facial intensity. Best for **freeze-frame breakdowns** & **split-screen top tiles**. |
| **3** | **Behind-the-Server Jersey Reveal** | Directly behind the server showing club crest, number, and back print during walk-up. | Iconic opener for `player_spotlight_profile` & Club Pride reels. Cut on the toss into a jump serve whip-pan. |
| **4** | **High-Corner Tactical Wide + 4K Punch-In** | Elevated corner capturing full court geometry in 4K. | Use lossless `zoom: 1.35–1.65` with `crop_x_norm` / `crop_y_norm` to turn wide rallies into tight telephoto kills. |
| **5** | **Sideline Bench & Coach Reaction Cam** | Point at teammates & coaching staff during match points / big blocks. | Cut immediately after ball contact or stack in a **2-up split-screen** with the winning point to double emotional payoff. |
| **6** | **Telephoto Emotion / Portrait Close-Up** | Long lens (`70–200mm` / iPhone Cinematic Mode) after points during walk-backs & hugs. | Use for `player_card` intros and soulful closing beats (`0.75×–0.85×` slow-mo). |
| **7** | **Pre-Game Detail B-Roll** | Tying shoes, slapping hands in huddle, ball spin, knee-pad adjust, net ripple. | 0.4–0.8s rapid micro-cuts during `tension_riser` before the first whistle or drop. |

---

## 3. The 8 Viral Reel Variations & Blueprints (`presets/styles.json`)

| Preset | Duration | Best LUT | Structure & Pacing | Strong English Headline Ideas |
|---|---|---|---|---|
| **`micro_hook_14s`** | `10–16s` | Moody Arena | Drop straight into the shock play (`<= 1.8s`), freeze apex, snap impact shake, end on loop-ready frame. | `WHO IS STOPPING THIS?` / `UNREAL DEFENSE` |
| **`freeze_frame_breakdown`** | `11–20s` | Moody Arena | Real-time approach → `0.55–0.65s` mid-air freeze + English callout → impact shake + boom → `xfade` whip cuts → split-screen payoff. | `BACK-ROW ROCKET!` / `AIRTIME DENIED` |
| **`player_spotlight_profile`** | `14–24s` | Broadcast Indoor | Jersey reveal + English athlete lower-third card (`#NUM \| NAME \| ROLE`) → 3–4 signature plays → locked-in walk-off. | `UNSTOPPABLE FORCE` / `OWNING THE NET` |
| **`split_screen_duel`** | `10–22s` | Broadcast Indoor | Stacked 2-up vertical (`1080×958` top + `4px` gold divider + `1080×958` bottom): spike vs reaction or 2 angles at once. | `TWO ANGLES. ONE KILL.` / `BUILT FOR BIG MOMENTS` |
| **`moody_arena_cinema`** | `16–26s` | Moody Arena | Dark dramatic grade, extended `0.45×` hangtime, `heartbeat_pulse` + `tension_riser` build into roaring drop. | `LIGHTS ON. GAME TIME.` / `NO FEAR AT THE NET` |
| **`dramatic_trailer_climax`** | `16–26s` | Broadcast Indoor | Cold-open net face-off → build block → `"MATCH POINT!"` flash → lossless 4K zoomed kill → victory eruption. | `MULTIFABS SC WINS IT!` |
| **`pro_highlight_reel`** | `16–28s` | Broadcast Indoor | Airborne kill hook in `<= 2.5s` → rapid-fire blocks/kills with booms & whooshes → intimate squad hug payoff. | `MULTIFABS SC VS BD NAVY` |
| **`signature_one_take_pro`** | `14–24s` | Broadcast Indoor | Uninterrupted single-rally speed-ramped story from serve to celebration hug with subtle booms. | `UNSTOPPABLE SPIKE FINISH!` |

---

## 4. Pro VFX, Transitions & Sound Design (`scripts/render_reel.py` + `assets/sfx/`)
- **Mid-Air Freeze-Frame Hold:** Set `freeze_at_sec`, `freeze_dur_sec` (e.g., `0.55–0.65s`), and optional `freeze_callout` (e.g., `"BACK-ROW ROCKET!"`) on any segment. Pairs with `freeze_shutter_drop.wav`!
- **Impact Micro-Shake:** Set `impact_shake_at_sec` on a segment for a damped 4-frame (`0.12s`, `±10px`) shockwave right when hand hits ball or double block shuts down an attack.
- **Whip & Flash Transitions:** Set `transition_out: "whip_left" | "whip_right" | "flash_white"` for crisp `0.12s` FFmpeg `xfade` + `0.06s` `acrossfade` cuts between plays.
- **Athlete Lower-Third Card:** Set `"player_card": { "number": "8", "name": "OUTSIDE HITTER", "role": "MULTIFABS SC", "start_sec": 0.4, "end_sec": 3.0 }` in the EDL. Positioned strictly above the bottom-left crest and `82%` UI zone.
- **Vertical 2-Up Split-Screen:** Set `"split_pair": { "top": {...}, "bottom": {...}, "duration_sec": 3.2 }` on any segment to stack two synchronized plays separated by a `4px` `#F8A41F` gold divider.
- **SFX Toolkit (`assets/sfx/`):**
  - `heartbeat_pulse.wav` — Cold-open tension
  - `tension_riser.wav` — Pre-drop build-up
  - `freeze_shutter_drop.wav` — Mid-air freeze-frame callouts
  - `sub_boom_impact.wav` — Spike kills & monster double blocks
  - `whoosh_whip.wav` — Whip-pan & speed-ramp cuts
  - `crowd_swell_roar.wav` — Dramatic victory/huddle lifts

---

## 5. Standing Brand & Overlay Rules
- **English-Only Overlays:** All headlines, callouts, athlete cards, and chapter flashes must be in **English** by default.
- **No Pill Badges / No `"MATCHDAY HIGHLIGHTS"`:** Keep `badge_enabled: false` — never render a top pill chip above the 2-line headline.
- **No Technical Specs:** Never display `30FPS`, `60FPS`, `120FPS`, `4K`, `1080p`, or `HDR` in any overlay text.
- **Safe Zones:** Top scrim + 2-line headline inside `Y = 8%–22%`; primary action inside `Y = 24%–76%`; athlete card inside `Y = 67%–74%`; club crest at bottom-left (`Y <= 81%`).
