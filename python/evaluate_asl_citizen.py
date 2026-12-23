"""Measure sign recognition on ASL Citizen webcam clips.

Run prepare_asl_citizen.py first. The references come from WLASL, so no ASL Citizen
clip is ever a reference.

    python evaluate_asl_citizen.py --split tune               # choose settings here
    python evaluate_asl_citizen.py --split test --out f.json  # only to check a finished version

Clips go through the same steps as on the /speak page: hand tracking with its settings
(prepare_asl_citizen.py), its rule for where a sign starts and ends, then the server's
own /recognize function. Only totals are written: ASL Citizen's licence does not allow
sharing its data.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # one thread per worker process

import numpy as np

from evaluate_recognition import interval, visible
from prepare_asl_citizen import OUT as CLIPS, sign_key

SPLITS = {"tune": "val", "test": "test"}

# index.html: VELOCITY_THRESHOLD, MIN_SIGN_FRAMES, MAX_SIGN_FRAMES, REST_FRAMES, SIGN_PREROLL_FRAMES
VELOCITY, MIN_FRAMES, MAX_FRAMES, REST_FRAMES, PREROLL = 0.012, 10, 120, 20, 6


def page_segments(left, right):
    """Frames index.html would send for this clip, from processSignFrame()."""
    sent, buffer, before, rest, active, previous = [], [], [], 0, False, []
    seen = visible(left), visible(right)
    for i in range(len(left)):
        wrists = [hand[i, 0, :2] for hand, there in zip((left, right), seen) if there[i]]
        speed = (np.mean([min(np.hypot(*(w - p)) for p in previous) for w in wrists])
                 if wrists and previous else 0)
        previous, done = wrists, False
        if wrists and speed > VELOCITY:
            if not active:
                buffer = before[:]
            active, rest = True, 0
            buffer.append(i)
            done = len(buffer) >= MAX_FRAMES
        elif active:
            rest += 1
            if wrists:
                buffer.append(i)
            done = rest >= REST_FRAMES
        else:
            before = (before + [i])[-PREROLL:] if wrists else []
        if done or (active and i == len(left) - 1):
            sent.append(buffer)
            buffer, before, active, rest = [], [], False, 0
    return [frames for frames in sent if len(frames) >= MIN_FRAMES]


def _start_worker():
    global server
    with contextlib.redirect_stdout(io.StringIO()):
        import server
        # Versions up to fa64558 had one reference per sign and another name for this.
        load = getattr(server, "_load_sign_references", None) or server._load_lexicon_features
        load()


def request_for(path):
    """What the page would send for this clip, or None if it would send nothing."""
    hands = np.load(path)["hands"]
    segments = page_segments(hands[:, 0], hands[:, 1])
    if not segments:
        return None
    frames = max(segments, key=len)  # a clip holds one sign; ignore shorter stray movements
    left, right = hands[frames, 0], hands[frames, 1]
    seen_left, seen_right = visible(left), visible(right)
    return server.RecognizeRequest(frames=[
        {"left_hand": left[i].tolist() if seen_left[i] else None,
         "right_hand": right[i].tolist() if seen_right[i] else None} for i in range(len(left))])


def _evaluate(job):
    path, key, signer = job
    request = request_for(path)
    if request is None:
        return {"key": key, "signer": signer, "words": [], "accepted": False, "reason": "no_sign_found_by_page"}
    answer = server.recognize_sign(request)
    return {"key": key, "signer": signer, "words": [c["gloss"] for c in answer["candidates"]],
            "accepted": answer["accepted"], "reason": answer["reason"].split(":")[0]}


def summarize(results):
    total = len(results)
    top1 = [r["key"] in map(sign_key, r["words"][:1]) for r in results]
    top5 = [r["key"] in map(sign_key, r["words"][:5]) for r in results]
    answered = [r["accepted"] for r in results]
    by_signer = defaultdict(list)
    for r, hit in zip(results, top5):
        by_signer[r["signer"]].append(hit)
    signer_rates = sorted(100 * np.mean(hits) for hits in by_signer.values())

    def rate(hits, whole=total):
        return {"percent": round(100 * hits / whole, 1) if whole else None, "95ci": interval(hits, whole), "count": hits}
    return {
        "top1": rate(sum(top1)),
        "top5": rate(sum(top5)),
        "top5_percent_lowest_and_highest_signer": [round(float(signer_rates[0]), 1), round(float(signer_rates[-1]), 1)],
        "not_sure": rate(total - sum(answered)),
        "answered": sum(answered),
        "answered_correct": rate(sum(a and t for a, t in zip(answered, top1)), sum(answered)),
        "no_suggestions": rate(sum(not r["words"] for r in results)),
        "reasons": dict(Counter(r["reason"] for r in results).most_common()),
    }


def time_lookups(jobs):
    """Milliseconds per recognition in one process with one math thread."""
    taken = []
    for path, _, _ in jobs:
        request = request_for(path)
        if request is None:
            continue
        start = time.perf_counter()
        server.recognize_sign(request)
        taken.append(1000 * (time.perf_counter() - start))
    return {"median": round(float(np.median(taken))), "p95": round(float(np.percentile(taken, 95)))}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=SPLITS, required=True)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--out")
    args = parser.parse_args()
    started = time.time()
    with (CLIPS / "selection.csv").open(encoding="utf-8") as f:
        rows = [row for row in csv.DictReader(f) if row["split"] == SPLITS[args.split]]
    jobs = [((CLIPS / "hands" / r["video"]).with_suffix(".npz"), r["key"], r["signer"]) for r in rows]
    ready = [job for job in jobs if job[0].is_file()]
    if len(ready) < len(jobs):
        print(f"WARNING: only {len(ready)} of {len(jobs)} clips are ready")
        if args.split == "test":
            sys.exit("The final test needs every clip.")
    with ProcessPoolExecutor(args.workers, initializer=_start_worker) as pool:
        results = list(pool.map(_evaluate, ready, chunksize=8))
    _start_worker()
    output = {
        "measured": time.strftime("%Y-%m-%d"),
        "split": args.split,
        "clips": len(results),
        "signs": len({r["key"] for r in results}),
        "signers": len({r["signer"] for r in results}),
        "settings": server._recognition_config_snapshot(),
        "milliseconds_per_lookup": time_lookups(random.Random(0).sample(ready, min(60, len(ready)))),
        "summary": summarize(results),
    }
    text = json.dumps(output, indent=1)
    print(text)
    print(f"{time.time() - started:.0f} s")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
