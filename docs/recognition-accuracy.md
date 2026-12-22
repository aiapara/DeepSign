# Sign recognition accuracy

How often the recognizer names the right sign, out of all 2,000, for a clip it has not
seen before.

## Results (22 December 2026)

4,000 clips of 1,623 signs, with 95% confidence intervals:

| Measure | Result |
|---|---|
| Right sign is the first guess (top-1) | 3.4% (2.9–4.0) |
| Right sign is among the five suggestions (top-5) | 11.3% (10.3–12.3) |
| Answers "not sure" | 76.5% |
| Right, when it does give an answer | 4.3% (3.1–5.7), 40 of 940 |

**Recognition is not usable yet for open vocabulary.** Guessing at random would be right
0.05% of the time, so the matching does pick up a signal, but a weak one. The "not sure"
check doesn't fix this: the answers it lets through are about as often wrong as the ones it
holds back.

In 98% of the test clips the signer is not the person in the reference clip. For the 64 clips
with the same signer, top-1 was 12.5% (6.5–22.8). That suggests one
reference clip per sign is too few to cover how different people sign.

## Problems found while measuring

- **The page swapped left and right hands (fixed).** MediaPipe labels hands as if the image
  were mirrored, but the page sends it the unmirrored camera frame. With hands swapped,
  top-1 is 0.2% and top-5 is 0.6%, so live recognition was close to useless before the fix.
- **Smoothing damaged the imported signs (not fixed).** `import_processed_wlasl.py` smooths
  across frames where a hand was not detected and is stored as zeros, which drags the hand
  toward the corner beside every gap. In 915 of the 1,771 traced signs, a wrist is more than
  20 px out of place (in the 640×480 source frame) in at least one frame;
  in 911 of them this happens beside such a gap. This can also show up in the avatar. Undamaged
  references gave a top-1 of 3.5% and a top-5 of 11.9%, so it is not the main cause of the low
  accuracy.
- **The page and the lexicon use different scales (not fixed).** The page sends 0–1
  coordinates; the lexicon was built from pixels. Matching the scales gave a top-1 of 4.3% and
  a top-5 of 12.7%.

## How it was measured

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

To repeat it, put `landmarks_V2.npz` and `WLASL_parsed_data.json` from the Kaggle dataset in
`python/wlasl_processed_source/archive/`, and
[`WLASL_v0.3.json`](https://github.com/dxli94/WLASL/blob/master/start_kit/WLASL_v0.3.json) in
`python/wlasl_processed_source/`. Then, from `python/`:

```bash
.venv/Scripts/python evaluate_recognition.py --sample 4000 --out result.json
```

It takes a little over a minute on a 28-thread computer. Every answer is saved in
[measurements/recognition-2026-12-22.json](measurements/recognition-2026-12-22.json).

## What it does not cover

- **Live webcam use.** The clips are dataset recordings, already cut to one sign, and their hands
  were tracked with MediaPipe Holistic. The page uses MediaPipe Hands and has to find where each
  sign starts and ends. It also waits for two matching windows out of three before adding a word.
- **Sign variants.** WLASL files different ways of signing a word under one label. A clip of
  another variant counts as a miss even though the lexicon has no reference for it.
- **Smaller vocabularies.** All 2,000 signs competed. A shorter list would be easier.
- **Fluent signing and Deaf signers' judgment.** Nobody fluent in ASL reviewed the results.
