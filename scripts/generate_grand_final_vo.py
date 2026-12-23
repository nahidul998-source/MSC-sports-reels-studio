"""Synthesize and master a bold, aged-man cinema narrator voiceover synced to the 10 Grand Final action titles."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_WAV = ROOT / "work/audio/20261220_army_vs_msclub_grand_final_60s_vo.wav"
TOTAL_DUR_SEC = 59.67

VOICE = "en-US-ChristopherNeural"
RATE = "-6%"
PITCH = "-12Hz"
# Formant + pitch shift factor (~1.07 semitones deeper, authoritative aged narrator weight)
AGE_PITCH_FACTOR = 0.94

# (at_sec, max_dur_sec, text) — synced line-by-line with timed_titles
CUES: list[tuple[float, float, str]] = [
    (0.20, 4.95, "Victory Day Grand Final. Multifabs, versus Bangladesh Army."),
    (5.42, 2.90, "Unstoppable airtime. Smashing the wall!"),
    (8.65, 4.55, "Pure power serve. Hangtime by number twenty-two."),
    (13.65, 3.45, "No mercy at the net. Sky-high kill!"),
    (18.00, 5.80, "Defense locked in. Monster double block!"),
    (25.20, 6.20, "Grand Final intensity. Owning the net!"),
    (32.35, 5.80, "Feel the energy. Pure team fire!"),
    (39.00, 5.60, "Every point matters. Never give up."),
    (45.45, 5.80, "Respect the game. Heart, and brotherhood."),
    (52.00, 7.20, "Victory Day Volleyball, twenty twenty-six. Multifabs Sporting Club... proud runners-up."),
]


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def synthesize_line(text: str, mp3_out: Path) -> None:
    cmd = [
        "uvx", "--from", "edge-tts", "edge-tts",
        "--voice", VOICE,
        f"--rate={RATE}",
        f"--pitch={PITCH}",
        "--text", text,
        "--write-media", str(mp3_out),
    ]
    last_err = ""
    for attempt in range(1, 4):
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode == 0 and mp3_out.is_file() and mp3_out.stat().st_size > 1024:
            return
        last_err = proc.stderr or proc.stdout
        print(f"  WARN: edge-tts attempt {attempt} failed, retrying... ({last_err[:120]})")
    raise RuntimeError(f"edge-tts failed for line {text!r}: {last_err}")


def process_line(mp3_in: Path, wav_out: Path, max_dur: float) -> float:
    inv_tempo = 1.0 / AGE_PITCH_FACTOR
    base_af = (
        "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB,"
        "areverse,silenceremove=start_periods=1:start_silence=0.08:start_threshold=-45dB,areverse,"
        f"asetrate={int(round(48000 * AGE_PITCH_FACTOR))},aresample=48000,atempo={inv_tempo:.4f},"
        "highpass=f=65,"
        "equalizer=f=115:t=o:w=1.2:g=4.5,"
        "equalizer=f=340:t=o:w=1.0:g=-2.0,"
        "equalizer=f=2800:t=o:w=1.4:g=2.5,"
        "acompressor=threshold=-18dB:ratio=3.5:attack=4:release=80:makeup=2.5,"
        "aecho=0.85:0.88:24:0.10"
    )
    tmp_wav = wav_out.with_suffix(".pre.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(mp3_in), "-af", base_af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(tmp_wav)],
        check=True,
    )
    dur = probe_duration(tmp_wav)
    if dur > max_dur:
        fit_tempo = min(1.25, dur / max(0.5, max_dur - 0.05))
        fade_st = max(0.0, (dur / fit_tempo) - 0.025)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(tmp_wav),
                "-af", f"atempo={fit_tempo:.4f},afade=t=in:st=0:d=0.015,afade=t=out:st={fade_st:.4f}:d=0.02",
                "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(wav_out),
            ],
            check=True,
        )
        tmp_wav.unlink(missing_ok=True)
        return probe_duration(wav_out)
    else:
        fade_st = max(0.0, dur - 0.025)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(tmp_wav),
                "-af", f"afade=t=in:st=0:d=0.015,afade=t=out:st={fade_st:.4f}:d=0.02",
                "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(wav_out),
            ],
            check=True,
        )
        tmp_wav.unlink(missing_ok=True)
        return probe_duration(wav_out)


def main() -> int:
    OUT_WAV.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="gf60_vo_"))
    try:
        processed: list[tuple[int, float, float, Path, str]] = []
        print(f"Synthesizing {len(CUES)} aged-man narrator cues ({VOICE}, rate={RATE}, pitch={PITCH}, shift={AGE_PITCH_FACTOR})...")
        for i, (at_sec, max_dur, text) in enumerate(CUES):
            mp3_p = tmp_dir / f"cue_{i:02d}.mp3"
            wav_p = tmp_dir / f"cue_{i:02d}.wav"
            synthesize_line(text, mp3_p)
            dur = process_line(mp3_p, wav_p, max_dur)
            processed.append((i, at_sec, dur, wav_p, text))

        print("\n=== VOICEOVER TIMING TABLE ===")
        for idx, (i, at_sec, dur, _, text) in enumerate(processed):
            end_s = at_sec + dur
            nxt = processed[idx + 1][1] if idx + 1 < len(processed) else TOTAL_DUR_SEC
            margin = nxt - end_s
            print(f"  cue_{i:02d} | @{at_sec:>5.2f}s | dur={dur:>4.2f}s | end={end_s:>5.2f}s | next={nxt:>5.2f}s | margin={margin:>+5.2f}s | {text}")

        # Assemble onto 59.67s silent stereo bed
        inputs = ["-f", "lavfi", "-t", f"{TOTAL_DUR_SEC:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        chains = []
        mix_labels = ["[0:a:0]"]
        for k, (i, at_sec, _, wav_p, _) in enumerate(processed, start=1):
            inputs.extend(["-i", str(wav_p)])
            delay_ms = int(round(at_sec * 1000))
            chains.append(f"[{k}:a:0]adelay={delay_ms}|{delay_ms}[vo{k}]")
            mix_labels.append(f"[vo{k}]")

        chains.append(
            "".join(mix_labels)
            + f"amix=inputs={len(mix_labels)}:duration=first:normalize=0:dropout_transition=0,"
            + "loudnorm=I=-14:TP=-2.0:LRA=7,aresample=48000[aout]"
        )
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            *inputs,
            "-filter_complex", ";".join(chains),
            "-map", "[aout]",
            "-t", f"{TOTAL_DUR_SEC:.3f}",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(OUT_WAV),
        ]
        subprocess.run(cmd, check=True)
        print(f"\nMaster VO WAV written: {OUT_WAV} ({probe_duration(OUT_WAV):.3f}s)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
