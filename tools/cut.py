#!/usr/bin/env python3
"""Cut a raw recording down to the kept parts: frame-accurate, in sync, with tiny fades at every join.

Usage:
  .venv/bin/python tools/cut.py raw/clip.mov keep.json --words raw/clip_transcript/words.json \
      --out edits/clip/cut

keep.json lists the parts to keep, in order. Each part is word ids from the transcript, or times:
  [{"from": "w0", "to": "w14"}, {"from": "w31", "to": "w52"}, {"start": 30.2, "end": 41.0}]

For word-id parts the cut points are found automatically: the quietest frame-aligned spot shortly
after the last word (so it fades out fully) and shortly before the first word. Plain times are also
moved to the quietest frame-aligned spot within +/-0.15 s, unless the part has "exact": true.

Writes into --out:
  cut.mp4          the cut clip (H.264 + AAC, constant frame rate, SDR, short side at most 1080 px)
  transcript.json  word timestamps re-timed to the cut clip (HyperFrames format)
  cuts.json        every kept part with its source and output times
  joins.txt        every join: the words either side and the sound level at both cut points
"""
import argparse
import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import levels  # noqa: E402

LEAD = (0.08, 0.25)      # silence kept before the first word of a part (min, max) seconds
TAIL = (0.08, 0.30)      # silence kept after the last word of a part
END_AIR = 0.5            # air after the very last word of the video
FADE = 0.008             # fade at every join, seconds (removes clicks, too short to hear)
AR = 48000
HDR_TRC = {"arib-std-b67", "smpte2084"}


def probe(src):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(src)],
                         check=True, capture_output=True, text=True).stdout
    info = json.loads(out)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if v is None or a is None:
        sys.exit("The clip needs both a video and an audio track.")
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    rot = rot or int(v.get("tags", {}).get("rotate", 0))
    w, h = int(v["width"]), int(v["height"])
    if abs(rot) % 180 == 90:
        w, h = h, w
    return {"w": w, "h": h, "fps_raw": v.get("avg_frame_rate") or v.get("r_frame_rate"),
            "trc": v.get("color_transfer", ""), "prim": v.get("color_primaries", "bt2020"),
            "matrix": v.get("color_space", "bt2020nc"), "duration": float(info["format"]["duration"])}


