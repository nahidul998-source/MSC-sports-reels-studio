"""Synthesize clean 48kHz stereo sports SFX stems (boom, whoosh, riser, heartbeat) into assets/sfx/."""

from __future__ import annotations

import math
import random
import struct
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SFX_DIR = ROOT / "assets/sfx"
SR = 48000


def write_stereo_wav(path: Path, samples_l: list[float], samples_r: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        buf = bytearray()
        for l_val, r_val in zip(samples_l, samples_r):
            li = max(-32767, min(32767, int(round(l_val * 32767.0))))
            ri = max(-32767, min(32767, int(round(r_val * 32767.0))))
            buf.extend(struct.pack("<hh", li, ri))
        wf.writeframes(bytes(buf))
    print(f"Generated SFX: {path} ({len(samples_l)/SR:.2f}s)")


def gen_sub_boom_impact() -> None:
    """1.1s punchy sports impact boom: crisp transient click + exponential sub drop 110Hz -> 36Hz."""
    dur = 1.10
    n = int(SR * dur)
    rng = random.Random(42)
    sl, sr = [], []
    phase = 0.0
    lp_noise = 0.0
    for i in range(n):
        t = i / SR
        # Frequency sweep 115 Hz -> 36 Hz
        freq = 36.0 + 79.0 * math.exp(-t * 14.0)
        phase += 2.0 * math.pi * freq / SR
        env_sub = min(1.0, t / 0.004) * math.exp(-t * 3.8)
        sub = math.sin(phase) * env_sub * 0.78

        # Warm punch body + transient slap
        body = math.sin(phase * 2.0) * math.exp(-t * 16.0) * 0.24
        noise = (rng.uniform(-1.0, 1.0)) * math.exp(-t * 42.0)
        lp_noise = 0.72 * lp_noise + 0.28 * noise
        thump = lp_noise * 0.35

        # Gentle tanh saturation + clean tail fade
        tail = 1.0 if t < 0.90 else max(0.0, (dur - t) / 0.20)
        val = math.tanh((sub + body + thump) * 1.15) * 0.88 * tail
        sl.append(val)
        sr.append(val)
    write_stereo_wav(SFX_DIR / "sub_boom_impact.wav", sl, sr)


def gen_whoosh_whip() -> None:
    """0.38s stereo air whoosh for fast cuts and speed-ramp transitions."""
    dur = 0.38
    n = int(SR * dur)
    rng = random.Random(101)
    sl, sr = [], []
    lp_l = lp_r = hp_l = hp_r = 0.0
    prev_l = prev_r = 0.0
    for i in range(n):
        t = i / SR
        norm = t / dur
        # Bell envelope peaking slightly before center
        env = math.sin(math.pi * (norm ** 0.78)) ** 1.6
        # Sweeping low-pass cutoff coefficient
        alpha = 0.04 + 0.34 * math.sin(math.pi * norm)
        wn_l = rng.uniform(-1.0, 1.0)
        wn_r = 0.7 * wn_l + 0.3 * rng.uniform(-1.0, 1.0)

        lp_l = (1.0 - alpha) * lp_l + alpha * wn_l
        lp_r = (1.0 - alpha) * lp_r + alpha * wn_r
        hp_l = 0.92 * (hp_l + lp_l - prev_l)
        hp_r = 0.92 * (hp_r + lp_r - prev_r)
        prev_l, prev_r = lp_l, lp_r

        pan_l = math.cos(norm * math.pi * 0.35)
        pan_r = math.sin(0.35 + norm * math.pi * 0.35)
        sl.append(max(-0.9, min(0.9, hp_l * env * pan_l * 1.25)))
        sr.append(max(-0.9, min(0.9, hp_r * env * pan_r * 1.25)))
    write_stereo_wav(SFX_DIR / "whoosh_whip.wav", sl, sr)


def gen_tension_riser() -> None:
    """2.6s cinematic rising shimmer + deep pulse leading into match point."""
    dur = 2.60
    n = int(SR * dur)
    rng = random.Random(77)
    sl, sr = [], []
    lp = 0.0
    phase1 = phase2 = 0.0
    for i in range(n):
        t = i / SR
        norm = t / dur
        env = (norm ** 1.7) * (1.0 if t < dur - 0.06 else max(0.0, (dur - t) / 0.06))
        f1 = 55.0 + 185.0 * (norm ** 2.0)
        f2 = 110.0 + 370.0 * (norm ** 2.0)
        phase1 += 2.0 * math.pi * f1 / SR
        phase2 += 2.0 * math.pi * f2 / SR

        alpha = 0.02 + 0.25 * (norm ** 1.8)
        lp = (1.0 - alpha) * lp + alpha * rng.uniform(-1.0, 1.0)
        pulse = 0.65 + 0.35 * math.sin(2.0 * math.pi * (2.5 + 5.0 * norm) * t)

        tone = (0.45 * math.sin(phase1) + 0.25 * math.sin(phase2) + 0.55 * lp) * env * pulse
        val = math.tanh(tone) * 0.68
        sl.append(val)
        sr.append(val * 0.98)
    write_stereo_wav(SFX_DIR / "tension_riser.wav", sl, sr)


def gen_heartbeat_pulse() -> None:
    """1.2s deep double-thump heartbeat for cold-open face-off tension."""
    dur = 1.20
    n = int(SR * dur)
    sl, sr = [0.0] * n, [0.0] * n
    beats = [(0.06, 1.0), (0.34, 0.72), (0.72, 1.0), (1.00, 0.72)]
    for t0, amp in beats:
        i0 = int(t0 * SR)
        phase = 0.0
        for k in range(int(0.24 * SR)):
            idx = i0 + k
            if idx >= n:
                break
            dt = k / SR
            freq = 36.0 + 26.0 * math.exp(-dt * 22.0)
            phase += 2.0 * math.pi * freq / SR
            env = min(1.0, dt / 0.008) * math.exp(-dt * 14.0)
            val = math.sin(phase) * env * amp * 0.75
            sl[idx] += val
            sr[idx] += val
    write_stereo_wav(SFX_DIR / "heartbeat_pulse.wav", sl, sr)


def gen_freeze_shutter_drop() -> None:
    """0.68s camera-shutter transient + short inhale into deep sub-hit for freeze-frame callouts."""
    dur = 0.68
    n = int(SR * dur)
    rng = random.Random(202)
    sl, sr = [], []
    phase = 0.0
    lp_in = 0.0
    for i in range(n):
        t = i / SR
        if t < 0.14:
            # Crisp reverse-air inhale leading to shutter click at t=0.14s
            u = t / 0.14
            lp_in = 0.72 * lp_in + 0.28 * rng.uniform(-1.0, 1.0)
            val = lp_in * (u ** 2.2) * 0.42
        else:
            dt = t - 0.14
            # Double mechanical shutter click
            c1 = rng.uniform(-1.0, 1.0) * math.exp(-dt * 260.0) * 0.90
            c2 = rng.uniform(-1.0, 1.0) * math.exp(-abs(dt - 0.018) * 320.0) * 0.55 if dt > 0.012 else 0.0
            # Deep freeze sub-hit
            freq = 38.0 + 72.0 * math.exp(-dt * 18.0)
            phase += 2.0 * math.pi * freq / SR
            sub = math.sin(phase) * min(1.0, dt / 0.004) * math.exp(-dt * 5.2) * 0.80
            tail = 1.0 if t < 0.56 else max(0.0, (dur - t) / 0.12)
            val = math.tanh((c1 + c2 + sub) * 1.15) * 0.86 * tail
        sl.append(val)
        sr.append(val * 0.98)
    write_stereo_wav(SFX_DIR / "freeze_shutter_drop.wav", sl, sr)


def gen_crowd_swell_roar() -> None:
    """2.20s stereo filtered stadium ambience swell for dramatic celebration lifts."""
    dur = 2.20
    n = int(SR * dur)
    rng_l = random.Random(303)
    rng_r = random.Random(404)
    sl, sr = [], []
    b1_l = b2_l = b1_r = b2_r = 0.0
    for i in range(n):
        t = i / SR
        norm = t / dur
        env = math.sin(math.pi * (norm ** 0.72)) ** 1.25
        # Soft pink-ish stadium crowd spectrum
        wl, wr = rng_l.uniform(-1.0, 1.0), rng_r.uniform(-1.0, 1.0)
        b1_l = 0.86 * b1_l + 0.14 * wl
        b2_l = 0.96 * b2_l + 0.04 * b1_l
        b1_r = 0.86 * b1_r + 0.14 * wr
        b2_r = 0.96 * b2_r + 0.04 * b1_r
        crowd_l = (b1_l - 0.5 * b2_l) * (0.85 + 0.15 * math.sin(2.0 * math.pi * 4.5 * t))
        crowd_r = (b1_r - 0.5 * b2_r) * (0.85 + 0.15 * math.sin(2.0 * math.pi * 4.2 * t + 0.6))
        sl.append(max(-0.85, min(0.85, crowd_l * env * 1.45)))
        sr.append(max(-0.85, min(0.85, crowd_r * env * 1.45)))
    write_stereo_wav(SFX_DIR / "crowd_swell_roar.wav", sl, sr)


def main() -> int:
    gen_sub_boom_impact()
    gen_whoosh_whip()
    gen_tension_riser()
    gen_heartbeat_pulse()
    gen_freeze_shutter_drop()
    gen_crowd_swell_roar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
