# Setup and testing

## Prerequisites

- Node.js 18+
- Python 3.10+
- pip

## Install

```bash
# Node dependencies
npm install

# Python dependencies (in a virtual environment)
cd python
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd ..
```

On Windows, use `.venv\Scripts\python` wherever these docs say `.venv/bin/python`.

**Note on Python install time:** `spoken-to-signed-translation` installs several
NLP dependencies. The first install takes a few minutes. Subsequent starts are instant.

**Signing approach:** Out of the box, `spoken-to-signed` only ships a
fingerspelling lexicon, so every word is spelled letter-by-letter (slow, one
hand). To get real **two-handed word-level ASL**, build a WLASL pose lexicon
(see [Building the lexicon](lexicon.md)). This repo already includes a 2,000-word
one; the raw WLASL videos are not included. When
`python/lexicon_wlasl/index.csv` has entries that point at real `.pose` files,
the server uses it automatically; any word not in the lexicon still falls back
to fingerspelling. You can also point `LEXICON_DIR` at any lexicon directory (a
folder containing `index.csv`) to override.

## Configure

```bash
cp .env.example .env
# Add your Deepgram API key to enable Speak→Sign microphone capture
```

The Node server can start in limited mode when optional services are missing.
Visit `/api/health` to see which services are configured and whether the Python
pose server is reachable. Speak→Sign requires `DEEPGRAM_API_KEY`; OpenAI glossing
and ElevenLabs speech output fall back gracefully when unset.

### Streaming latency controls

Live signing is chunked by default so the avatar can start before a full phrase
is complete. Tune the stream with these optional environment variables:

- `STREAM_CHUNK_TARGET_WORDS` default `3`: finalized words per normal sign chunk.
- `STREAM_CHUNK_MAX_WORDS` default `5`: largest forced chunk at speech end.
- `STREAM_CHUNK_IDLE_MS` default `80`: wait before signing a short leftover chunk.
- `STREAM_OPENAI_GLOSS=1`: opt into OpenAI glossing for streaming chunks. The
  default is local incremental glossing to minimize perceived latency.

For demos, the companion `/speak` page includes curated no-mic phrase buttons.
Clicking one posts to `/api/demo/pose`, generates a pose through the Python
server, and broadcasts it to every display client in the same private room
(including `/glasses`). Set `DEMO_POSE_ENABLED=0` to hide this path after the
hackathon.

## Run — two terminals required

**Terminal 1 — Python pose server:**

```bash
cd python
.venv/bin/uvicorn server:app --port 8000
```

Wait for: `Application startup complete.` (the first request is pre-warmed on startup).

**Terminal 2 — Node server:**

```bash
npm start
```

## Real-service smoke test

Run the end-to-end smoke test when you want a quick confidence check that the
real Python pose server, `/speak`, `/glasses`, room WebSockets, demo signing, and
health reporting still work together:

```bash
npm run smoke:e2e
```

The script starts a real FastAPI pose server on `127.0.0.1:8130` and a real
Express frontend on `127.0.0.1:3130`, then:

- waits for `GET /health` on the Python server
- waits for `GET /api/health` on the frontend and confirms the pose service is reachable
- creates a private room through `GET /api/sessions/new`
- loads the matching `/speak?room=<id>` and `/glasses?room=<id>` pages
- joins `/ws/display/<room-id>?client=glasses`
- posts the curated demo phrase to `/api/demo/pose`, the same no-mic path used by `/speak`
- passes only if the glasses display WebSocket receives the final transcript
  JSON, streaming pose chunk metadata, and a non-empty binary `.pose` blob

No raw audio or video is captured or stored. The smoke test uses the demo phrase
path specifically so it can exercise the signing pipeline without microphone or
camera permissions.

If you already have both services running, reuse them instead of letting the
script start new processes:

```bash
SMOKE_REUSE_SERVICES=1 \
SMOKE_APP_URL=http://127.0.0.1:3000 \
SMOKE_POSE_URL=http://127.0.0.1:8000 \
npm run smoke:e2e
```

Useful overrides:

```bash
SMOKE_APP_PORT=3131 npm run smoke:e2e
SMOKE_POSE_PORT=8131 npm run smoke:e2e
SMOKE_PYTHON=python/.venv/bin/python npm run smoke:e2e
SMOKE_PHRASE_ID=family npm run smoke:e2e
```

If the test fails before the Python server becomes ready, install the Python
dependencies first:

```bash
cd python
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd ..
```

## Test the Python server independently

```bash
curl -X POST http://localhost:8000/pose \
  -H "Content-Type: application/json" \
  -d '{"text":"Hello nice to meet you"}' \
  --output test.pose
ls -la test.pose  # Should be a non-zero binary file
```
