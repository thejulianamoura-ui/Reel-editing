#!/usr/bin/env python3
"""Build a HyperFrames captions scene from a cut's word timestamps.

Usage:
  .venv/bin/python tools/captions.py edits/<name>/cut/transcript.json \
      --fixes edits/<name>/captions.json --out edits/<name>/video/compositions/captions.html

captions.json (optional) corrects what Whisper heard, by word id in the CUT transcript:
  {"fixes": {"w19": "command.", "w80": "EDIT", "w81": null},
   "emphasis": ["w80"]}
A null merges that word into the word before it (two words that are really one: "wait list").
Emphasis words stay in the accent colour the whole time their caption is up.

Captions are split at sentence and clause ends and at pauses, then into groups of at most
--max-words words and --max-chars characters, one line each, sized to fit the band.
Each group pops in, the word being said lights up, and the group clears before the next one.
Colours default to Juliana's personal brand palette.
"""
import argparse
import html
import json
from pathlib import Path

FUNCTION_END = {"a", "an", "the", "to", "and", "or", "but", "of", "for", "my", "your", "i", "i'm",
                "i'll", "with", "in", "on", "at", "so", "is", "it's", "that", "this", "you"}
CLAUSE_END = tuple(".,?!:;")
PAUSE_SPLIT = 0.25


def em_width(text):
    """Rough width of text in em for a heavy geometric sans (Montserrat ExtraBold)."""
    w = 0.0
    for ch in text:
        if ch == " ":
            w += 0.28
        elif ch in "il.,'’:;!|":
            w += 0.30
        elif ch in "jtfr":
            w += 0.42
        elif ch in "mwMW":
            w += 0.95
        elif ch.isupper():
            w += 0.74
        elif ch.isdigit():
            w += 0.66
        else:
            w += 0.62
    return w


def apply_fixes(words, fixes):
    out = []
    for w in words:
        if w["id"] in fixes and fixes[w["id"]] is None:
            if out:
                out[-1]["end"] = w["end"]
            continue
        w = dict(w)
        if w["id"] in fixes:
            w["text"] = fixes[w["id"]]
        out.append(w)
    return out


