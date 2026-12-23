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
- **Sign → Speak (experimental):** matches webcam hand movements against the same vocabulary
  and suggests five signs. You pick the one you meant; it never speaks a word you didn't pick.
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
    Rec -->|five suggestions, you pick| LLM[OpenAI: signs to English]
    LLM --> TTS[ElevenLabs speech]
  end
```

More detail: [architecture](docs/architecture.md).

## Engineering highlights

- **Signing starts before the sentence ends.** Finalized words are sent in small
  chunks, usually three words. Each becomes its own clip, and the browser plays them
  in order behind a 70 ms starting buffer. In a [small local test](docs/latency.md) with a
  synthetic voice, the first sign appeared a median of 0.85 s after a short phrase ended.
- **Two-stage sign matching.** A cosine-similarity pass over 21,071 reference clips keeps the
  best 48 of 2,000 signs. Dynamic time warping then compares how the hands move over time, in
  a median of 20 ms per sign.
- **Tested on a separate dataset.** With about ten reference clips per sign instead of one, and
  better matching, the right sign is among the five suggestions 27.9% of the time, up from
  8.4%, on [webcam clips kept out of building and tuning](docs/recognition-accuracy.md).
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
- **Recognition:** signs are matched one at a time, not as continuous signing, and usually
  none of the five suggestions is right. On 4,000 webcam clips from 11 people, none
  used for building or tuning it, the right sign out of 2,000 was the first suggestion 12.0% of the time and among the
  five 27.9%, ranging from 14.7% to 38.3% between signers
  ([method and details](docs/recognition-accuracy.md)). Live signing has not been measured.
- **Not for critical use:** don't rely on it for medical, legal or emergency communication.

## Privacy

Microphone audio is streamed to Deepgram for transcription. Webcam video stays in the
browser; only hand landmarks are sent to the DeepSign server. The signs you pick go to
OpenAI, and the resulting sentence to ElevenLabs, when those keys are set. Recognition
results and your picks, without video or landmarks, are logged locally by default; set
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
[MediaPipe](https://github.com/google-ai-edge/mediapipe). Recognition was tested on
[ASL Citizen](https://www.microsoft.com/en-us/research/project/asl-citizen/) (Desai et al., 2023).

## Data and license

The sign clips and recognition references are derived from [WLASL](https://github.com/dxli94/WLASL), which is for
academic and computational use only; commercial use is not allowed. See the
[lexicon notes](python/lexicon_wlasl/README.md). ASL Citizen is for non-commercial research and
may not be shared, so only total scores from it are published here. The code has no open-source license yet.
