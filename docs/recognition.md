# Sign recognition: choosing and tuning

Measured results are in [recognition accuracy](recognition-accuracy.md).

## Choosing the sign

After each sign the Sign to Speak panel shows the recognizer's five best matches, best first.
Click one to add it to the phrase, or **None of these**. A word is never added or spoken unless
you pick it, because the first suggestion is usually wrong. The page doesn't watch for new signs
while suggestions are open, so reaching for the mouse isn't read as signing.

Chosen words appear as chips. Click a chip to change it to another suggestion, or remove it, with
undo. The phrase is spoken 2.5 seconds after the last choice, or at once with **Use Phrase**; the
countdown stops while you are signing or choosing. Raw video and raw landmark frames are not stored.

Recognition metadata is logged locally by default to
`data/recognition-events.jsonl` for threshold tuning. Set
`RECOGNITION_LOG_ENABLED=0` to disable it, or set `RECOGNITION_LOG_PATH` to write
somewhere else. Logged events include timestamps, room ID, optional target gloss,
top candidates, scores, margin, reason, your choice, and whether a phrase was spoken.

Recognizer-side thresholds remain configurable on the Python server with the
`RECOGNIZE_*` environment variables exposed by `/recognize/debug`.

`accepted` says whether the best score and its lead over the next sign passed the limits. It is
logged for tuning, but the page shows the suggestions either way. Scores are similarities, not
the chance of being right.

Example `/recognize` response:

```json
{
  "gloss": "please",
  "confidence": 0.957,
  "accepted": true,
  "reason": "accepted",
  "candidates": [
    { "gloss": "please", "confidence": 0.957 },
    { "gloss": "sorry", "confidence": 0.931 },
    { "gloss": "enjoy", "confidence": 0.918 }
  ]
}
```

To test with sample recognition results, open `/speak?room=<room-id>`, switch to
Sign to Speak, and run this in the browser console:

```js
DeepSignRecognitionDebug.addSample({
  candidates: [
    { gloss: "please", confidence: 0.82 },
    { gloss: "sorry", confidence: 0.61 },
    { gloss: "thank you", confidence: 0.58 },
    { gloss: "help", confidence: 0.44 },
    { gloss: "welcome", confidence: 0.39 }
  ]
});
```

Pick a suggestion, click its chip to change it, or remove the chip and use Undo.

## Reference clips

`python/lexicon_wlasl/recognition_references.npz` holds the features of every WLASL clip of each sign,
one byte per number. `python/build_recognition_references.py` makes it from the Kaggle files
described in [recognition accuracy](recognition-accuracy.md); run it again after changing how
`server.py` turns hands into features. A sign in `index.csv` that the file lacks is matched against its
`.pose` clip instead.

## Webcam validation workflow

1. Start the Python pose server and Node app.
2. Open `/speak?room=<room-id>` and switch to **Sign to Speak**.
3. Enter the expected gloss in **Target gloss** and press **Set**.
4. Start the camera, sign the target gloss several times, and each time pick the right
   suggestion or **None of these**.
5. Press **Export** to print recent recognition events and the calibration report
   in the browser console.

Debug/export endpoints:

```bash
curl http://127.0.0.1:3000/api/recognition/config
curl http://127.0.0.1:3000/api/recognition/logs?limit=50
curl http://127.0.0.1:3000/api/recognition/logs?format=jsonl
curl http://127.0.0.1:3000/api/recognition/calibration?limit=1000
curl http://127.0.0.1:3000/api/recognize/debug
```

The calibration report summarizes accepted/rejected attempts, corrections,
spoken phrases, confidence buckets, accepted attempts later corrected, and
rejected attempts recovered via candidate selection.
