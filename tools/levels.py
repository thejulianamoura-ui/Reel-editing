#!/usr/bin/env python3
"""Audio levels for cut decisions. Claude cannot hear, so it reads these numbers instead.

Usage:
  .venv/bin/python tools/levels.py clip.mp4 --at 3.21 7.80     level at each time, plus the quietest
                                                               spot within +/-0.15 s
  .venv/bin/python tools/levels.py clip.mp4 --silences         every quiet stretch (default 0.35 s+)
  .venv/bin/python tools/levels.py clip.mp4 --summary          speech level and noise floor

Levels are dBFS over 10 ms frames (0 = loudest possible). Speech usually sits around -30 to -15,
room tone around -60 to -45. A cut point within ~10 dB of the noise floor is clean.
"""
import argparse
import subprocess
import sys

import numpy as np

SR = 16000
HOP = 0.01  # seconds per level frame


def load_audio(path):
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def frame_db(x):
    """Level in dBFS for each 10 ms frame, lightly smoothed so a single click does not count."""
    n = int(SR * HOP)
    frames = len(x) // n
    if frames == 0:
        return np.array([-100.0])
    rms = np.sqrt(np.mean(x[: frames * n].reshape(frames, n) ** 2, axis=1) + 1e-12)
    rms = np.convolve(rms, np.ones(3) / 3, mode="same")
    return 20 * np.log10(rms + 1e-9)


def db_at(db, t):
    i = int(round(t / HOP))
    return float(db[min(max(i, 0), len(db) - 1)])


def summary(db):
    """(speech level, noise floor) estimated from the loud and quiet ends of the distribution."""
    return float(np.percentile(db, 90)), float(np.percentile(db, 5))


def quietest(db, lo, hi, candidates=None):
    """Quietest time in [lo, hi]. If candidates (e.g. frame-aligned times) are given, pick among them."""
    if hi < lo:
        lo, hi = hi, lo
    if candidates is None:
        i0, i1 = int(lo / HOP), max(int(lo / HOP) + 1, int(hi / HOP) + 1)
        i1 = min(i1, len(db))
        i0 = min(i0, i1 - 1)
        k = i0 + int(np.argmin(db[i0:i1]))
        return k * HOP, float(db[k])
    best = min(candidates, key=lambda t: db_at(db, t))
    return best, db_at(db, best)


def silences(db, thresh, min_len):
    quiet = db < thresh
    out, start = [], None
    for i, q in enumerate(np.append(quiet, False)):
        if q and start is None:
            start = i
        elif not q and start is not None:
            if (i - start) * HOP >= min_len:
                out.append((start * HOP, i * HOP))
            start = None
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("--at", type=float, nargs="*", default=None)
    ap.add_argument("--window", type=float, default=0.15)
    ap.add_argument("--silences", action="store_true")
    ap.add_argument("--thresh", type=float, default=None, help="silence threshold dBFS (default: floor + 12)")
    ap.add_argument("--min", type=float, default=0.35, help="shortest silence to list, seconds")
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args()

    db = frame_db(load_audio(a.input))
    speech, floor = summary(db)
    print(f"speech ~{speech:.1f} dBFS, noise floor ~{floor:.1f} dBFS, length {len(db) * HOP:.2f}s")
    if a.at:
        for t in a.at:
            qt, qdb = quietest(db, t - a.window, t + a.window)
            print(f"  {t:8.3f}s  {db_at(db, t):6.1f} dB   quietest nearby: {qt:8.3f}s  {qdb:6.1f} dB")
    if a.silences:
        th = a.thresh if a.thresh is not None else floor + 12
        print(f"silences below {th:.1f} dBFS, {a.min}s or longer:")
        for s, e in silences(db, th, a.min):
            print(f"  {s:8.2f} - {e:8.2f}   ({e - s:.2f}s)")
    if not (a.at or a.silences or a.summary):
        print("nothing asked: pass --at, --silences or --summary", file=sys.stderr)


if __name__ == "__main__":
    main()
