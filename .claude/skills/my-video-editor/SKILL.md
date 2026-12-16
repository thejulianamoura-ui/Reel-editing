---
name: my-video-editor
description: Edit a raw talking-head recording into a finished video with clean cuts, captions, visuals and sound, built in HyperFrames. Use when the person says "edit this video", "cut this recording" or gives you a raw video file.
---

# My video editor

Read `style.md` in this folder before every edit. It holds this person's own taste, and it wins over
everything below.

The aim: a viewer should never feel like skipping. Every cut, caption, visual and sound has to make
the video easier to follow or make a moment land. If something adds nothing, leave it out.

## 1. Understand the recording

- If it is not clear, ask once: what the video is for, its language, and vertical or horizontal.
- Transcribe with word timestamps. English: the local Whisper. Telugu, Hindi and other Indian
  languages: the Indian-language speech-to-text service if one is set up, otherwise Whisper with a
  warning that the cuts need a closer check.
- Split the transcript into short phrases at every small pause and read each one on its own. A long
  stretch of transcript hides repeated words.

## 2. Cut

Read the whole transcript twice: once for lines said more than once, once for everything else.

Remove:
- earlier attempts at a line (keep the last complete one)
- false starts and restarts in one breath ("so today we, so today we will...")
- a sentence that trails off unfinished when the next one starts the idea fresh
- the same point or number said twice (keep the clearer, complete version)
- lone fillers between sentences ("um", "uh", "okay", "yeah") and mumbles
- thinking aloud, side remarks that go nowhere, and describing a click without saying anything
- long silences, including waits while something loads on screen

Keep:
- natural lead-ins such as "So", "Okay so", "Now"
- anything you cannot understand. Keep it and flag it: a leftover filler costs the person one
  click to remove, a missing word is worse.

How to cut:
- Cut in the quiet between words, never through a word. Let the last sound of each line fade out
  fully, then go straight into the next line.
- Inside a sentence keep only the natural breathing pauses. Between sentences leave a short beat.
- Transcript word times can be slightly off. Check the audio level at every cut and move the cut to
  the quietest spot nearby.
- Leave a little air after the last word of the video.
- Before adding anything else, go through the whole cut in order and check every join. You cannot
  hear audio, so say that, and list the joins you checked by their sound levels.

## 3. Build it in HyperFrames

Copy the raw clip into the project's `assets/` folder.

- Captions: timed to the words, a few words at a time (2 to 4 on a vertical video), big and easy to
  read, in a band that never covers the face or the thing being shown. Keep them clear of the
  platform's buttons at the edges.
- Visuals show what is being said. When the person names a website or app, record the real thing
  with Playwright CLI instead of drawing a mock-up. Use motion graphics for ideas: a number, a
  comparison, a list.
- For a list, put every item on one screen and bring each one forward as it is spoken, instead of a
  new card per item.
- One main thing moves at a time. Every move eases in and out and starts on its word. Text stays up
  long enough to read.
- Show the face when the delivery is the point. Show the visual full screen when the viewer needs
  to look at a detail.
- Sound: instrumental music, quiet under the voice, chosen for the mood (no copyrighted tracks on
  YouTube). Small sound effects only on key moves such as a reveal, never on everything. The voice
  always stays clearly on top.
- Ask the person for any logos, screenshots or music they want used.

## 4. Check it before showing it

- `npx hyperframes lint` shows 0 errors and `check` passes.
- Step through every transition frame by frame: nothing cut off, nothing covering a caption,
  nothing outside the safe area.
- Watch it once as a first-time viewer. Note every moment you would skip or lose the thread, and fix
  it.

## 5. Preview, then render

Show the preview in HyperFrames Studio. Never render before the person approves it. After approval,
render at delivery quality and check that the file plays and its length is right.

## 6. Learn their style

Ask what they would change. Write each answer into `style.md` as one short dated rule in plain
words, and follow it next time without being told. Over time, `style.md` becomes their editing style.
