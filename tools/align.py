#!/usr/bin/env python3
"""Pin Whisper's word times to where the person is actually speaking.

Whisper tends to start the word after a pause too early (it swallows the pause), and its times
drift through long stretches. This finds the real speech stretches from the sound level, assigns
the words to them in order, and spreads each stretch's words across its real start and end.

Usage:
  .venv/bin/python tools/align.py raw/clip.mov raw/clip_transcript/words.json
Writes raw/clip_transcript/aligned.json (same format as words.json, plus whisper_start/whisper_end).
Use aligned.json as --words for cut.py.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import levels  # noqa: E402

MIN_PAUSE = 0.2      # quiet this long or longer separates two stretches of speech
BLIP = 0.1           # sound shorter than this between two pauses is a click, not speech
MAX_WORD = 0.6       # a word longer than this in Whisper's times has swallowed a pause
EMPTY_OK = 0.3       # a stretch shorter than this may hold no words (a breath, a click)
SHORT_PAUSE = 0.12   # a quiet gap this long inside a stretch is a pause between two words
SNAP = 0.3           # how far (seconds) a word boundary may move to land on such a pause


def speech_spans(db, dur, thresh):
    sil = levels.silences(db, thresh, MIN_PAUSE)
    merged = []
    for s, e in sil:
        if merged and s - merged[-1][1] < BLIP:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    spans, t = [], 0.0
    for s, e in merged:
        if s - t >= 0.05:
            spans.append((t, s))
        t = e
    if dur - t >= 0.05:
        spans.append((t, dur))
    return spans


def cap(w):
    """Longest a word can plausibly last: short words are quick, no word lasts over MAX_WORD."""
    return max(0.25, min(MAX_WORD, 0.08 * len(w["text"]) + 0.12))


def cost(w, span):
    s = max(w["start"], w["end"] - cap(w))
    e = w["end"]
    a, b = span
    dist = max(0.0, a - e) + max(0.0, s - b)
    overlap = max(0.0, min(e, b) - max(s, a))
    return dist - 0.01 * overlap


def assign(words, spans):
    """Each word to a stretch, in order, never going back, without skipping a real stretch."""
    n, m = len(words), len(spans)
    inf = float("inf")
    skip = [5.0 if (b - a) >= EMPTY_OK else 0.0 for a, b in spans]
    pre = [0.0]
    for k in range(m):
        pre.append(pre[-1] + skip[k])

    def skipped(k0, k1):  # penalty for stretches k0..k1-1 left empty
        return pre[max(k1, k0)] - pre[k0]

    dp = [[inf] * m for _ in range(n)]
    back = [[-1] * m for _ in range(n)]
    for j in range(m):
        dp[0][j] = cost(words[0], spans[j]) + skipped(0, j)
    for i in range(1, n):
        for j in range(m):
            c = cost(words[i], spans[j])
            best, arg = inf, -1
            for k in range(j + 1):
                v = dp[i - 1][k] + (skipped(k + 1, j) if k < j else 0.0)
                if v < best:
                    best, arg = v, k
            dp[i][j], back[i][j] = best + c, arg
    end = min(range(m), key=lambda j: dp[n - 1][j] + skipped(j + 1, m))
    out = [0] * n
    out[-1] = end
    for i in range(n - 1, 0, -1):
        out[i - 1] = back[i][out[i]]
    return out


def capped_start(w):
    return max(w["start"], w["end"] - cap(w))


def split_at_pauses(words, idx, sa, sb, pauses):
    """Split one stretch's words at the short pauses inside it. Each pause goes to the word boundary
    nearest it in Whisper's (shifted) times, preferring boundaries where Whisper also heard a gap."""
    ws0, we0 = capped_start(words[idx[0]]), words[idx[-1]]["end"]
    scale = (sb - sa) / max(we0 - ws0, 0.05)
    cuts = []
    for ps, pe in pauses:
        best = None
        for k in range(1, len(idx)):
            if cuts and k <= cuts[-1][0]:
                continue
            a, b = words[idx[k - 1]], words[idx[k]]
            mid = sa + ((a["end"] + capped_start(b)) / 2 - ws0) * scale
            gap = max(0.0, capped_start(b) - a["end"])
            score = abs(mid - (ps + pe) / 2) - 0.5 * gap
            if best is None or score < best[0]:
                best = (score, k)
        if best and best[0] < SNAP:
            cuts.append((best[1], (ps, pe)))
    pieces, k0, t0 = [], 0, sa
    for k, (ps, pe) in cuts:
        pieces.append((idx[k0:k], t0, ps))
        k0, t0 = k, pe
    pieces.append((idx[k0:], t0, sb))
    return pieces


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("words")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    words = json.loads(Path(a.words).read_text())
    db = levels.frame_db(levels.load_audio(a.input))
    dur = len(db) * levels.HOP
    _, floor = levels.summary(db)
    spans = speech_spans(db, dur, floor + 12)
    short = levels.silences(db, floor + 12, SHORT_PAUSE)
    which = assign(words, spans)

    aligned = [dict(w, whisper_start=w["start"], whisper_end=w["end"]) for w in words]
    print(f"{len(spans)} stretches of speech, {len(words)} words")
    for j, (sa, sb) in enumerate(spans):
        idx = [i for i, k in enumerate(which) if k == j]
        if not idx:
            print(f"  {sa:6.2f}-{sb:6.2f}  (no words: breath or noise)")
            continue
        inner = [(s, e) for s, e in short if s > sa + 0.05 and e < sb - 0.05]
        pieces = split_at_pauses(words, idx, sa, sb, inner)
        for sub, pa, pb in pieces:
            weights = [max(0.06, words[i]["end"] - capped_start(words[i])) for i in sub]
            total = sum(weights)
            t = pa
            for i, wgt in zip(sub, weights):
                d = (pb - pa) * wgt / total
                aligned[i]["start"], aligned[i]["end"] = round(t, 3), round(t + d, 3)
                t += d
        first, last = words[idx[0]], words[idx[-1]]
        shift = sa - max(first["start"], first["end"] - cap(first))
        print(f"  {sa:6.2f}-{sb:6.2f}  {first['id']}-{last['id']}  start moved {shift:+.2f}s  "
              f"{' '.join(words[i]['text'] for i in idx)[:70]}")
        for sub, pa, pb in pieces[1:]:
            print(f"      pause before {words[sub[0]]['id']} \"{words[sub[0]]['text']}\" at {pa:.2f}s")

    out = Path(a.out) if a.out else Path(a.words).with_name("aligned.json")
    out.write_text(json.dumps(aligned, ensure_ascii=False, indent=1))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
