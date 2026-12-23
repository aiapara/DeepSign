"""Measure sign recognition on WLASL clips that were not used to build the lexicon.

Needs the Kaggle "MuteMotion: WLASL MediaPipe Encoded" files landmarks_V2.npz and
WLASL_parsed_data.json in wlasl_processed_source/archive/, and WLASL_v0.3.json in
wlasl_processed_source/. See docs/recognition-accuracy.md.

    python evaluate_recognition.py --out result.json [--sample 3000]

1. Find the clip each imported sign was made from: importing only scaled, shifted
   and lightly smoothed it, so frame count, hand visibility and hand shapes match.
2. Test every other clip of those signs, minus possible copies of the source clip.
3. Send the hands through the server's own /recognize function.
4. Repeat step 3 with references taken from the source clips before the importer
   smoothed them, and count the signs that smoothing pulled out of place.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # one thread per worker process

import numpy as np

HERE = Path(__file__).resolve().parent
LEXICON = HERE / "lexicon_wlasl"
SOURCE = HERE / "wlasl_processed_source"
ARCHIVE = SOURCE / "archive"
LANDMARKS = ARCHIVE / "landmarks_V2.npz"
IMPORTED_POINTS = 178  # signs built from videos kept all 586 points
PIXELS = np.array([640, 480, 1], dtype=np.float32)  # scale used by import_processed_wlasl.py

SOURCE_MAX_DISTANCE = 0.08  # mean landmark distance, in units of hand size
COPY_MAX_DISTANCE = 0.10
COPY_MIN_AGREEMENT = 0.90  # share of frames where the same hands are visible

MIN_SIGN_FRAMES = 10  # index.html ignores shorter gestures
MAX_SIGN_FRAMES = 120  # index.html sends the buffer at this length

SMOOTHING_WINDOW = 5  # default of import_processed_wlasl.py
DAMAGED_WRIST_PIXELS = 20  # in the 640x480 source frame

INPUTS = {
    "as_intended": "hands labelled correctly, 0-1 coordinates",
    "hands_swapped": "left and right swapped, 0-1 coordinates",
    "lexicon_scale": "hands labelled correctly, scaled like the lexicon",
}
UNDAMAGED = "undamaged_references"
CONDITIONS = {**INPUTS, UNDAMAGED: "same input as as_intended, traced signs replaced by their unsmoothed source clips"}


# --- Hand landmarks ---------------------------------------------------------

def _read_hands(keys):
    with np.load(LANDMARKS) as archive:
        # Order in the file: right hand, left hand, then points not used here.
        return [(int(key), archive[key][:, :42].astype(np.float32)) for key in keys]


def load_hands(pool) -> dict[int, np.ndarray]:
    with np.load(LANDMARKS) as archive:
        keys = archive.files
    return dict(item for part in pool.map(_read_hands, [keys[i::48] for i in range(48)]) for item in part)


def split_hands(clip):
    clip = np.nan_to_num(clip)
    return clip[:, 21:42], clip[:, :21]  # left, right


def visible(hand):
    return np.abs(hand[:, :, :2]).sum((1, 2)) > 0


# --- Which clip did each sign come from? --------------------------------------

def _shape(hand):
    """Hand shape per frame: wrist at the origin, size 1, NaN where not visible."""
    hand = hand[:, :, :2].astype(np.float64)
    seen = visible(hand)
    hand = hand - hand[:, :1]
    size = np.linalg.norm(hand, axis=2).max(1)
    seen &= size > 1e-9
    hand /= np.where(size > 1e-9, size, 1)[:, None, None]
    hand[~seen] = np.nan
    return hand


def _distance(reference, clip):
    frames = np.round(np.linspace(0, len(clip[0]) - 1, len(reference[0]))).astype(int)
    distances, agreement = [], []
    for ref, other in zip(reference, clip):
        other = other[frames]
        ref_seen, other_seen = ~np.isnan(ref[:, 0, 0]), ~np.isnan(other[:, 0, 0])
        agreement.append((ref_seen == other_seen).mean())
        both = ref_seen & other_seen
        if both.any():
            distances.append(np.linalg.norm(ref[both] - other[both], axis=2).mean(1))
    return (float(np.median(np.concatenate(distances))) if distances else float("inf")), float(min(agreement))


def _compare_sign(job):
    path, clips = job
    from pose_format import Pose

    pose = Pose.read((LEXICON / path).read_bytes())
    if pose.body.data.shape[2] != IMPORTED_POINTS:
        return None
    data, confidence = np.ma.getdata(pose.body.data)[:, 0], pose.body.confidence[:, 0]
    reference, start = {}, 0
    for component in pose.header.components:
        end = start + len(component.points)
        if component.name.endswith("_HAND_LANDMARKS"):
            hand = np.array(data[:, start:end])
            hand[confidence[:, start:end].mean(1) <= 0.1] = 0
            reference[component.name] = _shape(hand)
        start = end
    reference = [reference["LEFT_HAND_LANDMARKS"], reference["RIGHT_HAND_LANDMARKS"]]
    return [
        (clip_id, len(clip) == len(data), *_distance(reference, [_shape(hand * PIXELS) for hand in split_hands(clip)]))
        for clip_id, clip in clips
    ]


def find_sources(pool, rows, by_gloss, hands):
    glosses = [row["glosses"].lower() for row in rows]
    jobs = [(row["path"], [(i, hands[i]) for i in by_gloss.get(g, [])]) for row, g in zip(rows, glosses)]
    sources, held_out, copies, untraced = {}, [], 0, 0
    for gloss, compared in zip(glosses, pool.map(_compare_sign, jobs, chunksize=20)):
        if compared is None:
            continue
        matches = [c for c in compared if c[1] and c[3] == 1.0 and c[2] < SOURCE_MAX_DISTANCE]
        if len(matches) != 1:
            untraced += 1
            continue
        sources[gloss] = matches[0][0]
        for clip_id, _, distance, agreement in compared:
            if clip_id == sources[gloss]:
                continue
            if distance < COPY_MAX_DISTANCE and agreement >= COPY_MIN_AGREEMENT:
                copies += 1
            else:
                held_out.append((clip_id, gloss))
    return sources, held_out, copies, untraced


# --- Damage from smoothing across gaps ----------------------------------------

def _smooth_like_import(hand):
    """smooth_data() from import_processed_wlasl.py, which needs MediaPipe to import."""
    from scipy.signal import savgol_filter

    seen = visible(hand)
    if len(hand) < SMOOTHING_WINDOW or seen.mean() < 0.5:
        return hand
    smoothed = savgol_filter(hand, SMOOTHING_WINDOW, 2, axis=0, mode="interp")
    smoothed[~seen] = 0
    return smoothed


def _beside_gap(seen):
    """Frames whose smoothing window includes a frame where the hand was not detected."""
    half = SMOOTHING_WINDOW // 2
    beside = np.convolve(~seen, np.ones(SMOOTHING_WINDOW), "same") > 0
    beside[:half] |= (~seen[:SMOOTHING_WINDOW]).any()  # the filter fits each end as one piece
    beside[-half:] |= (~seen[-SMOOTHING_WINDOW:]).any()
    return beside


def _smoothing_damage(job):
    """Furthest a wrist was moved, the same beside a gap, and how closely the stored sign matches."""
    path, clip = job
    from pose_format import Pose

    pose = Pose.read((LEXICON / path).read_bytes())
    data, stored, start = np.ma.getdata(pose.body.data)[:, 0], {}, 0
    for component in pose.header.components:
        stored[component.name] = np.array(data[:, start:start + len(component.points), :2])
        start += len(component.points)
    moved, moved_beside_gap, mismatch = 0.0, 0.0, 0.0
    for name, hand in zip(("LEFT_HAND_LANDMARKS", "RIGHT_HAND_LANDMARKS"), split_hands(clip)):
        seen, hand = visible(hand), hand * PIXELS
        if not seen.any():
            continue
        smoothed = _smooth_like_import(hand)[seen][:, :, :2]
        wrist = np.linalg.norm(smoothed[:, 0] - hand[seen][:, 0, :2], axis=1)
        moved = max(moved, float(wrist.max()))
        moved_beside_gap = max(moved_beside_gap, float((wrist * _beside_gap(seen)[seen]).max()))
        # The stored sign was also scaled and shifted: undo that, then compare.
        a, b = smoothed.reshape(-1, 2), stored[name][seen].reshape(-1, 2)
        a0, b0 = a - a.mean(0), b - b.mean(0)
        scale = (a0 * b0).sum() / (a0 ** 2).sum()
        mismatch = max(mismatch, float(np.abs(b0 / scale - a0).max()))
    return moved, moved_beside_gap, mismatch


# --- Recognition --------------------------------------------------------------

def _start_recognizer(source_clips=None):
    global server
    sys.path.insert(0, str(HERE))
    sys.stdout = open(os.devnull, "w")
    import server
    server._load_lexicon_features()
    for gloss, clip in (source_clips or {}).items():
        left, right = (hand * PIXELS for hand in split_hands(clip))
        frames = [(l if a else None, r if b else None)
                  for l, r, a, b in zip(left, right, visible(left), visible(right))]
        mean, sequence = server._hand_frames_to_features(frames)
        server._lexicon_features[gloss] = {"mean": mean, "sequence": sequence}


def _frames(left, right):
    seen = visible(left) | visible(right)  # the page only sends frames with a hand
    left_seen, right_seen = visible(left), visible(right)
    return [
        {
            "left_hand": left[f].tolist() if left_seen[f] else None,
            "right_hand": right[f].tolist() if right_seen[f] else None,
        }
        for f in np.flatnonzero(seen)[:MAX_SIGN_FRAMES]
    ]


def _answer(left, right):
    frames = _frames(left, right)
    if len(frames) < MIN_SIGN_FRAMES:
        return {"accepted": False, "top5": [], "reason": "too_few_frames"}
    answer = server.recognize_sign(server.RecognizeRequest(frames=frames))
    return {
        "accepted": answer["accepted"],
        "top5": [candidate["gloss"] for candidate in answer["candidates"]],
        "reason": answer["reason"].split(":")[0],
    }


def _recognize(job):
    clip_id, gloss, clip = job
    left, right = split_hands(clip)
    return {
        "clip": clip_id,
        "gloss": gloss,
        "as_intended": _answer(left, right),
        "hands_swapped": _answer(right, left),
        "lexicon_scale": _answer(left * PIXELS, right * PIXELS),
    }


def _recognize_undamaged(job):
    return _answer(*split_hands(job[2]))


def interval(hits, total):
    """95% Wilson interval, in percent."""
    if not total:
        return None
    p, z = hits / total, 1.96
    center = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return [round(float(100 * max(0.0, center - half)), 1), round(float(100 * (center + half)), 1)]


def summarize(results, name):
    total = len(results)
    top1 = sum(r[name]["top5"][:1] == [r["gloss"]] for r in results)
    top5 = sum(r["gloss"] in r[name]["top5"] for r in results)
    accepted = [r for r in results if r[name]["accepted"]]
    right = sum(r[name]["top5"][0] == r["gloss"] for r in accepted)
    percent = lambda part, whole: round(100 * part / whole, 1) if whole else None
    return {
        "clips": total,
        "top1_percent": percent(top1, total),
        "top1_95ci": interval(top1, total),
        "top5_percent": percent(top5, total),
        "top5_95ci": interval(top5, total),
        "not_sure_percent": percent(total - len(accepted), total),
        "answered": len(accepted),
        "answered_correct": right,
        "answered_correct_percent": percent(right, len(accepted)),
        "answered_correct_95ci": interval(right, len(accepted)),
        "reasons": dict(Counter(r[name]["reason"] for r in results).most_common()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", type=int, help="Test a random sample of this many clips (fixed seed).")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--out")
    parser.add_argument("--sources-out", help="Also save the source video of each traced sign.")
    args = parser.parse_args()
    started = time.time()
    if (LEXICON / "recognition_references.npz").is_file():
        sys.exit("The recognizer now uses every WLASL clip as a reference, so this would test it on clips it has seen.\n"
                 "Use evaluate_asl_citizen.py, or check out fa64558 to repeat the 22 December 2026 result.")

    rows = list(csv.DictReader((LEXICON / "index.csv").open(encoding="utf-8")))
    parsed = json.loads((ARCHIVE / "WLASL_parsed_data.json").read_text(encoding="utf-8"))
    video = [Path(sample["video_path"]).stem for sample in parsed]
    signer = {
        instance["video_id"]: instance["signer_id"]
        for entry in json.loads((SOURCE / "WLASL_v0.3.json").read_text(encoding="utf-8"))
        for instance in entry["instances"]
    }

    with ProcessPoolExecutor(args.workers) as pool:
        hands = load_hands(pool)
        by_gloss: dict[str, list[int]] = {}
        for i, sample in enumerate(parsed):
            if i in hands:
                by_gloss.setdefault(sample["gloss"].strip().lower(), []).append(i)
        sources, held_out, copies, untraced = find_sources(pool, rows, by_gloss, hands)
    print(f"{len(sources)} signs traced, {untraced} left out for matching no clip or several, "
          f"{copies} possible copies left out, {len(held_out)} clips to test", flush=True)

    # Never test a clip that any sign was built from, whatever its label.
    used_videos = {video[i] for i in sources.values()}
    held_out = [(i, gloss) for i, gloss in held_out if video[i] not in used_videos]
    random.Random(0).shuffle(held_out)
    tested = held_out[: args.sample] if args.sample else held_out

    test_jobs = [(i, g, hands[i]) for i, g in tested]
    with ProcessPoolExecutor(args.workers, initializer=_start_recognizer) as pool:
        results = list(pool.map(_recognize, test_jobs, chunksize=8))
        # Control: the clips the signs were built from must be recognized. This checks
        # the test itself and says nothing about accuracy.
        control_signs = random.Random(0).sample(sorted(sources), min(300, len(sources)))
        control_jobs = [(sources[g], g, hands[sources[g]]) for g in control_signs]
        control = list(pool.map(_recognize, control_jobs, chunksize=8))

    source_clips = {gloss: hands[i] for gloss, i in sources.items()}
    with ProcessPoolExecutor(args.workers, initializer=_start_recognizer, initargs=(source_clips,)) as pool:
        for items, jobs in ((results, test_jobs), (control, control_jobs)):
            for result, answer in zip(items, pool.map(_recognize_undamaged, jobs, chunksize=8)):
                result[UNDAMAGED] = answer
        paths = {row["glosses"].lower(): row["path"] for row in rows}
        damage = list(pool.map(_smoothing_damage, [(paths[g], clip) for g, clip in source_clips.items()], chunksize=20))
    for result in results:
        a, b = signer.get(video[result["clip"]]), signer.get(video[sources[result["gloss"]]])
        result["same_signer"] = None if a is None or b is None or min(a, b) < 0 else a == b
        result["clip"] = video[result["clip"]]

    groups = {
        "all": results,
        "different_signer": [r for r in results if r["same_signer"] is False],
        "same_signer": [r for r in results if r["same_signer"] is True],
    }
    summary = {name: {group: summarize(items, name) for group, items in groups.items()} for name in CONDITIONS}
    output = {
        "measured": time.strftime("%Y-%m-%d"),
        "signs_in_lexicon": len(rows),
        "signs_traced": len(sources),
        "signs_tested": len({r["gloss"] for r in results}),
        "possible_copies_left_out": copies,
        "clips_available": len(held_out),
        "clips_tested": len(results),
        "control_source_clips_top1_percent": {name: summarize(control, name)["top1_percent"] for name in CONDITIONS},
        "smoothing_damage": {
            "signs_checked": len(damage),
            "signs_with_wrist_moved_over_20px": sum(moved > DAMAGED_WRIST_PIXELS for moved, _, _ in damage),
            "of_those_beside_a_gap": sum(beside > DAMAGED_WRIST_PIXELS for _, beside, _ in damage),
            "largest_mismatch_with_stored_signs_px": round(max(mismatch for _, _, mismatch in damage), 4),
        },
        "conditions": CONDITIONS,
        "summary": summary,
    }
    print(json.dumps(output, indent=1))
    print(f"{time.time() - started:.0f} s")
    if args.out:
        compact = [[r["clip"], r["gloss"], r["same_signer"], *[[r[n]["accepted"], r[n]["top5"]] for n in CONDITIONS]] for r in results]
        output["result_fields"] = ["video_id", "gloss", "same_signer", *CONDITIONS]
        text = json.dumps(output, indent=1)
        lines = ",\n".join(json.dumps(item) for item in compact)
        Path(args.out).write_text(f'{text[:-2]},\n "results": [\n{lines}\n]}}\n', encoding="utf-8")
    if args.sources_out:
        Path(args.sources_out).write_text(
            json.dumps({g: video[i] for g, i in sorted(sources.items())}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
