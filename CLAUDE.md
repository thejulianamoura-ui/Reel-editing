# Reel editing

An AI video editor for raw talking-head recordings. Every edit follows the `my-video-editor`
skill in `.claude/skills/my-video-editor/`. Its `style.md` is the person's own editing taste:
read it before every edit, and commit and push it whenever it changes.

## This runs in a temporary cloud container

- Anything not committed and pushed is lost when the session ends. Commit and push `style.md`
  and each edit's small files (`keep.json`, HTML, JSON). Video and audio files stay out of git.
- Raw clips come from the person (attached in chat, or a file they name in Google Drive). Save
  them in `raw/`.
- The person cannot open HyperFrames Studio: it runs on localhost inside this container. Their
  preview is a draft render (`--quality draft`) sent with SendUserFile, plus key frames as images
  when a detail needs a closer look. The skill's rule still holds: never render at delivery
  quality before they approve. Send the final MP4 with SendUserFile too.
- In a fresh container, if `.venv/` is missing, run `bash tools/setup.sh` first.

## Tools (run from the repo root)

1. Transcribe: `.venv/bin/python tools/transcribe.py raw/<clip> --language en` (or `pt`).
   Writes `raw/<clip>_transcript/phrases.txt` (read this to decide the cut: one phrase per
   pause, with word ids, gaps, and `[?word]` where Whisper was unsure), `words.json`,
   `transcript.json`.
2. Align: `.venv/bin/python tools/align.py raw/<clip> raw/<clip>_transcript/words.json`.
   Whisper starts the word after a pause too early and drifts in long stretches; this pins
   every word to the real speech in the sound and writes `aligned.json`. Cut with that file.
3. Levels: `.venv/bin/python tools/levels.py <clip> --silences` or `--at 3.2 7.8`.
4. Cut: write `edits/<name>/keep.json` (parts to keep, by word id or time), then
   `.venv/bin/python tools/cut.py raw/<clip> edits/<name>/keep.json --words raw/<clip>_transcript/aligned.json --out edits/<name>/cut`.
   Run with `--dry-run` first and read `joins.txt`: every join with the words either side and
   the sound level at both cut points. Fix anything marked CHECK before encoding.
   `cut/cuts.json` keeps every part's source times, so the same cut can be re-run by time on a
   full-quality copy of the clip.
5. Project: `tools/hf.sh init edits/<name>/video --non-interactive --video edits/<name>/cut/cut.mp4 --skip-transcribe --skip-skills`
   (add `--resolution portrait` if the canvas should be forced vertical), then move `cut.mp4`
   into the project's `assets/` and set `data-fps` on the root to the clip's frame rate.
6. Captions: write `edits/<name>/captions.json` (text fixes by word id of the CUT transcript;
   null merges a word into the one before), then
   `.venv/bin/python tools/captions.py edits/<name>/cut/transcript.json --fixes edits/<name>/captions.json --out edits/<name>/video/compositions/captions.html`
   and mount it in `index.html` with `data-track-kind="captions"`. Default look: one line,
   2 to 4 words, Black Cherry pill, Porcelain text, the spoken word in Lemon, in the band just
   under the chin (y 1120 to 1240 on 1080x1920). Example edit: `edits/20261216_203045/`.
7. Gate: `tools/hf.sh lint edits/<name>/video` (0 errors) and `tools/hf.sh check edits/<name>/video --safe-zone reels` (passed).
   `tools/hf.sh snapshot edits/<name>/video --at 1.5,4` for frames to look at.
8. Render: `tools/hf.sh render edits/<name>/video --quality draft -o edits/<name>/video/renders/draft.mp4`,
   and only after approval `--quality delivery`.

## Notes

- Whisper is faster-whisper `large-v3-turbo` on CPU with word timestamps. English and
  Portuguese both work well. Pass `--language` when a clip mixes languages.
- `cut.py` keeps picture and sound in sync (frame-aligned cuts), converts iPhone HDR to
  standard colour, applies rotation, scales the short side to 1080, and adds an 8 ms fade at
  each join so cuts do not click. Silence kept around each part: `--lead 0.08 0.25` before
  the first word and `--tail 0.08 0.30` after the last. A pacing rule in `style.md` maps to these.
- `tools/hf.sh` is `npx hyperframes` using Chrome's headless shell, which renders faster here.
- HyperFrames skills come from the `hyperframes` plugin, enabled in `.claude/settings.json`.
  Use them as reference for captions, motion and sound; skip their new-video interview.
- Real website or app footage: the `playwright-cli` skill. Convert its .webm to MP4 with FFmpeg.
