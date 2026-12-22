# Sign recognition: correction and tuning

Measured results are in [recognition accuracy](recognition-accuracy.md).

## Recognition Correction UI

The Sign to Speak panel shows recognized glosses as editable chips. Each chip
can display confidence, be removed with undo, or be opened to choose a better
candidate. Unsure or rejected recognizer windows now open the same correction
panel with the top candidates so a tester can choose the intended gloss or mark
**None of these**. Raw video and raw landmark frames are not stored.

Recognition metadata is logged locally by default to
`data/recognition-events.jsonl` for threshold tuning. Set
`RECOGNITION_LOG_ENABLED=0` to disable it, or set `RECOGNITION_LOG_PATH` to write
somewhere else. Logged events include timestamps, room ID, optional target gloss,
top candidates, confidence scores, margin, rejection reason, correction choice,
smoothing state, and whether a phrase was spoken.

Temporal smoothing is enabled in the browser. By default, a recognized gloss
must appear in 2 of the last 3 recognition windows before it is added to the
phrase and can be spoken. Configure this from the Node app with:

```bash
RECOGNITION_SMOOTHING_REQUIRED_AGREEMENT=2
RECOGNITION_SMOOTHING_WINDOW_SIZE=3
RECOGNITION_SMOOTHING_MAX_AGE_MS=7000
RECOGNITION_FALLBACK_CONFIDENCE_MIN=0.62
```

Recognizer-side thresholds remain configurable on the Python server with the
`RECOGNIZE_*` environment variables exposed by `/recognize/debug`.

Expected `/recognize` response shape for top-5 candidates:

```json
{
  "gloss": "please",
  "confidence": 0.82,
  "mean_confidence": 0.76,
  "temporal_confidence": 0.85,
  "candidates": [
    { "gloss": "please", "confidence": 0.82 },
    { "gloss": "sorry", "confidence": 0.61 },
    { "gloss": "thank you", "confidence": 0.58 }
  ]
}
```

The frontend also accepts `alternatives`, `top_candidates`, or `top5` arrays and
candidate labels named `gloss`, `word`, `label`, `text`, or `value`.

To test with sample recognition results, open `/speak?room=<room-id>`, switch to
Sign to Speak, and run this in the browser console:

```js
DeepSignRecognitionDebug.addSample({
  gloss: "please",
  confidence: 0.82,
  candidates: [
    { gloss: "please", confidence: 0.82 },
    { gloss: "sorry", confidence: 0.61 },
    { gloss: "thank you", confidence: 0.58 },
    { gloss: "help", confidence: 0.44 },
    { gloss: "welcome", confidence: 0.39 }
  ]
});
```

Click the chip to pick an alternative, click "Use this instead" to confirm it,
or remove the chip and use Undo.

### Webcam validation workflow

1. Start the Python pose server and Node app.
2. Open `/speak?room=<room-id>` and switch to **Sign to Speak**.
3. Enter the expected gloss in **Target gloss** and press **Set**.
4. Start the camera, sign the target gloss several times, and use the correction
   panel when the app is unsure or wrong.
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
