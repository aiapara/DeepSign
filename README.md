# DeepSign

**Speech to American Sign Language and back, in real time, in the browser and on Meta Ray-Ban Display glasses.**

Speak, and a skeleton avatar signs your words while you are still talking. Sign to
a webcam, and DeepSign recognizes individual signs, turns them into an English
sentence and says it aloud.

<!-- TODO: demo video or GIF goes here (30-60 s: speech -> avatar, ideally on the glasses) -->

> **Research prototype, not an interpreter.** It signs mostly word by word and does
> not capture full ASL grammar. See [Limitations](#limitations).

## What it does

- **Speak → Sign:** streams live speech to an animated signer with a 2,000-sign
  vocabulary. Words outside it are fingerspelled.
- **Sign → Speak (experimental):** matches webcam hand movements against the same vocabulary. When
  it is unsure, it asks you to choose from the top candidates instead of guessing.
- **Glasses view:** a 600×600 page built for Meta Ray-Ban Display, paired with a phone
  or laptop by QR code.
- **Private rooms:** each conversation has its own room, so captions and signs reach
  only the devices that joined it.

## How it works

```mermaid
flowchart LR
  subgraph s2s [Speak to Sign]
    Mic[Microphone] -->|audio over WebSocket| Node1[Node server]
    Node1 <-->|live transcript| DG[Deepgram]
    Node1 -->|1-5 word chunks| Py1[Python pose server]
    Py1 -->|.pose clips| Node1
    Node1 -->|captions and clips| View[Browser or glasses avatar]
  end
```

```mermaid
flowchart LR
  subgraph s2t [Sign to Speak]
    Cam[Webcam] --> MP[MediaPipe Hands in the browser]
    MP -->|hand landmarks only| Rec[Python recognizer]
    Rec -->|accepted or corrected signs| LLM[OpenAI: signs to English]
    LLM --> TTS[ElevenLabs speech]
  end
```

More detail: [architecture](docs/architecture.md).

## Engineering highlights

- **Signing starts before the sentence ends.** Finalized words are sent in small
  chunks, usually three words. Each becomes its own clip, and the browser plays them
  in order behind a 70 ms starting buffer. In a [small local test](docs/latency.md) with a
  synthetic voice, the first sign appeared a median of 0.85 s after a short phrase ended.
- **Two-stage sign matching.** A cosine-similarity pass over all 2,000 signs keeps the
  best 48. Dynamic time warping then compares how the hands move over time.
- **It can say "not sure".** Matches are rejected for poor hand visibility, too little
  motion, low confidence, or a runner-up that is too close. The answers that remain are
  [still mostly wrong](docs/recognition-accuracy.md).
- **One consistent signer.** The source clips show different people at different sizes.
  Body and face proportions are normalized so the avatar doesn't jump between signs.
- **Measurable by design.** Each pipeline stage is timed, and recognition events can be
  exported as a calibration report for [tuning thresholds](docs/recognition.md).

## Quick start

You need Node.js 18+, Python 3.10+ and Git. The preset phrases work without API keys.

```bash
git clone https://github.com/aiapara/DeepSign.git
cd DeepSign
npm install
cp .env.example .env    # replace the placeholders with your keys, or clear them

cd python
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn server:app --port 8000
```

In a second terminal, from the project root:

```bash
npm start
```

Open <http://localhost:3000> and click a preset phrase. On Windows, use
`.venv\Scripts\python` instead of `.venv/bin/python`.

| Key | Needed for |
|---|---|
| `DEEPGRAM_API_KEY` | Live microphone input |
| `OPENAI_API_KEY` | Turning recognized signs into natural English |
| `ELEVENLABS_API_KEY` | Speaking the result aloud |

Guides: [setup and testing](docs/setup.md) · [glasses and rooms](docs/glasses.md) ·
[speech-to-sign delay](docs/latency.md) · [sign recognition](docs/recognition.md) ·
[recognition accuracy](docs/recognition-accuracy.md) · [building the lexicon](docs/lexicon.md)

## Limitations

- **Grammar:** live signing drops some English function words but mostly keeps English
  word order. ASL has its own grammar.
- **Face and body:** the avatar's face is simplified, and recognition looks only at the
  hands. Facial expression carries meaning in ASL, so some of it is lost.
- **Recognition:** each sign has one reference clip, and signs are matched one at a time,
  not as continuous signing. It is not reliable yet: on 4,000 unseen WLASL clips the right
  sign out of 2,000 was the first guess 3.4% of the time and in the top five 11.3%. When it
  did answer instead of saying "not sure", it was right 4.3% of the time
  ([method and details](docs/recognition-accuracy.md)).
- **Not for critical use:** don't rely on it for medical, legal or emergency communication.

## Privacy

Microphone audio is streamed to Deepgram for transcription. Webcam video stays in the
browser; only hand landmarks are sent to the DeepSign server. Recognized signs go to
OpenAI, and the resulting sentence to ElevenLabs, when those keys are set. Recognition
results, without video or landmarks, are logged locally by default; set
`RECOGNITION_LOG_ENABLED=0` to turn that off.

## Credits

DeepSign began in May 2026 as a hackathon project by three people
([original repo](https://github.com/EElumba/DeepSign-)):

- **[Alexandr Iapara](https://github.com/aiapara):** the 2,000-sign lexicon import and its
  quality tools, avatar stabilization, and most of the work after the hackathon: private
  rooms and QR pairing, chunked streaming, the two-stage recognizer, the correction
  workflow, metrics and the end-to-end smoke test
- **[EElumba](https://github.com/EElumba):** the original sign recognition and
  Sign → Speak prototype, and the project overview
- **[fweddief](https://github.com/fweddief):** the original speech-to-avatar pipeline, the
  WLASL lexicon builder, English-to-ASL glossing, the glasses app and the simplified face

Built with [spoken-to-signed-translation](https://github.com/sign-language-processing/spoken-to-signed-translation),
[pose-format and pose-viewer](https://github.com/sign-language-processing/pose) and
[MediaPipe](https://github.com/google-ai-edge/mediapipe).

## Data and license

The sign clips are derived from [WLASL](https://github.com/dxli94/WLASL), which is for
academic and computational use only; commercial use is not allowed. See the
[lexicon notes](python/lexicon_wlasl/README.md). The code has no open-source license yet.
