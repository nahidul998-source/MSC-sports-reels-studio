"""Cleanly slice and align Google AI Studio Gemini 2.5 Pro TTS (Algenib) onto the 59.67s Grand Final reel."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_WAV = ROOT / "work/audio/algenib_raw.wav"
OUT_WAV = ROOT / "work/audio/20261220_army_vs_msclub_grand_final_60s_vo.wav"
TOTAL_DUR_SEC = 59.67

# (target_at_sec, src_start_sec, src_end_sec, tempo, label)
# Every slice starts/ends on exact verified silencedetect gaps in algenib_raw.wav
ALIGN_CUES: list[tuple[float, float, float, float, str]] = [
    (0.15,  4.79,  9.85, 1.00, "Multifabs Sporting Club... against Bangladesh Army."),
    (5.42, 13.10, 16.01, 1.00, "and smash right through the wall!"),
    (8.60, 16.72, 21.80, 1.06, "Pure power. Number twenty-two... hanging in the air."),
    (13.70, 24.64, 27.52, 1.00, "A thunderous, sky-high kill!"),
    (17.60, 27.95, 33.08, 1.00, "Defense locked in... shut down by a monster double block!"),
    (24.80, 33.69, 40.31, 1.00, "Grand Final intensity. Every inch of the net... earned in grit."),
    (32.50, 40.96, 46.05, 1.00, "Feel that roar. Pure fire. Pure brotherhood."),
    (39.00, 46.64, 51.90, 1.00, "Dive for every ball. Never back down. Never give up."),
    (45.10, 52.47, 59.78, 1.14, "When the final whistle blows... respect across the net, and pride that never fades."),
    (51.90, 60.29, 68.53, 1.09, "Victory Day Volleyball, twenty twenty-six. Multifabs Sporting Club... proud runners-up."),
]


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def main() -> int:
    if not RAW_WAV.is_file():
        print(f"ERROR: Missing raw Algenib WAV: {RAW_WAV}")
        return 1

    tmp_dir = Path(tempfile.mkdtemp(prefix="algenib_align_"))
    try:
        segs: list[tuple[int, float, float, Path, str]] = []
        print("=== ALGENIB ALIGNMENT TABLE ===")
        for i, (at_s, t0, t1, tempo, label) in enumerate(ALIGN_CUES):
            raw_dur = t1 - t0
            out_seg = tmp_dir / f"seg_{i:02d}.wav"
            # Transparent broadcast polish ONLY: zero pitch shift, zero artificial echo!
            af_parts = [
                "aresample=48000",
                "aformat=sample_fmts=fltp:channel_layouts=stereo",
                "highpass=f=60",
                "acompressor=threshold=-18dB:ratio=2.5:attack=6:release=90:makeup=1.5",
            ]
            if abs(tempo - 1.0) > 1e-3:
                af_parts.append(f"atempo={tempo:.4f}")
            est_dur = raw_dur / tempo
            fade_out_st = max(0.0, est_dur - 0.03)
            af_parts.extend([
                "afade=t=in:st=0:d=0.015",
                f"afade=t=out:st={fade_out_st:.4f}:d=0.025",
            ])
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-ss", f"{t0:.3f}", "-t", f"{raw_dur:.3f}", "-i", str(RAW_WAV),
                    "-af", ",".join(af_parts),
                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
                    str(out_seg),
                ],
                check=True,
            )
            dur = probe_duration(out_seg)
            nxt = ALIGN_CUES[i + 1][0] if i + 1 < len(ALIGN_CUES) else TOTAL_DUR_SEC
            margin = nxt - (at_s + dur)
            print(f"  cue_{i:02d} | @{at_s:>5.2f}s | dur={dur:>4.2f}s | end={at_s+dur:>5.2f}s | next={nxt:>5.2f}s | margin={margin:>+5.2f}s | {tempo:.2f}x | {label}")
            segs.append((i, at_s, dur, out_seg, label))

        inputs = ["-f", "lavfi", "-t", f"{TOTAL_DUR_SEC:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        chains = []
        labels = ["[0:a:0]"]
        for k, (_, at_s, _, seg_p, _) in enumerate(segs, start=1):
            inputs.extend(["-i", str(seg_p)])
            delay_ms = int(round(at_s * 1000))
            chains.append(f"[{k}:a:0]adelay={delay_ms}|{delay_ms}[v{k}]")
            labels.append(f"[v{k}]")

        chains.append(
            "".join(labels)
            + f"amix=inputs={len(labels)}:duration=first:normalize=0:dropout_transition=0,"
            + "loudnorm=I=-14:TP=-2.0:LRA=7,aresample=48000[aout]"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                *inputs,
                "-filter_complex", ";".join(chains),
                "-map", "[aout]",
                "-t", f"{TOTAL_DUR_SEC:.3f}",
                "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
                str(OUT_WAV),
            ],
            check=True,
        )
        print(f"\nAligned Algenib VO WAV written: {OUT_WAV} ({probe_duration(OUT_WAV):.3f}s)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
