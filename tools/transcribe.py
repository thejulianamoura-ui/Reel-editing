#!/usr/bin/env python3
"""Transcribe a video or audio file with word timestamps (local faster-whisper, CPU).

Usage:
  .venv/bin/python tools/transcribe.py raw/clip.mov [--language en|pt] [--out DIR]

Writes into DIR (default: <clip folder>/<clip name>_transcript/):
  transcript.json  HyperFrames word list: [{"id": "w0", "text": "So", "start": 0.12, "end": 0.31}, ...]
  words.json       the same words plus "prob" (Whisper's confidence, 0 to 1)
  phrases.txt      one short phrase per line, split at every pause, with word ids and times.
                   Words Whisper was unsure of are marked [?word]. Read this file to decide the cut.

The first run downloads the large-v3-turbo model (about 1.6 GB) into .cache/huggingface.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(ROOT / ".cache" / "huggingface"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import levels  # noqa: E402  (reads audio with the system FFmpeg, 16 kHz mono)

# A short prompt full of fillers and restarts nudges Whisper to write them down
# instead of silently cleaning them up, which is what the cut needs to see.
VERBATIM_PROMPTS = {
    "en": "Um, uh, so, okay. I mean, like, you know, I was, I was going to say.",
    "pt": "Hum, é, então, tipo, né. Eu ia, eu ia falar.",
    "es": "Eh, este, bueno, o sea. Yo iba, yo iba a decir.",
}
LOW_CONF = 0.5


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("--language", default=None, help="language code such as en or pt (default: auto-detect)")
    ap.add_argument("--out", default=None, help="output folder")
    ap.add_argument("--pause", type=float, default=0.25, help="gap in seconds that starts a new phrase")
    ap.add_argument("--no-verbatim", action="store_true", help="do not nudge Whisper to keep fillers")
    ap.add_argument("--model", default="large-v3-turbo")
    a = ap.parse_args()

    from faster_whisper import WhisperModel

    src = Path(a.input).resolve()
    if not src.exists():
        sys.exit(f"File not found: {src}")
    out = Path(a.out).resolve() if a.out else src.parent / f"{src.stem}_transcript"
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    print(f"Loading model {a.model} (first run downloads about 1.6 GB)...", flush=True)
    model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    audio = levels.load_audio(src).copy()
    duration = len(audio) / 16000

    lang = a.language
    if not lang:
        lang, lang_prob, _ = model.detect_language(audio)
        print(f"Detected language: {lang} ({lang_prob:.0%} sure). Pass --language to force it.")
    prompt = None if a.no_verbatim else VERBATIM_PROMPTS.get(lang)

    print(f"Transcribing {duration:.1f}s of audio...", flush=True)
    segments, _info = model.transcribe(
        audio,
        language=lang,
        word_timestamps=True,
        condition_on_previous_text=False,  # stops Whisper from collapsing repeated takes
        initial_prompt=prompt,
        beam_size=5,
        vad_filter=False,  # keep everything; the cut decides what goes
    )

    words = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if not text:
                continue
            words.append({
                "id": f"w{len(words)}",
                "text": text,
                "start": round(w.start, 3),
                "end": round(max(w.end, w.start + 0.01), 3),
                "prob": round(w.probability, 3),
            })

    (out / "words.json").write_text(json.dumps(words, ensure_ascii=False, indent=1))
    hf = [{k: w[k] for k in ("id", "text", "start", "end")} for w in words]
    (out / "transcript.json").write_text(json.dumps(hf, ensure_ascii=False, indent=1))

    # Phrases: break at every gap of --pause seconds or more.
    lines = [f"# {src.name}  |  {duration:.2f}s  |  language {lang}  |  {len(words)} words",
             "# phrase  start-end  (gap before)  first-last word id  text      [?x] = Whisper unsure", ""]
    phrase, prev_end, n = [], 0.0, 0

    def flush(ph, gap):
        nonlocal n
        if not ph:
            return
        txt = " ".join(f"[?{w['text']}]" if w["prob"] < LOW_CONF else w["text"] for w in ph)
        lines.append(f"p{n:03d}  {ph[0]['start']:7.2f}-{ph[-1]['end']:7.2f}  (gap {gap:4.2f})  "
                     f"{ph[0]['id']}-{ph[-1]['id']}  {txt}")
        n += 1

    gap_before = words[0]["start"] if words else 0.0
    for w in words:
        if phrase and w["start"] - prev_end >= a.pause:
            flush(phrase, gap_before)
            gap_before = w["start"] - prev_end
            phrase = []
        phrase.append(w)
        prev_end = w["end"]
    flush(phrase, gap_before)
    lines.append("")
    lines.append(f"# trailing silence after last word: {duration - prev_end:.2f}s")
    (out / "phrases.txt").write_text("\n".join(lines) + "\n")

    unsure = sum(1 for w in words if w["prob"] < LOW_CONF)
    print(f"Done in {time.time() - t0:.0f}s: {len(words)} words, {n} phrases, {unsure} unsure words.")
    print(f"Wrote {out}/transcript.json, words.json, phrases.txt")


if __name__ == "__main__":
    main()
