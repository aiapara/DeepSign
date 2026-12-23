# Building the lexicon

## Build a two-handed ASL lexicon (WLASL → MediaPipe)

`python/build_lexicon.py` turns the [WLASL](https://github.com/dxli94/WLASL)
sign-language video dataset into a `.pose` lexicon that the server can use directly. For each English word it downloads a clip, crops it to the
sign's frame range, runs **MediaPipe Holistic** to extract body + face + both
hands, and saves a `.pose` in the exact format the fingerspelling lexicon uses
(so real signs and fingerspelled fallbacks concatenate cleanly).

> Academic / non-commercial use only — WLASL is released under a research
> license.

### One-time builder setup

The builder needs **Python 3.12** (MediaPipe's legacy Holistic API isn't in the
3.13 wheels). `uv` will fetch 3.12 for you:

```bash
cd python
pip install uv
uv venv .venv-b312 --python 3.12
uv pip install --python .venv-b312/bin/python -r requirements-builder.txt

# Get the WLASL metadata (~12 MB)
mkdir -p wlasl
curl -L -o wlasl/WLASL_v0.3.json \
  https://raw.githubusercontent.com/dxli94/WLASL/master/start_kit/WLASL_v0.3.json
```

### Build the lexicon

```bash
# A focused demo vocabulary (fast):
.venv-b312/bin/python build_lexicon.py --wlasl-json wlasl/WLASL_v0.3.json \
  --glosses book,drink,computer,help,family,learn,want,more,finish,name

# …or the 100 most-recorded glosses (slower; many clips, some dead links):
.venv-b312/bin/python build_lexicon.py --wlasl-json wlasl/WLASL_v0.3.json \
  --num-glosses 100
```

This writes `python/lexicon_wlasl/ase/<word>.pose` and
`python/lexicon_wlasl/index.csv`. Restart the Python server — it now signs those
words with real two-handed signs and fingerspells everything else.

Sign recognition covers new words too, but with one reference clip each, taken from their `.pose`
file, unless [`recognition_references.npz`](recognition.md#reference-clips) already has them.

If a build finds no usable clips, it will leave no `index.csv` behind. That is
intentional: an empty index makes `spoken-to-signed` reject `en/ase`, while no
index lets the app safely fall back to the bundled fingerspelling lexicon.

Useful flags: `--max-candidates N` (clips to try per word),
`--min-hand-fraction` (quality gate), `--use-bbox` (crop to the signer),
`--videos-dir DIR` + `--no-download` (reuse pre-downloaded videos),
`--overwrite` (rebuild existing words).

Verify a built lexicon (real sign + fingerspelled fallback in one phrase):

```bash
.venv/bin/text_to_gloss_to_pose --text "book computer zxq" --glosser simple \
  --spoken-language en --signed-language ase --lexicon lexicon_wlasl --pose /tmp/mix.pose
```
