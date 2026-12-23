"""Fetch part of ASL Citizen and track the hands the way the /speak page does.

ASL Citizen is for non-commercial research only, and neither the videos nor
anything derived from them may be shared: everything goes to
asl_citizen_source/, which git ignores. Read the licence first:
https://www.microsoft.com/en-us/research/project/asl-citizen/dataset-license/

    .venv-b312/Scripts/python prepare_asl_citizen.py --accept-licence [--tune 2000] [--test 4000]

Clips of signs we also have are picked at random with a fixed seed: tuning clips
from the dataset's validation signers, test clips from its test signers. They are
read straight out of the remote zip, so the full 42.8 GB is not needed.
Finished clips are kept, so the script can be stopped and restarted.
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import random
import re
import struct
import time
import urllib.request
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import numpy as np

HERE = Path(__file__).resolve().parent
LEXICON = HERE / "lexicon_wlasl"
OUT = HERE / "asl_citizen_source"
URL = "https://download.microsoft.com/download/b/8/8/b88c0bae-e6c1-43e1-8726-98cf5af36ca4/ASL_Citizen.zip"
MAX_FPS = 30  # what a webcam delivers to the page


def sign_key(gloss: str) -> str:
    """'ICECREAM' and 'ice cream' are one sign; so are the variants 'AXE1' and 'AXE2'."""
    key = re.sub(r"[^a-z0-9]", "", gloss.lower())
    return re.sub(r"(?<=[a-z])\d+$", "", key)


# --- Remote zip ---------------------------------------------------------------

def read_range(first: int, last: int) -> bytes:
    for attempt in range(8):
        try:
            request = urllib.request.Request(URL, headers={"Range": f"bytes={first}-{last}"})
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
                if response.status == 206 and len(data) == last - first + 1:
                    return data
        except OSError:
            pass
        time.sleep(2 * (attempt + 1))
    raise RuntimeError("download failed repeatedly")


class RemoteFile(io.RawIOBase):
    def __init__(self):
        with urllib.request.urlopen(urllib.request.Request(URL, method="HEAD"), timeout=60) as response:
            self.size = int(response.headers["Content-Length"])
        self.position = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = offset + (0, self.position, self.size)[whence]
        return self.position

    def readinto(self, buffer):
        count = min(len(buffer), self.size - self.position)
        if count <= 0:
            return 0
        buffer[:count] = read_range(self.position, self.position + count - 1)
        self.position += count
        return count


def fetch_video(entry: zipfile.ZipInfo, target: Path) -> Path:
    if target.is_file():
        return target
    # Local header: 30 bytes, then a name and extra field whose lengths it holds.
    data = read_range(entry.header_offset, entry.header_offset + 30 + 1024 + entry.compress_size)
    name, extra = struct.unpack("<HH", data[26:30])
    body = data[30 + name + extra:][: entry.compress_size]
    video = zlib.decompress(body, -15) if entry.compress_type == zipfile.ZIP_DEFLATED else body
    if zlib.crc32(video) != entry.CRC:
        raise RuntimeError(f"damaged download: {target.name}")
    part = target.with_suffix(".part")
    part.write_bytes(video)
    part.replace(target)
    return target


# --- Hand tracking --------------------------------------------------------------

def track(video: Path, target: Path) -> None:
    """Save hands as (frames, left/right, 21, 3), zeros where not detected, with the settings of index.html."""
    import cv2
    import mediapipe as mp

    cv2.setNumThreads(1)
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS) or MAX_FPS
    step, due, index = max(1.0, fps / MAX_FPS), 0.0, 0
    hands, size = [], (0, 0)
    with mp.solutions.hands.Hands(max_num_hands=2, model_complexity=1,
                                  min_detection_confidence=0.7, min_tracking_confidence=0.5) as tracker:
        while True:
            ok, image = capture.read()
            if not ok:
                break
            index += 1
            if index - 1 < due:
                continue
            due += step
            size = image.shape[1], image.shape[0]
            result = tracker.process(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            frame = np.zeros((2, 21, 3), np.float32)
            for landmarks, side in zip(result.multi_hand_landmarks or [], result.multi_handedness or []):
                # The image is not mirrored, so 'Left' is the signer's right hand, as in index.html.
                frame[1 if side.classification[0].label == "Left" else 0] = [(p.x, p.y, p.z) for p in landmarks.landmark]
            hands.append(frame)
    capture.release()
    with open(target.with_suffix(".part"), "wb") as f:
        np.savez_compressed(f, hands=np.array(hands, np.float32).reshape(-1, 2, 21, 3), size=size, fps=fps / step)
    target.with_suffix(".part").replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--accept-licence", action="store_true", required=True)
    parser.add_argument("--tune", type=int, default=2000)
    parser.add_argument("--test", type=int, default=4000)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = parser.parse_args()
    started = time.time()
    for folder in ("videos", "hands"):
        (OUT / folder).mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(io.BufferedReader(RemoteFile(), 1 << 20)) as archive:
        entries = {Path(e.filename).name: e for e in archive.infolist()}
        for name in ("val.csv", "test.csv"):
            if not (OUT / name).is_file():
                (OUT / name).write_bytes(archive.read(entries[name]))
    with (LEXICON / "index.csv").open(encoding="utf-8") as f:
        ours = {sign_key(row["glosses"]) for row in csv.DictReader(f)}

    jobs = []
    for split, count in (("val", args.tune), ("test", args.test)):
        with (OUT / f"{split}.csv").open(encoding="utf-8-sig") as f:
            shared = [row for row in csv.DictReader(f) if sign_key(row["Gloss"]) in ours]
        random.Random(0).shuffle(shared)
        print(f"{split}: {len(shared)} clips of shared signs, using {min(count, len(shared))}", flush=True)
        jobs += [(split, row) for row in shared[:count]]
    with (OUT / "selection.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["split", "video", "signer", "gloss", "key"])
        writer.writerows([s, r["Video file"], r["Participant ID"], r["Gloss"], sign_key(r["Gloss"])] for s, r in jobs)

    names = [row["Video file"] for _, row in jobs]
    todo = [n for n in names if not (OUT / "hands" / n).with_suffix(".npz").is_file()]
    failed = 0
    with ThreadPoolExecutor(8) as downloads, ProcessPoolExecutor(args.workers) as trackers:
        fetching = {downloads.submit(fetch_video, entries[n], OUT / "videos" / n): n for n in todo}
        tracking = {}
        for done in as_completed(fetching):
            name = fetching[done]
            try:
                tracking[trackers.submit(track, done.result(), (OUT / "hands" / name).with_suffix(".npz"))] = name
            except RuntimeError as error:
                failed += 1
                print(name, error, flush=True)
            if len(tracking) % 500 == 0:
                print(f"{len(tracking)}/{len(todo)} fetched, {time.time() - started:.0f} s", flush=True)
        for done in as_completed(tracking):
            if done.exception():
                failed += 1
                print(tracking[done], repr(done.exception()), flush=True)
    print(f"{len(names) - failed} of {len(names)} clips ready, {failed} failed, {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