def clauses(words):
    cur, out = [], []
    for i, w in enumerate(words):
        if cur and w["start"] - cur[-1]["end"] >= PAUSE_SPLIT:
            out.append(cur)
            cur = []
        cur.append(w)
        if w["text"].endswith(CLAUSE_END):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def split_clause(ws, max_words, max_chars):
    """Fewest groups, then even lengths, avoiding one-word groups, groups ending on 'the'/'and',
    and groups too quick to read."""
    n = len(ws)
    best = [(0.0, [])] + [None] * n
    for j in range(1, n + 1):
        for k in range(max(0, j - max_words), j):
            if best[k] is None:
                continue
            chunk = ws[k:j]
            text = " ".join(w["text"] for w in chunk)
            if len(text) > max_chars and len(chunk) > 1:
                continue
            c = 1000 + len(text) ** 2
            if len(chunk) == 1 and n > 1:
                c += 60
            if j < n and chunk[-1]["text"].lower().strip(".,") in FUNCTION_END:
                c += 40
            if chunk[-1]["end"] - chunk[0]["start"] < 0.5:
                c += 300  # too quick to read
            total = best[k][0] + c
            if best[j] is None or total < best[j][0]:
                best[j] = (total, best[k][1] + [chunk])
    return best[n][1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("transcript")
    ap.add_argument("--fixes", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument("--band-top", type=int, default=1120, help="top of the caption band, px")
    ap.add_argument("--band-height", type=int, default=120)
    ap.add_argument("--left", type=int, default=120, help="left edge of the caption band, px")
    ap.add_argument("--right", type=int, default=192, help="space kept clear on the right, px")
    ap.add_argument("--max-words", type=int, default=4)
    ap.add_argument("--max-chars", type=int, default=20)
    ap.add_argument("--font", default="Montserrat")
    ap.add_argument("--weight", type=int, default=800)
    ap.add_argument("--size", type=int, default=72, help="largest font size, px")
    ap.add_argument("--min-size", type=int, default=46)
    ap.add_argument("--ink", default="#FFF9F1", help="caption text (Warm Porcelain)")
    ap.add_argument("--pill", default="#2E1B2C", help="caption background (Black Cherry)")
    ap.add_argument("--accent", default="#F2ED84", help="word being said (Signature Lemon)")
    ap.add_argument("--edge", default="#8A2546", help="pill underline (Passion Merlot)")
    a = ap.parse_args()

    words = json.loads(Path(a.transcript).read_text())
    cfg = json.loads(Path(a.fixes).read_text()) if a.fixes else {}
    words = apply_fixes(words, cfg.get("fixes", {}))
    emph = set(cfg.get("emphasis", []))
    total = max(w["end"] for w in words) + 0.5
    if Path(a.transcript).with_name("cuts.json").exists():
        total = json.loads(Path(a.transcript).with_name("cuts.json").read_text())["duration"]

    groups = []
    for cl in clauses(words):
        groups.extend(split_clause(cl, a.max_words, a.max_chars))

    band_w = a.width - a.left - a.right
    pad_x = 36
    timing, markup = [], []
    for g, chunk in enumerate(groups):
        text = " ".join(w["text"] for w in chunk)
        size = int(min(a.size, (band_w - 2 * pad_x - 8) / em_width(text)))
        size = max(a.min_size, size)
        start = max(0.1, chunk[0]["start"] - 0.06)
        if groups[g - 1:g]:
            start = max(start, timing[-1]["end"])
        nxt = groups[g + 1][0]["start"] - 0.06 if g + 1 < len(groups) else total
        end = min(max(nxt, chunk[-1]["end"]), chunk[-1]["end"] + 0.35) if g + 1 < len(groups) else total
        if g + 1 < len(groups) and nxt - chunk[-1]["end"] < 0.45:
            end = max(nxt, chunk[-1]["end"])  # short gap: hold until the next group, no flicker
        timing.append({"start": round(start, 3), "end": round(end, 3),
                       "words": [[round(max(w["start"], start), 3), round(w["end"], 3)] for w in chunk]})
        spans = " ".join(
            f'<span class="cap-word{" cap-emph" if w["id"] in emph else ""}" id="cap-w{g}-{i}">'
            f'{html.escape(w["text"])}</span>' for i, w in enumerate(chunk))
        markup.append(f'      <div class="cap-group" id="cap-g{g}"><div class="cap-pill" id="cap-p{g}" '
                      f'style="font-size: {size}px">{spans}</div></div>')

    doc = f"""<template>
  <style>
    #captions {{
      position: absolute;
      inset: 0;
      pointer-events: none;
    }}
    .cap-stage {{
      position: absolute;
      left: {a.left}px;
      right: {a.right}px;
      top: {a.band_top}px;
      height: {a.band_height}px;
      z-index: 20;
    }}
    .cap-group {{
      position: absolute;
      inset: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: visible;
    }}
    .cap-pill {{
      opacity: 0;
      white-space: nowrap;
      padding: 12px {pad_x}px 16px;
      border-radius: 9999px;
      background: {a.pill};
      box-shadow: 0 6px 0 {a.edge};
      font-family: "{a.font}", sans-serif;
      font-weight: {a.weight};
      line-height: 1.12;
      letter-spacing: -0.01em;
      color: {a.ink};
    }}
    .cap-word {{
      display: inline-block;
      color: color-mix(in srgb, {a.ink} 62%, {a.pill});
    }}
    .cap-word.is-active,
    .cap-word.cap-emph {{
      color: {a.accent};
    }}
    .cap-word.is-spoken {{
      color: {a.ink};
    }}
    .cap-word.cap-emph.is-spoken {{
      color: {a.accent};
    }}
  </style>
  <div id="captions" data-composition-id="captions" data-width="{a.width}" data-height="{a.height}">
    <div class="cap-stage">
{chr(10).join(markup)}
    </div>
  </div>
  <script>
    const GROUPS = {json.dumps(timing)};
    const DURATION = {round(total, 3)};
    const tl = gsap.timeline({{ paused: true }});
    GROUPS.forEach((g, gi) => {{
      const group = document.getElementById("cap-g" + gi);
      const pill = document.getElementById("cap-p" + gi);
      tl.set(group, {{ visibility: "visible" }}, 0);
      tl.fromTo(pill, {{ opacity: 0, scale: 0.9 }},
        {{ opacity: 1, scale: 1, duration: 0.12, ease: "power2.out" }}, g.start);
      g.words.forEach((w, wi) => {{
        const el = document.getElementById("cap-w" + gi + "-" + wi);
        tl.set(el, {{ className: el.className.replace(/ is-(active|spoken)/g, "") }}, g.start);
        tl.set(el, {{ className: el.className + " is-active" }}, w[0]);
        const next = g.words[wi + 1];
        tl.set(el, {{ className: el.className + " is-spoken" }}, next ? next[0] : Math.min(g.end, w[1] + 0.1));
      }});
      const out = Math.max(g.start + 0.13, g.end - 0.08);
      tl.to(pill, {{ opacity: 0, duration: g.end - out, ease: "power2.in" }}, out);
      tl.set(group, {{ visibility: "hidden" }}, g.end);
    }});
    tl.to({{}}, {{ duration: DURATION }}, 0);
    window.__timelines["captions"] = tl;
  </script>
</template>
"""
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc)
    for g, t in zip(groups, timing):
        print(f"  {t['start']:6.2f}-{t['end']:6.2f}  {' '.join(w['text'] for w in g)}")
    print(f"{len(groups)} caption groups -> {out}")


if __name__ == "__main__":
    main()
