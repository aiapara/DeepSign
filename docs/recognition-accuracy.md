# Sign recognition accuracy

How often the recognizer suggests the right sign, out of all 2,000, for clips it has not
seen before.

## Results (22 December 2026)

4,000 webcam clips of 1,307 signs by 11 signers, from
[ASL Citizen](https://www.microsoft.com/en-us/research/project/asl-citizen/), with 95%
confidence intervals. None of these signers' clips were used for tuning. "Before" is the version
with one reference clip per sign (`fa64558`).

| Measure | Before | Now |
|---|---|---|
| Right sign is the first suggestion (top-1) | 3.2% (2.7–3.8) | **12.0%** (11.0–13.0) |
| Right sign is among the five suggestions (top-5) | 8.4% (7.6–9.4) | **27.9%** (26.5–29.3) |
| Top-5 for the lowest and highest signer | 2.9%, 13.6% | 14.7%, 38.3% |
| Not confident | 88.3% | 94.4% |
| First suggestion is right, when confident | 3.2% (2.0–5.2) | 32.1% (26.4–38.5) |

**The recognizer can offer choices, but it can't be trusted to answer.** So the page always shows
the five suggestions and never adds or speaks a word the person has not picked. The confidence
limits were chosen so that half of the confident answers would be right. That held on the tuning
clips (50.5% of 109) but not for new signers (32.1% of 224), so confidence is only logged.

In 1.7% of the clips the page's rule found no sign to send, which counts as a miss. A lookup takes
a median of 20 ms.

### What changed

- **Every WLASL clip is a reference:** 21,071 clips for 2,000 signs instead of one each. A sign's
  score is the average of its two best clips.
- **Matching scales:** the page's 0–1 coordinates are stretched back to square pixels, like the
  references. This assumes a 4:3 camera picture, which the page asks for.
- **Mirrored hands:** each sign is also tried with left and right exchanged, because left-handed
  signers lead with the other hand.
- **Movement counts for less** against hand shape: 30% of the score instead of 65%.

An experiment on the same clips before the change showed how much came from what: the new
scoring with a single reference per sign had a top-5 of 12.8%, and all references without the
mirrored hands 22.9%.

### How it was measured

1. `python/prepare_asl_citizen.py` picks clips of signs in the lexicon at random with a fixed
   seed: 2,000 from ASL Citizen's validation signers for tuning, 4,000 from its test signers for
   the final result. It tracks the hands with MediaPipe Hands and the page's settings.
2. `python/evaluate_asl_citizen.py` applies the page's rule for where a sign starts and ends, then
   calls the server's own `/recognize` function. When the rule finds several signs in a clip,
   only the longest is used.
3. All settings were chosen on the tuning clips (top-5 33.3%). The finished server was then checked
   on the test clips and gave exactly the experiment's counts.

No ASL Citizen clip is a reference. Its licence does not allow sharing the clips or anything
derived from them, so only totals are saved: [test](measurements/asl-citizen-test-2026-12-22.json),
[tuning](measurements/asl-citizen-tune-2026-12-22.json). In those files `today` is the version before
the change and `rebuilt` is the one in use now.

To repeat it, read the licence linked in `prepare_asl_citizen.py`. Then, from `python/`, with Python
3.12 for the hand tracking:

```bash
uv venv .venv-b312 --python 3.12
uv pip install --python .venv-b312/Scripts/python.exe -r requirements-builder.txt
.venv-b312/Scripts/python prepare_asl_citizen.py --accept-licence
.venv/Scripts/python evaluate_asl_citizen.py --split test --out result.json
```

The last step takes about 15 seconds on a 28-thread computer. With `server.py` from `fa64558` it
gives the "before" column.

### What it does not cover

- **Live use.** These are real webcam recordings, but each holds one sign, and nobody was choosing
  from the suggestions.
- **Sign variants.** Signs are matched by name. A different way of signing a word counts as a miss
  if WLASL has no clip of it.
- **Fluent signing and Deaf signers' judgment.** Nobody fluent in ASL reviewed the results.

## First measurement: one reference per sign

This is the earlier measurement, on WLASL clips instead of webcam clips, so its numbers can't be
compared directly with those above. Those clips are references now, so it can only be
repeated with the version it measured, `fa64558`.

4,000 clips of 1,623 signs, with 95% confidence intervals:

| Measure | Result |
|---|---|
| Right sign is the first guess (top-1) | 3.4% (2.9–4.0) |
| Right sign is among the five suggestions (top-5) | 11.3% (10.3–12.3) |
| Answers "not sure" | 76.5% |
| Right, when it does give an answer | 4.3% (3.1–5.7), 40 of 940 |

Guessing at random would be right 0.05% of the time, so the matching did pick up a signal, but a
weak one. The "not sure" check didn't fix this: the answers it let through were about as often
wrong as the ones it held back.

In 98% of the test clips the signer is not the person in the reference clip. For the 64 clips
with the same signer, top-1 was 12.5% (6.5–22.8). That suggests one
reference clip per sign is too few to cover how different people sign.

### Problems found while measuring

- **The page swapped left and right hands (fixed).** MediaPipe labels hands as if the image
  were mirrored, but the page sends it the unmirrored camera frame. With hands swapped,
  top-1 is 0.2% and top-5 is 0.6%, so live recognition was close to useless before the fix.
- **Smoothing damaged the imported signs (fixed for recognition, not for the avatar).** `import_processed_wlasl.py` smooths
  across frames where a hand was not detected and is stored as zeros, which drags the hand
  toward the corner beside every gap. In 915 of the 1,771 traced signs, a wrist is more than
  20 px out of place (in the 640×480 source frame) in at least one frame;
  in 911 of them this happens beside such a gap. The references now come from the undamaged source
  clips, but the avatar still uses the imported signs. Undamaged
  references gave a top-1 of 3.5% and a top-5 of 11.9%, so it is not the main cause of the low
  accuracy.
- **The page and the lexicon used different scales (fixed since).** The page sends 0–1
  coordinates; the lexicon was built from pixels. Matching the scales gave a top-1 of 4.3% and
  a top-5 of 12.7%.

### How the first measurement was made

`python/evaluate_recognition.py` does four things:

1. **Finds the clip behind each sign.** 1,774 of the 2,000 signs were imported from the Kaggle
   dataset [MuteMotion: WLASL MediaPipe Encoded](https://www.kaggle.com/datasets/abd0kamel/mutemotion-output).
   For 1,771 of them exactly one clip has the same number of frames, the same hand visibility
   and nearly the same hand shapes. The list is in `python/lexicon_wlasl/sources.json`. The other
   signs stay in the lexicon as possible answers but are not tested.
2. **Leaves those clips out**, along with 93 that look like copies of them. That leaves 15,206
   clips, of which 4,000 were picked at random with a fixed seed.
3. **Sends each clip through the server's `/recognize` function** with its default settings.
   Like the page, it sends only frames with a visible hand, and at most 120.
4. **Measures the smoothing damage.** It applies the importer's smoothing filter to each source
   clip and records how far the wrists move. The result matches the stored signs to within
   0.002 px once their scaling and shift are undone. It then repeats step 3 with the traced
   signs replaced by their unsmoothed source clips: these are the "undamaged references".

As a check on the test itself, 300 of the clips the signs *were* built from went through the
same steps: 88% came back as the first guess, and 95% with undamaged references. Some of the
remaining misses are the same clip filed under two words, such as "gift" and "contribute".

To repeat it, check out `fa64558` and put `landmarks_V2.npz` and `WLASL_parsed_data.json` from the Kaggle dataset in
`python/wlasl_processed_source/archive/`, and
[`WLASL_v0.3.json`](https://github.com/dxli94/WLASL/blob/master/start_kit/WLASL_v0.3.json) in
`python/wlasl_processed_source/`. Then, from `python/`:

```bash
.venv/Scripts/python evaluate_recognition.py --sample 4000 --out result.json
```

It takes a little over a minute on a 28-thread computer. Every answer is saved in
[measurements/recognition-2026-12-22.json](measurements/recognition-2026-12-22.json).

### What the first measurement did not cover

- **Live webcam use.** The clips are dataset recordings, already cut to one sign, and their hands
  were tracked with MediaPipe Holistic. The page uses MediaPipe Hands and has to find where each
  sign starts and ends. At the time it also waited for two matching windows out of three before adding a word.
- **Sign variants.** WLASL files different ways of signing a word under one label. A clip of
  another variant counts as a miss even though the lexicon has no reference for it.
- **Smaller vocabularies.** All 2,000 signs competed. A shorter list would be easier.
- **Fluent signing and Deaf signers' judgment.** Nobody fluent in ASL reviewed the results.
