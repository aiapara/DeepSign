# Speech-to-sign delay

How long a viewer waits between the end of a spoken phrase and the first frame of
the signing avatar.

## Results (22 December 2026)

Median, with the range in brackets, for phrases that Deepgram returned as one transcript:

| Stage | New clip (6 phrases) | Cached clip (6 phrases) |
|---|---|---|
| End of speech → transcript | 670 ms (655–694) | 688 ms (660–710) |
| Transcript → clip received | 67 ms (44–151) | 3 ms (2–3) |
| Clip received → first frame drawn | 114 ms (75–124) | 112 ms (34–123) |
| **End of speech → first frame** | **848 ms (800–934)** | **783 ms (747–821)** |

- Most of the wait is speech recognition. It includes the 300 ms of silence Deepgram is
  asked to wait for before it ends a phrase (`endpointing` in `server.js`).
- In the two longest phrases, part of the transcript came back while the speaker was still
  talking, so signing began between 69 ms before and 45 ms after the end of speech
  (4 measurements).
- A clip is "cached" when the same words were already generated since the pose server
  started. "New" clips were not in that cache, but the pose server was already warm.
- The transcript time changes between sessions: the medians were 562–565 ms in an earlier run
  the same day.

### Before the fast path was repaired

The unpinned `spoken-to-signed` library was newer than the server code expected, and its
clip lookup returned a different result.
The in-process path then failed on every new clip, and the server fell back to starting
the library's command-line tool each time. The avatar still worked, only slower: generating a
new clip took a median of 954 ms (21 clips), compared with 45 ms (23 clips) after the
repair. The library is now pinned to a known version in `python/requirements.txt`.

## How it was measured

`scripts/measure-speech-delay.mjs` streams spoken phrases through the running app at
real-time speed, in the same 64 ms packets the browser sends, and opens the `/glasses` page
in headless Chrome. The end of speech is the last 10 ms of audio within 40 dB of the
phrase's loudest part. The first frame is the avatar's first draw after its clip loads.

```bash
node scripts/measure-speech-delay.mjs --out result.json
```

It needs Windows (for the offline voices), Chrome or Edge, the Python environment from
[setup.md](setup.md) and a `DEEPGRAM_API_KEY`. It takes a little over a minute. The raw
results are in [measurements/](measurements/).

## What it does not cover

- One Windows 11 computer and one network connection, with everything except Deepgram
  running locally.
- One synthetic voice in quiet conditions: no real speakers, accents, microphones or room noise.
- The glasses themselves, their display or their wireless connection.
- Only the first sign of each phrase. Later signs also wait for earlier ones to finish playing.
