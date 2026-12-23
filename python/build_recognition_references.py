"""Build lexicon_wlasl/recognition_references.npz, which /recognize compares signing with.

Every WLASL clip of a sign becomes a reference for it, about ten per sign. Needs the
Kaggle files listed in evaluate_recognition.py. Run it again after changing how
server.py turns hands into features.

    .venv/Scripts/python build_recognition_references.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # one thread per worker process

import numpy as np

from evaluate_recognition import ARCHIVE, LEXICON, load_hands, split_hands, visible

OUT = LEXICON / "recognition_references.npz"


def _import_server():
    global server
    with contextlib.redirect_stdout(io.StringIO()):
        import server


def _reference(job):
    gloss, video, clip = job
    left, right = split_hands(clip)
    seen_left, seen_right = visible(left), visible(right)
    frames = [(left[i] * server.RECOGNIZE_INPUT_SCALE if seen_left[i] else None,
               right[i] * server.RECOGNIZE_INPUT_SCALE if seen_right[i] else None)
              for i in range(len(clip)) if seen_left[i] or seen_right[i]]
    if len(frames) < server.RECOGNIZE_MIN_VISIBLE_FRAMES:
        return None
    mean, sequence = server._hand_frames_to_features(frames)
    return None if mean is None else (gloss, video, server.quantize_features(mean), server.quantize_features(sequence))


def main():
    parsed = json.loads((ARCHIVE / "WLASL_parsed_data.json").read_text(encoding="utf-8"))
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2), initializer=_import_server) as pool:
        hands = load_hands(pool)
        jobs = [(s["gloss"].strip().lower(), Path(s["video_path"]).stem, hands[i])
                for i, s in enumerate(parsed) if i in hands]
        made = [r for r in pool.map(_reference, jobs, chunksize=50) if r]
    gloss, video, mean, sequence = zip(*made)
    np.savez_compressed(OUT, gloss=gloss, video=video, mean=np.stack(mean), sequence=np.stack(sequence))
    print(f"{len(made)} references for {len(set(gloss))} signs, {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
