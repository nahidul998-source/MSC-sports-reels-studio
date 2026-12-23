"""Deterministic Stage 4-7 FFmpeg Pro Sports reel renderer: multi-LUT grader, freeze-frame callouts, impact shake, split-screen, xfade whip cuts, athlete card, SFX mix, loudnorm & QC."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from render_title_overlay import render_chapter_flash_png, render_overlay, render_player_card_png, render_timed_title_png  # noqa: E402

MANIFEST_PATHS = [
    ROOT / "work/qc/20_12_manifest.json",
    ROOT / "work/qc/17_12_manifest.json",
]
PRESETS_PATH = ROOT / "presets/styles.json"
FFMPEG_FONT_ESC = "C\\:/Windows/Fonts/arial.ttf"

XFADE_MAP = {
    "whip_left": "slideleft",
    "whip_right": "slideright",
    "flash_white": "fadewhite",
}
XFADE_DUR_SEC = 0.12


def build_hlg_tonemap(desat: float = 0.0) -> str:
    return (
        "zscale=tin=arib-std-b67:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,"
        f"zscale=p=bt709,tonemap=tonemap=hable:desat={desat},zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
    )


def load_manifest_index() -> dict[str, dict]:
    by_path: dict[str, dict] = {}
    for mp in MANIFEST_PATHS:
        if not mp.is_file():
            continue
        data = json.loads(mp.read_text(encoding="utf-8"))
        for c in data.get("clips", []):
            by_path[str(Path(c["path"]).resolve())] = c
            by_path.setdefault(c["name"], c)
    return by_path


def probe_source(path: Path, manifest_idx: dict[str, dict]) -> dict:
    key = str(path.resolve())
    if key in manifest_idx:
        return manifest_idx[key]
    if path.name in manifest_idx:
        return manifest_idx[path.name]
    cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    info = json.loads(subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    streams = info["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    a = next((s for s in streams if s["codec_type"] == "audio" and s.get("codec_name") == "aac"), None)
    if a is None:
        a = next((s for s in streams if s["codec_type"] == "audio"), None)
    ct = str(v.get("color_transfer") or "")
    cp = str(v.get("color_primaries") or "")
    pf = str(v.get("pix_fmt") or "")
    return {
        "name": path.name,
        "path": str(path),
        "duration_sec": float(info.get("format", {}).get("duration") or v.get("duration") or 0.0),
        "is_hlg_hdr": ct == "arib-std-b67" or (cp == "bt2020" and "10le" in pf),
        "aac_stream_index": int(a["index"]) if a else 1,
    }


def resolve_source_path(source_str: str) -> Path:
    p = Path(source_str)
    if p.is_file():
        return p
    if (ROOT / source_str).is_file():
        return ROOT / source_str
    if (ROOT / "20-12" / p.name).is_file():
        return ROOT / "20-12" / p.name
    if (ROOT / "17 12" / p.name).is_file():
        return ROOT / "17 12" / p.name
    raise FileNotFoundError(f"Source video not found: {source_str}")


def build_grade_filters(preset_cfg: dict, is_hlg: bool) -> list[str]:
    grade = preset_cfg["color_grade"]
    desat = float(grade.get("tonemap_desat", 0.0))
    steps = [build_hlg_tonemap(desat) if is_hlg else "format=yuv420p"]
    lut_rel = grade.get("lut3d")
    if lut_rel:
        steps.append(f"lut3d={lut_rel.replace(chr(92), '/')}")
        cas_s = float(grade.get("cas_strength", 0.30))
        if cas_s > 0:
            steps.append(f"cas=strength={cas_s:.2f}")
    else:
        steps.append(f"eq=contrast={grade['eq_contrast']}:saturation={grade['eq_saturation']}:brightness={grade['eq_brightness']}")
        if grade.get("unsharp_luma_amount", 0) > 0:
            steps.append(f"unsharp=5:5:{grade['unsharp_luma_amount']}:5:5:0.0")
    return steps


def make_crop_with_shake(
    target_w: int,
    target_h: int,
    zoom: float,
    x_norm: float,
    y_norm: float,
    shake_t: float | None,
) -> list[str]:
    ov = 1.04 if shake_t is not None else 1.0
    w_s = int(round(target_w * zoom * ov))
    w_s += w_s % 2
    h_s = int(round(target_h * zoom * ov))
    h_s += h_s % 2

    if shake_t is not None:
        st = float(shake_t)
        st_end = st + 0.14
        sx = f"if(between(t\\,{st:.3f}\\,{st_end:.3f})\\,10*sin((t-{st:.3f})*190)*(1-(t-{st:.3f})/0.14)\\,0)"
        sy = f"if(between(t\\,{st:.3f}\\,{st_end:.3f})\\,9*cos((t-{st:.3f})*230)*(1-(t-{st:.3f})/0.14)\\,0)"
        cx = f"max(0\\,min(iw-{target_w}\\,(iw-{target_w})*{x_norm:.4f}+({sx})))"
        cy = f"max(0\\,min(ih-{target_h}\\,(ih-{target_h})*{y_norm:.4f}+({sy})))"
        crop_expr = f"crop={target_w}:{target_h}:'{cx}':'{cy}'"
    else:
        crop_expr = f"crop={target_w}:{target_h}:(iw-{target_w})*{x_norm:.4f}:(ih-{target_h})*{y_norm:.4f}"

    return [
        f"scale={w_s}:{h_s}:force_original_aspect_ratio=increase:flags=lanczos",
        crop_expr,
    ]


def render_split_pair_segment(
    idx: int,
    seg: dict,
    out_mkv: Path,
    target_fps: int,
    preset_cfg: dict,
    manifest_idx: dict[str, dict],
) -> tuple[int, float]:
    """Render a stacked 2-up vertical split-screen (1080x958 + 4px gold divider + 1080x958)."""
    pair = seg["split_pair"]
    top = pair["top"]
    bot = pair["bottom"]
    dur_target = float(pair["duration_sec"])
    seg_frames = max(1, int(round(dur_target * target_fps)))
    exact_dur = seg_frames / float(target_fps)

    top_src = resolve_source_path(top["source"])
    bot_src = resolve_source_path(bot["source"])
    top_meta = probe_source(top_src, manifest_idx)
    bot_meta = probe_source(bot_src, manifest_idx)

    def half_chain(in_idx: int, spec: dict, meta: dict, label: str) -> str:
        speed = float(spec.get("speed", 1.0))
        zoom = float(spec.get("zoom", 1.0))
        x_norm = max(0.0, min(1.0, float(spec.get("x_center_norm", 0.5))))
        y_norm = max(0.0, min(1.0, float(spec.get("y_center_norm", 0.5))))
        steps = make_crop_with_shake(1080, 958, zoom, x_norm, y_norm, None)
        steps.extend(build_grade_filters(preset_cfg, bool(meta["is_hlg_hdr"])))
        steps.extend([
            f"setpts=(1.0/{speed:.6f})*PTS",
            f"fps={target_fps}",
            "setsar=1",
            "setpts=PTS-STARTPTS",
            f"trim=end_frame={seg_frames}",
        ])
        return f"[{in_idx}:v:0]" + ",".join(steps) + f"[{label}]"

    top_in = float(top["src_in_sec"])
    bot_in = float(bot["src_in_sec"])
    top_raw = exact_dur * float(top.get("speed", 1.0)) + 0.5
    bot_raw = exact_dur * float(bot.get("speed", 1.0)) + 0.5

    top_aud_in = float(top.get("audio_src_in_sec", top_in))
    if top_aud_in + exact_dur > float(top_meta["duration_sec"]) - 0.05:
        top_aud_in = max(0.0, float(top_meta["duration_sec"]) - exact_dur - 0.05)

    fade_out_st = max(0.0, exact_dur - 0.035)
    fc = (
        f"{half_chain(0, top, top_meta, 'vtop')};"
        f"{half_chain(1, bot, bot_meta, 'vbot')};"
        f"color=c=0xF8A41F:s=1080x4:r={target_fps}:d={exact_dur:.6f}[div];"
        f"[vtop][div][vbot]vstack=inputs=3,format=yuv420p,setsar=1[vout];"
        f"[2:{int(top_meta['aac_stream_index'])}]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"highpass=f=80,atrim=0:{exact_dur:.6f},asetpts=PTS-STARTPTS,"
        f"afade=t=in:st=0:d=0.035,afade=t=out:st={fade_out_st:.6f}:d=0.035[aout]"
    )

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{top_in:.3f}", "-t", f"{top_raw:.3f}", "-i", str(top_src),
        "-ss", f"{bot_in:.3f}", "-t", f"{bot_raw:.3f}", "-i", str(bot_src),
        "-ss", f"{top_aud_in:.3f}", "-t", f"{exact_dur + 0.25:.3f}", "-i", str(top_src),
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "[aout]",
        "-frames:v", str(seg_frames),
        "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(out_mkv),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)
    return seg_frames, exact_dur


def _build_atempo_chain(tempo: float) -> list[str]:
    """Decompose any positive tempo into FFmpeg atempo stages in [0.5, 2.0]."""
    stages: list[str] = []
    t = max(0.25, min(4.0, float(tempo)))
    while t < 0.5 - 1e-6:
        stages.append("atempo=0.5")
        t /= 0.5
    while t > 2.0 + 1e-6:
        stages.append("atempo=2.0")
        t /= 2.0
    if abs(t - 1.0) > 1e-3:
        stages.append(f"atempo={t:.4f}")
    return stages


def render_single_part(
    src_path: Path,
    meta: dict,
    src_in: float,
    raw_dur: float,
    speed: float,
    zoom: float,
    x_norm: float,
    y_norm: float,
    seg_frames: int,
    target_fps: int,
    preset_cfg: dict,
    out_mkv: Path,
    flash_t: float | None = None,
    shake_t: float | None = None,
    audio_in: float | None = None,
    x_end_norm: float | None = None,
    y_end_norm: float | None = None,
    zoom_end: float | None = None,
    audio_tempo: float | None = None,
    audio_src_path: Path | None = None,
    audio_meta: dict | None = None,
) -> float:
    exact_dur = seg_frames / float(target_fps)
    a_path = src_path if audio_src_path is None else audio_src_path
    a_meta = meta if audio_meta is None else audio_meta
    a_src_dur = float(a_meta["duration_sec"])
    aac_idx = int(a_meta["aac_stream_index"])
    a_in = src_in if audio_in is None else float(audio_in)

    has_pan = (
        (x_end_norm is not None and abs(float(x_end_norm) - x_norm) > 1e-4)
        or (y_end_norm is not None and abs(float(y_end_norm) - y_norm) > 1e-4)
    )
    has_zoom_anim = zoom_end is not None and abs(float(zoom_end) - zoom) > 1e-4

    # IMPORTANT: apply shake / animated pan / zoompan AFTER setpts/fps so `t` / `in` match segment output time!
    if has_zoom_anim:
        z0 = float(zoom)
        z1 = float(zoom_end)
        xf = x_norm if x_end_norm is None else float(x_end_norm)
        yf = y_norm if y_end_norm is None else float(y_end_norm)
        denom = max(1, seg_frames - 1)
        z_expr = f"{z0:.4f}+({z1 - z0:.4f})*(0.5-0.5*cos(PI*min(1\\,max(0\\,(in-1)/{denom}))))"
        v_steps = [
            f"scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos",
            f"crop=2160:3840:(iw-2160)*{x_norm:.4f}:(ih-3840)*{y_norm:.4f}",
            *build_grade_filters(preset_cfg, bool(meta["is_hlg_hdr"])),
            f"setpts=(1.0/{speed:.6f})*PTS",
            f"fps={target_fps}",
            f"zoompan=z='{z_expr}':x='(iw-iw/zoom)*{xf:.4f}':y='(ih-ih/zoom)*{yf:.4f}':d=1:s=2160x3840:fps={target_fps}",
            "scale=1080:1920:flags=lanczos",
        ]
    elif has_pan:
        x1 = x_norm if x_end_norm is None else float(x_end_norm)
        y1 = y_norm if y_end_norm is None else float(y_end_norm)
        w_s = int(round(1080 * zoom))
        w_s += w_s % 2
        h_s = int(round(1920 * zoom))
        h_s += h_s % 2
        ease = f"(0.5-0.5*cos(PI*min(1\\,t/{max(0.05, exact_dur):.4f})))"
        cx = f"max(0\\,min(iw-1080\\,(iw-1080)*({x_norm:.4f}+({x1 - x_norm:.4f})*{ease})))"
        cy = f"max(0\\,min(ih-1920\\,(ih-1920)*({y_norm:.4f}+({y1 - y_norm:.4f})*{ease})))"
        v_steps = [
            f"scale={w_s}:{h_s}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos",
            *build_grade_filters(preset_cfg, bool(meta["is_hlg_hdr"])),
            f"setpts=(1.0/{speed:.6f})*PTS",
            f"fps={target_fps}",
            f"crop=1080:1920:'{cx}':'{cy}'",
        ]
    elif shake_t is not None:
        # Scale up first with overscan, grade, retime to target_fps, then apply time-accurate shake crop!
        ov = 1.04
        w_s = int(round(1080 * zoom * ov))
        w_s += w_s % 2
        h_s = int(round(1920 * zoom * ov))
        h_s += h_s % 2
        st = float(shake_t)
        st_end = st + 0.14
        sx = f"if(between(t\\,{st:.3f}\\,{st_end:.3f})\\,10*sin((t-{st:.3f})*190)*(1-(t-{st:.3f})/0.14)\\,0)"
        sy = f"if(between(t\\,{st:.3f}\\,{st_end:.3f})\\,9*cos((t-{st:.3f})*230)*(1-(t-{st:.3f})/0.14)\\,0)"
        cx = f"max(0\\,min(iw-1080\\,(iw-1080)*{x_norm:.4f}+({sx})))"
        cy = f"max(0\\,min(ih-1920\\,(ih-1920)*{y_norm:.4f}+({sy})))"
        v_steps = [
            f"scale={w_s}:{h_s}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos",
            *build_grade_filters(preset_cfg, bool(meta["is_hlg_hdr"])),
            f"setpts=(1.0/{speed:.6f})*PTS",
            f"fps={target_fps}",
            f"crop=1080:1920:'{cx}':'{cy}'",
        ]
    else:
        v_steps = [
            *make_crop_with_shake(1080, 1920, zoom, x_norm, y_norm, None),
            *build_grade_filters(preset_cfg, bool(meta["is_hlg_hdr"])),
            f"setpts=(1.0/{speed:.6f})*PTS",
            f"fps={target_fps}",
        ]

    if flash_t is not None:
        ft = float(flash_t)
        ft_end = ft + 0.07
        v_steps.append(
            f"eq=brightness='if(between(t\\,{ft:.3f}\\,{ft_end:.3f})\\,0.18*(1-(t-{ft:.3f})/0.07)\\,0)':eval=frame"
        )

    v_steps.extend(["setsar=1", "setpts=PTS-STARTPTS"])
    v_filter = "[0:v:0]" + ",".join(v_steps) + "[vout]"

    # Audio stretch / coverage guard so ultra-slow-mo clips never hit dead silence at the tail
    eff_tempo = float(audio_tempo) if audio_tempo is not None else 1.0
    needed_raw_a = exact_dur * eff_tempo + 0.15
    if a_in + needed_raw_a > a_src_dur - 0.05:
        a_in = max(0.0, a_src_dur - needed_raw_a - 0.05)
    avail_a = max(0.2, a_src_dur - a_in - 0.05)
    if (avail_a / eff_tempo) < exact_dur + 0.05:
        eff_tempo = max(0.25, avail_a / (exact_dur + 0.15))

    a_chain = [
        "aresample=48000",
        "aformat=sample_fmts=fltp:channel_layouts=stereo",
        "highpass=f=80",
    ]
    if eff_tempo < 0.999 or eff_tempo > 1.001:
        a_chain.extend(_build_atempo_chain(eff_tempo))
        if eff_tempo < 0.7:
            a_chain.append("lowpass=f=6000")
    fade_out_st = max(0.0, exact_dur - 0.03)
    a_chain.extend([
        f"atrim=0:{exact_dur:.6f}",
        "asetpts=PTS-STARTPTS",
        "afade=t=in:st=0:d=0.025",
        f"afade=t=out:st={fade_out_st:.6f}:d=0.025",
    ])
    a_filter = f"[1:{aac_idx}]" + ",".join(a_chain) + "[aout]"

    a_read_dur = min(a_src_dur - a_in, max(exact_dur, needed_raw_a) + 0.35)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{src_in:.3f}", "-t", f"{raw_dur + 0.35:.3f}", "-i", str(src_path),
        "-ss", f"{a_in:.3f}", "-t", f"{max(0.5, a_read_dur):.3f}", "-i", str(a_path),
        "-filter_complex", f"{v_filter};{a_filter}",
        "-map", "[vout]", "-map", "[aout]",
        "-frames:v", str(seg_frames),
        "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(out_mkv),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)
    return exact_dur


def render_segment(
    idx: int,
    seg: dict,
    out_mkv: Path,
    target_fps: int,
    preset_cfg: dict,
    manifest_idx: dict[str, dict],
) -> tuple[int, float]:
    if "split_pair" in seg:
        return render_split_pair_segment(idx, seg, out_mkv, target_fps, preset_cfg, manifest_idx)

    src_path = resolve_source_path(seg["source"])
    meta = probe_source(src_path, manifest_idx)
    src_in = float(seg["src_in_sec"])
    src_out = float(seg["src_out_sec"])
    speed = float(seg.get("speed", 1.0))
    zoom = float(seg.get("zoom", 1.0))
    kfs = seg.get("crop_x_keyframes") or []
    x_norm = max(0.0, min(1.0, float(kfs[0].get("x_center_norm", 0.5)) if kfs else 0.5))
    y_norm = max(0.0, min(1.0, float(seg.get("y_center_norm", kfs[0].get("y_center_norm", 0.5) if kfs else 0.5))))

    freeze_at = seg.get("freeze_at_sec")
    freeze_dur = float(seg.get("freeze_dur_sec", 0.0))
    if freeze_at is not None and freeze_dur > 0:
        f_at = float(freeze_at)
        raw_freeze_t = src_in + f_at * speed
        pre_frames = max(1, int(round(f_at * target_fps)))
        frz_frames = max(1, int(round(freeze_dur * target_fps)))
        post_raw_dur = max(0.15, src_out - raw_freeze_t)
        post_frames = max(1, int(round((post_raw_dur / speed) * target_fps)))

        tmp_dir = Path(tempfile.mkdtemp(prefix=f"frz_{idx}_"))
        try:
            pre_mkv = tmp_dir / "pre.mkv"
            frz_mkv = tmp_dir / "frz.mkv"
            post_mkv = tmp_dir / "post.mkv"

            render_single_part(
                src_path, meta, src_in, raw_freeze_t - src_in, speed, zoom, x_norm, y_norm,
                pre_frames, target_fps, preset_cfg, pre_mkv,
                flash_t=None, shake_t=None, audio_in=float(seg.get("audio_src_in_sec", src_in)),
            )

            # Extract & grade exact apex frame, apply spotlight focus + optional callout overlay
            frz_exact_dur = frz_frames / float(target_fps)
            vf_frz = (
                ",".join([
                    *make_crop_with_shake(1080, 1920, zoom, x_norm, y_norm, None),
                    *build_grade_filters(preset_cfg, bool(meta["is_hlg_hdr"])),
                    "eq=contrast=1.08:brightness=-0.04:saturation=1.04",
                    "setsar=1",
                ])
            )
            callout_txt = seg.get("freeze_callout")
            if callout_txt:
                callout_png = tmp_dir / "callout.png"
                render_chapter_flash_png(str(callout_txt), callout_png)
                cmd_frz = [
                    "ffmpeg", "-y", "-v", "error",
                    "-ss", f"{raw_freeze_t:.3f}", "-i", str(src_path),
                    "-loop", "1", "-i", str(callout_png),
                    "-f", "lavfi", "-t", f"{frz_exact_dur:.6f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-filter_complex", f"[0:v:0]{vf_frz}[vf];[vf][1:v:0]overlay=0:0:format=auto[vout]",
                    "-map", "[vout]", "-map", "2:a:0",
                    "-frames:v", str(frz_frames), "-r", str(target_fps),
                    "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
                    "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
                    str(frz_mkv),
                ]
            else:
                cmd_frz = [
                    "ffmpeg", "-y", "-v", "error",
                    "-ss", f"{raw_freeze_t:.3f}", "-i", str(src_path),
                    "-f", "lavfi", "-t", f"{frz_exact_dur:.6f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-vf", vf_frz,
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-frames:v", str(frz_frames), "-r", str(target_fps),
                    "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
                    "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
                    str(frz_mkv),
                ]
            subprocess.run(cmd_frz, cwd=ROOT, check=True)

            post_flash = seg.get("impact_flash_at_sec")
            post_shake = seg.get("impact_shake_at_sec")
            render_single_part(
                src_path, meta, raw_freeze_t, post_raw_dur, speed, zoom, x_norm, y_norm,
                post_frames, target_fps, preset_cfg, post_mkv,
                flash_t=post_flash, shake_t=post_shake, audio_in=raw_freeze_t,
            )

            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-i", str(pre_mkv), "-i", str(frz_mkv), "-i", str(post_mkv),
                    "-filter_complex", "[0:v:0][0:a:0][1:v:0][1:a:0][2:v:0][2:a:0]concat=n=3:v=1:a=1[vcat][acat]",
                    "-map", "[vcat]", "-map", "[acat]",
                    "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
                    "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
                    str(out_mkv),
                ],
                cwd=ROOT, check=True,
            )
            tot_frames = pre_frames + frz_frames + post_frames
            return tot_frames, tot_frames / float(target_fps)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    raw_dur = src_out - src_in
    if raw_dur <= 0:
        raise ValueError(f"Segment {idx} invalid range {src_in}..{src_out}")
    seg_frames = max(1, int(round((raw_dur / speed) * target_fps)))
    a_src_override = resolve_source_path(seg["audio_source"]) if seg.get("audio_source") else None
    a_meta_override = probe_source(a_src_override, manifest_idx) if a_src_override else None
    exact_dur = render_single_part(
        src_path, meta, src_in, raw_dur, speed, zoom, x_norm, y_norm,
        seg_frames, target_fps, preset_cfg, out_mkv,
        flash_t=seg.get("impact_flash_at_sec"),
        shake_t=seg.get("impact_shake_at_sec"),
        audio_in=float(seg.get("audio_src_in_sec", src_in)),
        x_end_norm=seg.get("x_end_norm"),
        y_end_norm=seg.get("y_end_norm"),
        zoom_end=seg.get("zoom_end"),
        audio_tempo=seg.get("audio_tempo"),
        audio_src_path=a_src_override,
        audio_meta=a_meta_override,
    )
    return seg_frames, exact_dur


def concat_segments_with_transitions(
    seg_files: list[Path],
    seg_durs: list[float],
    edl_clips: list[dict],
    concat_mkv: Path,
) -> float:
    """Concatenate segments, using xfade + matched acrossfade when transition_out is specified."""
    if len(seg_files) == 1:
        shutil.copy2(seg_files[0], concat_mkv)
        return seg_durs[0]

    has_trans = any(edl_clips[i].get("transition_out") in XFADE_MAP for i in range(len(seg_files) - 1))
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for sf in seg_files:
        cmd.extend(["-i", str(sf)])

    if not has_trans:
        labels = "".join(f"[{i}:v:0][{i}:a:0]" for i in range(len(seg_files)))
        fc = labels + f"concat=n={len(seg_files)}:v=1:a=1[vcat][acat]"
        total_dur = sum(seg_durs)
    else:
        v_prev = "[0:v:0]"
        a_prev = "[0:a:0]"
        running_dur = seg_durs[0]
        parts = []
        for i in range(1, len(seg_files)):
            t_key = edl_clips[i - 1].get("transition_out")
            v_out = f"[vx{i}]" if i < len(seg_files) - 1 else "[vcat]"
            a_out = f"[ax{i}]" if i < len(seg_files) - 1 else "[acat]"
            if t_key in XFADE_MAP:
                td = XFADE_DUR_SEC
                offset = max(0.0, running_dur - td)
                parts.append(f"{v_prev}[{i}:v:0]xfade=transition={XFADE_MAP[t_key]}:duration={td:.3f}:offset={offset:.6f}{v_out}")
                parts.append(f"{a_prev}[{i}:a:0]acrossfade=d={td:.3f}:c1=tri:c2=tri{a_out}")
                running_dur = running_dur + seg_durs[i] - td
            else:
                parts.append(f"{v_prev}{a_prev}[{i}:v:0][{i}:a:0]concat=n=2:v=1:a=1{v_out}{a_out}")
                running_dur = running_dur + seg_durs[i]
            v_prev = v_out
            a_prev = a_out
        fc = ";".join(parts)
        total_dur = running_dur

    cmd.extend([
        "-filter_complex", fc,
        "-map", "[vcat]", "-map", "[acat]",
        "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(concat_mkv),
    ])
    subprocess.run(cmd, cwd=ROOT, check=True)
    return total_dur


def build_sfx_mix_graph(audio_cfg: dict, total_dur: float, first_sfx_input_idx: int) -> tuple[list[str], str]:
    cues = audio_cfg.get("sfx_cues") or []
    court_gain_db = float(audio_cfg.get("court_audio_gain_db", 0.0))

    extra_inputs: list[str] = []
    valid_cues: list[dict] = []
    for cue in cues:
        sfx_path = ROOT / cue["file"]
        if sfx_path.is_file():
            extra_inputs.extend(["-i", str(sfx_path)])
            valid_cues.append(cue)
        else:
            print(f"  WARN: missing SFX cue {sfx_path}, skipping")

    vo_cfg = audio_cfg.get("voiceover") or {}
    vo_path = (ROOT / vo_cfg["file"]) if vo_cfg.get("file") else None
    has_vo = bool(vo_path and vo_path.is_file())
    if vo_cfg.get("file") and not has_vo:
        print(f"  WARN: missing voiceover file {vo_path}, skipping")

    fade_out_st = max(0.0, total_dur - 0.12)
    chains: list[str] = []
    if not valid_cues:
        bed_label = "[abed]" if has_vo else "[amixed]"
        if has_vo:
            chains.append(f"[0:a:0]volume={court_gain_db:.1f}dB{bed_label}")
        else:
            chains.append(
                f"[0:a:0]volume={court_gain_db:.1f}dB,"
                f"afade=t=in:st=0:d=0.05,afade=t=out:st={fade_out_st:.6f}:d=0.12[amixed]"
            )
    else:
        chains.append(f"[0:a:0]volume={court_gain_db:.1f}dB[acourt]")
        mix_labels = ["[acourt]"]
        for i, cue in enumerate(valid_cues):
            in_idx = first_sfx_input_idx + i
            delay_ms = max(0, int(round(float(cue["at_sec"]) * 1000)))
            gain_db = float(cue.get("gain_db", 0.0))
            lbl = f"[sfx{i}]"
            chains.append(
                f"[{in_idx}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"adelay={delay_ms}|{delay_ms},volume={gain_db:.1f}dB{lbl}"
            )
            mix_labels.append(lbl)

        if has_vo:
            chains.append(
                "".join(mix_labels)
                + f"amix=inputs={len(mix_labels)}:duration=first:normalize=0:dropout_transition=0[abed]"
            )
        else:
            chains.append(
                "".join(mix_labels)
                + f"amix=inputs={len(mix_labels)}:duration=first:normalize=0:dropout_transition=0,"
                + f"afade=t=in:st=0:d=0.05,afade=t=out:st={fade_out_st:.6f}:d=0.12[amixed]"
            )

    if has_vo and vo_path is not None:
        vo_in_idx = first_sfx_input_idx + len(valid_cues)
        extra_inputs.extend(["-i", str(vo_path)])
        vo_gain_db = float(vo_cfg.get("gain_db", 2.0))
        bed_gain_db = float(vo_cfg.get("bed_gain_db", -3.0))
        chains.append(
            f"[{vo_in_idx}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={vo_gain_db:.1f}dB,asplit=2[avo_sc][avo_mix]"
        )
        chains.append(
            f"[abed]volume={bed_gain_db:.1f}dB[abed_pre]"
        )
        chains.append(
            "[abed_pre][avo_sc]sidechaincompress=threshold=0.02:ratio=6:attack=25:release=320:makeup=1[abed_duck]"
        )
        chains.append(
            "[abed_duck][avo_mix]amix=inputs=2:duration=first:normalize=0:dropout_transition=0,"
            f"afade=t=in:st=0:d=0.05,afade=t=out:st={fade_out_st:.6f}:d=0.12[amixed]"
        )

    return extra_inputs, ";".join(chains)


def measure_loudnorm(concat_mkv: Path, audio_cfg: dict, total_dur: float) -> dict:
    extra_inputs, mix_graph = build_sfx_mix_graph(audio_cfg, total_dur, first_sfx_input_idx=1)
    fc = (
        f"{mix_graph};"
        "[amixed]acompressor=threshold=-16dB:ratio=2.5:attack=5:release=60,"
        "loudnorm=I=-14:TP=-1.8:LRA=7:print_format=json[anull]"
    )
    cmd = ["ffmpeg", "-v", "info", "-i", str(concat_mkv), *extra_inputs, "-filter_complex", fc, "-map", "[anull]", "-f", "null", "-"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    m = re.search(r"\{\s*\"input_i\"\s*:.*?\}", proc.stderr, re.DOTALL)
    if not m:
        raise RuntimeError(f"Failed to parse loudnorm JSON from ffmpeg stderr:\n{proc.stderr[-800:]}")
    return json.loads(m.group(0))


def run_qc(final_mp4: Path, edl: dict, preset_cfg: dict, reel_id: str) -> dict:
    probe_cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(final_mp4)]
    info = json.loads(subprocess.run(probe_cmd, cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next(s for s in info["streams"] if s["codec_type"] == "audio")
    fmt = info["format"]

    w, h = int(v["width"]), int(v["height"])
    pix_fmt = v.get("pix_fmt")
    r_fps = float(Fraction(v["r_frame_rate"]))
    avg_fps = float(Fraction(v["avg_frame_rate"]))
    dur = float(fmt["duration"])
    bitrate_mbps = round(float(fmt["bit_rate"]) / 1_000_000.0, 2)
    sample_rate = int(a["sample_rate"])

    bd = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(final_mp4), "-vf", "blackdetect=d=0.05:pix_th=0.10", "-an", "-f", "null", "-"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    ).stderr
    black_events = [
        {"start": float(m.group(1)), "end": float(m.group(2)), "duration": float(m.group(3))}
        for m in re.finditer(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)", bd)
    ]
    trailing_black = [e for e in black_events if e["end"] >= dur - 0.15 or e["start"] >= dur - 0.25]

    fd = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(final_mp4), "-vf", "freezedetect=n=-60dB:d=1.5", "-an", "-f", "null", "-"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    ).stderr
    freeze_events = re.findall(r"freeze_duration:\s*([\d.]+)", fd)

    eb = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(final_mp4), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    ).stderr
    summary_idx = eb.rfind("Summary:")
    eb_sum = eb[summary_idx:] if summary_idx != -1 else eb[-600:]
    m_i = re.search(r"I:\s*([-\d.]+)\s*LUFS", eb_sum)
    m_tp = re.search(r"Peak:\s*([-\d.]+)\s*dBFS", eb_sum)
    lufs_i = float(m_i.group(1)) if m_i else None
    true_peak_db = float(m_tp.group(1)) if m_tp else None

    qc_sheet = ROOT / f"work/qc/{reel_id}_contact_sheet.png"
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"qc_{reel_id}_"))
    try:
        start_t = min(0.15, dur * 0.03)
        end_t = max(start_t, dur - min(0.15, dur * 0.03))
        step = (end_t - start_t) / 15.0
        for i in range(16):
            ts = round(start_t + i * step, 2)
            fout = tmp_dir / f"f_{i:02d}.jpg"
            vf = (
                "scale=270:480:flags=lanczos,"
                f"drawtext=fontfile='{FFMPEG_FONT_ESC}':text='{ts:.2f}s':"
                "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.70"
            )
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(final_mp4), "-frames:v", "1", "-vf", vf, "-q:v", "2", str(fout)],
                cwd=ROOT, check=True,
            )
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-framerate", "1", "-i", str(tmp_dir / "f_%02d.jpg"),
             "-vf", "tile=4x4:padding=4:margin=4:color=0x111111", "-frames:v", "1", str(qc_sheet)],
            cwd=ROOT, check=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    thresh = preset_cfg["qc_thresholds"]
    dur_bounds = preset_cfg["duration_sec"]
    checks = {
        "resolution_1080x1920": (w == 1080 and h == 1920),
        "pix_fmt_yuv420p": (pix_fmt == "yuv420p"),
        "cfr_match": (abs(r_fps - avg_fps) < 0.05 and abs(r_fps - edl["output"]["fps"]) < 0.05),
        "duration_in_bounds": (dur_bounds["min"] <= dur <= dur_bounds["max"]),
        "bitrate_ok": (bitrate_mbps >= thresh["min_bitrate_mbps"]),
        "audio_48khz": (sample_rate == 48000),
        "zero_trailing_black": (len(trailing_black) == 0),
        "zero_unintended_freeze": (len(freeze_events) == 0),
        "lufs_in_target": (lufs_i is not None and abs(lufs_i - (-14.0)) <= thresh["lufs_tolerance"]),
        "true_peak_ok": (true_peak_db is not None and true_peak_db <= -0.9),
    }

    return {
        "passed": all(checks.values()),
        "checks": checks,
        "telemetry": {
            "width": w,
            "height": h,
            "pix_fmt": pix_fmt,
            "r_fps": round(r_fps, 3),
            "avg_fps": round(avg_fps, 3),
            "duration_sec": round(dur, 3),
            "bitrate_mbps": bitrate_mbps,
            "audio_sample_rate": sample_rate,
            "integrated_lufs": lufs_i,
            "sample_peak_dbfs": true_peak_db,
            "black_events": black_events,
            "freeze_events_count": len(freeze_events),
            "qc_contact_sheet": str(qc_sheet),
        },
    }


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/render_reel.py <edl.json> [--reuse-concat]")
        return 1

    edl_path = Path(sys.argv[1])
    reuse_concat = "--reuse-concat" in sys.argv[2:]
    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    presets_cfg = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
    reel_id = edl["reel_id"]
    preset_name = edl["preset"]
    preset_cfg = presets_cfg["presets"][preset_name]
    target_fps = int(edl["output"]["fps"])

    manifest_idx = load_manifest_index()
    export_dir = ROOT / f"exports/{reel_id}"
    export_dir.mkdir(parents=True, exist_ok=True)
    concat_mkv = ROOT / f"work/{reel_id}_concat.mkv"

    if reuse_concat and concat_mkv.is_file():
        probe_out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(concat_mkv)],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.strip()
        total_dur = float(probe_out)
        print(f"=== Re-compositing Reel: {reel_id} from cached {concat_mkv.name} ({total_dur:.3f}s) ===")
    else:
        seg_dir = ROOT / f"work/segments/{reel_id}"
        if seg_dir.is_dir():
            shutil.rmtree(seg_dir, ignore_errors=True)
        seg_dir.mkdir(parents=True, exist_ok=True)

        print(f"=== Rendering Reel: {reel_id} (preset={preset_name}, fps={target_fps}) ===")
        seg_files: list[Path] = []
        seg_durs: list[float] = []
        for idx, seg in enumerate(edl["clips"]):
            seg_mkv = seg_dir / f"seg_{idx:02d}.mkv"
            frames, dur = render_segment(idx, seg, seg_mkv, target_fps, preset_cfg, manifest_idx)
            seg_files.append(seg_mkv)
            seg_durs.append(dur)
            tag = seg.get("tag", f"seg_{idx:02d}")
            print(f"  seg_{idx:02d} ({tag}): {frames} frames ({dur:.3f}s)")

        total_dur = concat_segments_with_transitions(seg_files, seg_durs, edl["clips"], concat_mkv)
        print(f"  Concatenated master intermediate: {concat_mkv} ({total_dur:.3f}s)")

    # Stage 5: Overlay + Optional Chapter Flash + Optional Athlete Lower-Third + SFX + Loudnorm
    overlay_png = render_overlay(edl_path)
    extra_inputs = ["-i", str(overlay_png)]
    v_parts = ["[0:v:0][1:v:0]overlay=0:0:format=auto"]
    next_in_idx = 2

    timed_titles = edl.get("timed_titles") or []
    for ti, tt in enumerate(timed_titles):
        t_png = ROOT / f"work/qc/{reel_id}_title_{ti:02d}.png"
        render_timed_title_png(
            str(tt.get("line1", "")),
            str(tt.get("line2", "")),
            list(tt.get("accent_words") or []),
            t_png,
        )
        extra_inputs.extend(["-i", str(t_png)])
        t1, t2 = float(tt["start_sec"]), float(tt["end_sec"])
        prev = f"[vt{next_in_idx}]"
        v_parts[-1] += prev
        v_parts.append(f"{prev}[{next_in_idx}:v:0]overlay=0:0:format=auto:enable='between(t\\,{t1:.3f}\\,{t2:.3f})'")
        next_in_idx += 1
    if timed_titles:
        print(f"  Rendered {len(timed_titles)} timed action title overlay PNG(s)")

    ch_flash = edl.get("chapter_flash")
    if ch_flash and ch_flash.get("text"):
        flash_png = ROOT / f"work/qc/{reel_id}_flash.png"
        render_chapter_flash_png(str(ch_flash["text"]), flash_png)
        extra_inputs.extend(["-i", str(flash_png)])
        t1, t2 = float(ch_flash["start_sec"]), float(ch_flash["end_sec"])
        prev = f"[vt{next_in_idx}]"
        v_parts[-1] += prev
        v_parts.append(f"{prev}[{next_in_idx}:v:0]overlay=0:0:format=auto:enable='between(t\\,{t1:.3f}\\,{t2:.3f})'")
        next_in_idx += 1

    card = edl.get("player_card")
    if card and card.get("name"):
        card_png = ROOT / f"work/qc/{reel_id}_card.png"
        render_player_card_png(str(card.get("number", "")), str(card["name"]), str(card.get("role", "MULTIFABS SC")), card_png)
        extra_inputs.extend(["-i", str(card_png)])
        c1, c2 = float(card.get("start_sec", 0.3)), float(card.get("end_sec", 3.0))
        prev = f"[vt{next_in_idx}]"
        v_parts[-1] += prev
        v_parts.append(f"{prev}[{next_in_idx}:v:0]overlay=0:0:format=auto:enable='between(t\\,{c1:.3f}\\,{c2:.3f})'")
        next_in_idx += 1

    v_parts[-1] += "[vout]"
    v_graph = ";".join(v_parts)

    audio_cfg = edl.get("audio") or {}
    ln = measure_loudnorm(concat_mkv, audio_cfg, total_dur)
    print(f"  Loudnorm Pass 1: input_i={ln['input_i']} LUFS, input_tp={ln['input_tp']} dBTP")

    sfx_inputs, mix_graph = build_sfx_mix_graph(audio_cfg, total_dur, first_sfx_input_idx=next_in_idx)
    extra_inputs.extend(sfx_inputs)

    final_mp4 = export_dir / "final_9x16.mp4"
    fc_final = (
        f"{v_graph};"
        f"{mix_graph};"
        "[amixed]acompressor=threshold=-16dB:ratio=2.5:attack=5:release=60,"
        f"loudnorm=I=-14:TP=-1.8:LRA=7:"
        f"measured_I={ln['input_i']}:measured_TP={ln['input_tp']}:"
        f"measured_LRA={ln['input_lra']}:measured_thresh={ln['input_thresh']}:"
        f"offset={ln['target_offset']}:linear=true:print_format=summary,"
        "aresample=48000[aout]"
    )
    cmd_final = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(concat_mkv),
        *extra_inputs,
        "-filter_complex", fc_final,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.2", "-pix_fmt", "yuv420p",
        "-b:v", "10M", "-minrate", "8.5M", "-maxrate", "12M", "-bufsize", "20M",
        "-r", str(target_fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(final_mp4),
    ]
    subprocess.run(cmd_final, cwd=ROOT, check=True)
    print(f"  Final MP4 exported: {final_mp4}")

    cover_sec = float(edl.get("cover_sec", total_dur * 0.45))
    cover_sec = max(0.05, min(cover_sec, total_dur - 0.05))
    cover_jpg = export_dir / "cover.jpg"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{cover_sec:.3f}", "-i", str(final_mp4), "-frames:v", "1", "-q:v", "2", str(cover_jpg)],
        cwd=ROOT, check=True,
    )
    print(f"  Cover extracted @ {cover_sec:.2f}s: {cover_jpg}")

    qc = run_qc(final_mp4, edl, preset_cfg, reel_id)
    src_clips = set()
    for c in edl["clips"]:
        if "split_pair" in c:
            src_clips.add(Path(c["split_pair"]["top"]["source"]).name)
            src_clips.add(Path(c["split_pair"]["bottom"]["source"]).name)
        else:
            src_clips.add(Path(c["source"]).name)
    metadata = {
        "reel_id": reel_id,
        "preset": preset_name,
        "match": edl.get("match_label", "Multifabs Sporting Club vs Bangladesh Army — Final (2026-12-20)"),
        "edl_path": str(edl_path),
        "title_overlay": edl.get("title_overlay"),
        "timed_titles": edl.get("timed_titles", []),
        "source_clips": sorted(src_clips),
        "sfx_cues": audio_cfg.get("sfx_cues", []),
        "cover_sec": cover_sec,
        "qc": qc,
    }
    meta_path = export_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== QC REPORT ===")
    for k, ok in qc["checks"].items():
        print(f"  {k:<24}: {'PASS' if ok else 'FAIL'}")
    print("  Telemetry:", json.dumps(qc["telemetry"]))
    if not qc["passed"]:
        print("QC FAILED!")
        return 2
    print("QC PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