def pick_fps(raw, override):
    if override:
        return Fraction(override).limit_denominator(1001)
    try:
        f = float(Fraction(raw))
    except (ValueError, ZeroDivisionError):
        f = 30.0
    for std in (24, 25, 30, 50, 60):
        if abs(f - std) / std < 0.02:
            return Fraction(std)
    return Fraction(round(f) or 30)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("keep")
    ap.add_argument("--words", required=True, help="words.json or transcript.json of the RAW clip")
    ap.add_argument("--out", required=True)
    ap.add_argument("--fps", default=None, help="output frame rate (default: the clip's, rounded)")
    ap.add_argument("--max-short-side", type=int, default=1080)
    ap.add_argument("--lead", type=float, nargs=2, default=LEAD, metavar=("MIN", "MAX"),
                    help="silence kept before a part's first word, seconds (default 0.08 0.25)")
    ap.add_argument("--tail", type=float, nargs=2, default=TAIL, metavar=("MIN", "MAX"),
                    help="silence kept after a part's last word, seconds (default 0.08 0.30)")
    ap.add_argument("--dry-run", action="store_true", help="work out the cut points and joins only")
    a = ap.parse_args()
    lead, tail = tuple(a.lead), tuple(a.tail)

    src = Path(a.input).resolve()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    meta = probe(src)
    fps = pick_fps(meta["fps_raw"], a.fps)
    F = float(fps)
    dur = meta["duration"]
    words = json.loads(Path(a.words).read_text())
    pos = {w["id"]: i for i, w in enumerate(words)}
    parts = json.loads(Path(a.keep).read_text())
    db = levels.frame_db(levels.load_audio(src))
    speech, floor = levels.summary(db)

    def grid(lo, hi):
        lo, hi = max(lo, 0.0), min(hi, dur)
        k0, k1 = int(-(-lo * F // 1)), int(hi * F // 1)
        return [k / F for k in range(k0, k1 + 1)]

    def nearest_grid(t):
        return round(max(0.0, min(t, dur)) * F) / F

    def pick(lo, hi, prefer):
        """Quiet frame-aligned point in [lo, hi]; among spots within 3 dB of the quietest, take the
        earliest (prefer='early', for out-points) or latest (prefer='late', for in-points)."""
        cands = grid(lo, hi)
        if not cands:
            return nearest_grid((lo + hi) / 2)
        floor_here = min(levels.db_at(db, t) for t in cands)
        ok = [t for t in cands if levels.db_at(db, t) <= floor_here + 3]
        return ok[0] if prefer == "early" else ok[-1]

    segs = []
    for n, p in enumerate(parts):
        last = n == len(parts) - 1
        if "from" in p:
            i0, i1 = pos[p["from"]], pos[p["to"]]
            wf, wt = words[i0], words[i1]
            prev_end = words[i0 - 1]["end"] + 0.02 if i0 > 0 else 0.0
            next_start = words[i1 + 1]["start"] - 0.02 if i1 + 1 < len(words) else dur
            lo, hi = max(wf["start"] - lead[1], prev_end), max(wf["start"] - lead[0], prev_end)
            s = pick(lo, hi, "late")
            if last:
                e = pick(wt["end"] + tail[0], min(wt["end"] + END_AIR, next_start, dur), "late")
            else:
                e = pick(wt["end"] + tail[0], min(wt["end"] + tail[1], next_start), "early")
            label = (p["from"], p["to"])
        else:
            s, e = float(p["start"]), float(p["end"])
            if p.get("exact"):
                s, e = nearest_grid(s), nearest_grid(e)
            else:
                s, e = pick(s - 0.15, s + 0.15, "late"), pick(e - 0.15, e + 0.15, "early")
            label = (f"{p['start']}s", f"{p['end']}s")
        if segs and s < segs[-1]["end"] + 1 / F:
            if s < segs[-1]["start"]:
                sys.exit(f"Part {n} starts before part {n - 1}. Parts must be in time order.")
            segs[-1]["end"] = max(segs[-1]["end"], e)  # touching parts: merge
            segs[-1]["label"] = (segs[-1]["label"][0], label[1])
            continue
        if e - s < 2 / F:
            sys.exit(f"Part {n} ({label}) is shorter than two frames.")
        segs.append({"start": s, "end": e, "label": label})

    offset = 0.0
    for sg in segs:
        sg["frames"] = round((sg["end"] - sg["start"]) * F)
        sg["out_start"] = offset
        offset += sg["frames"] / F
        sg["out_end"] = offset
    total = offset

    # Re-time the words onto the cut timeline (a word belongs to the part holding its midpoint).
    new_words = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        for sg in segs:
            if sg["start"] <= mid < sg["end"]:
                st = max(w["start"], sg["start"]) - sg["start"] + sg["out_start"]
                en = min(w["end"], sg["end"]) - sg["start"] + sg["out_start"]
                new_words.append({"id": f"w{len(new_words)}", "text": w["text"],
                                  "start": round(st, 3), "end": round(max(en, st + 0.01), 3)})
                break

    def context(t, before):
        if before:
            ws = [w["text"] for w in words if w["end"] <= t + 0.01][-4:]
        else:
            ws = [w["text"] for w in words if w["start"] >= t - 0.01][:4]
        return " ".join(ws)

    def verdict(level):
        return "OK" if level <= floor + 15 else "CHECK (loud at the cut, may clip a sound)"

    rep = [f"Source {src.name}: {dur:.2f}s -> cut {total:.2f}s, {len(segs)} parts, {len(segs) - 1} joins, "
           f"{F:g} fps", f"Speech level ~{speech:.1f} dBFS, noise floor ~{floor:.1f} dBFS. "
           "A cut point within 15 dB of the floor counts as quiet.", ""]
    first = segs[0]["start"]
    rep.append(f"Start   source {first:7.3f}s  {levels.db_at(db, first):6.1f} dB  {verdict(levels.db_at(db, first))}"
               f"   | {context(first, False)} ...")
    for k in range(1, len(segs)):
        o, i = segs[k - 1]["end"], segs[k]["start"]
        lo_db, li_db = levels.db_at(db, o), levels.db_at(db, i)
        rep.append(f"Join {k:<2} at {segs[k]['out_start']:7.3f}s in the cut  (removes {i - o:5.2f}s of source)")
        rep.append(f"   ... {context(o, True)}  |  {context(i, False)} ...")
        rep.append(f"   out {o:7.3f}s {lo_db:6.1f} dB {verdict(lo_db)}   in {i:7.3f}s {li_db:6.1f} dB {verdict(li_db)}")
    lastt = segs[-1]["end"]
    rep.append(f"End     source {lastt:7.3f}s  {levels.db_at(db, lastt):6.1f} dB  {verdict(levels.db_at(db, lastt))}"
               f"   | ... {context(lastt, True)}")
    (out / "joins.txt").write_text("\n".join(rep) + "\n")
    (out / "cuts.json").write_text(json.dumps({"source": str(src), "fps": F, "duration": round(total, 3),
                                               "parts": segs}, indent=1, default=str))
    (out / "transcript.json").write_text(json.dumps(new_words, ensure_ascii=False, indent=1))
    print("\n".join(rep))
    if a.dry_run:
        return

    # Video: optional HDR -> SDR, scale down, constant frame rate, exact frame count per part.
    vf = []
    hdr = meta["trc"] in HDR_TRC
    if hdr:
        vf.append(f"zscale=tin={meta['trc']}:min={meta['matrix']}:pin={meta['prim']}:t=linear:npl=100,"
                  "format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
                  "zscale=t=bt709:m=bt709:r=tv")
    short = min(meta["w"], meta["h"])
    if short > a.max_short_side:
        r = a.max_short_side / short
        vf.append(f"scale={round(meta['w'] * r / 2) * 2}:{round(meta['h'] * r / 2) * 2}:flags=lanczos")
    vf.append("format=yuv420p")
    pre = ",".join(vf)

    cmd = ["ffmpeg", "-v", "error", "-stats", "-y"]
    graph = []
    for n, sg in enumerate(segs):
        d = sg["frames"] / F
        cmd += ["-ss", f"{max(0.0, sg['start'] - 0.001):.6f}", "-t", f"{d + 0.2:.6f}", "-i", str(src)]
        graph.append(f"[{n}:v]{pre},fps={fps},tpad=stop_mode=clone:stop_duration=0.2,"
                     f"trim=end_frame={sg['frames']},setpts=PTS-STARTPTS[v{n}]")
        graph.append(f"[{n}:a]aresample={AR},apad=whole_dur={d:.6f},atrim=end_sample={round(d * AR)},"
                     f"afade=t=in:d={FADE},afade=t=out:st={d - FADE:.6f}:d={FADE},asetpts=PTS-STARTPTS[a{n}]")
    graph.append("".join(f"[v{n}][a{n}]" for n in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[v][a]")
    cmd += ["-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(fps),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out / "cut.mp4")]
    print(f"\nEncoding {len(segs)} parts{' (HDR converted to SDR)' if hdr else ''}...", flush=True)
    subprocess.run(cmd, check=True)

    chk = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json",
                                     str(out / "cut.mp4")], check=True, capture_output=True, text=True).stdout)
    vd = next(float(s["duration"]) for s in chk["streams"] if s["codec_type"] == "video")
    ad = next(float(s["duration"]) for s in chk["streams"] if s["codec_type"] == "audio")
    drift = abs(vd - ad)
    print(f"cut.mp4: video {vd:.3f}s, audio {ad:.3f}s, expected {total:.3f}s, "
          f"A/V difference {drift * 1000:.0f} ms {'OK' if drift <= 1.5 / F + 0.03 else 'CHECK'}")


if __name__ == "__main__":
    main()
