"""Offline-only calibration. Supply five or more separate utterances per speaker."""

import argparse
import json
from pathlib import Path

from app.audio import decode_bytes
from app.core import Settings
from app.speech import aggregate, classify, fingerprint, load


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--speaker", action="append", nargs="+", type=Path, required=True
    )
    parser.add_argument("--reject", type=float)
    parser.add_argument("--accept", type=float)
    opts = parser.parse_args()
    if len(opts.speaker) < 2 or any(len(group) < 5 for group in opts.speaker):
        parser.error(
            "Provide at least two --speaker groups with 3 enrollment, 1 tuning and 1+ evaluation clips"
        )
    settings = Settings()
    engine = load(settings)
    groups = []
    seen = set()
    for files in opts.speaker:
        group = []
        for path in files:
            with path.open("rb") as stream:
                clip = decode_bytes(
                    stream.read(settings.max_audio_bytes + 1),
                    settings.max_audio_bytes,
                    settings.max_audio_seconds,
                )
            digest = fingerprint(clip)
            if digest in seen:
                parser.error("Recording reused across trials")
            seen.add(digest)
            group.append(engine.embed(clip))
        groups.append(group)
    profiles = [aggregate(g[:3], -1.0) for g in groups]
    genuine = []
    other = []
    for i, ref in enumerate(profiles):
        for j, g in enumerate(groups):
            (genuine if i == j else other).append(float(ref @ g[3]))
    print(
        json.dumps(
            {
                "tuning_genuine": genuine,
                "tuning_unrelated": other,
                "minimum_reference_similarity": min(
                    float(g[i] @ g[j])
                    for g in groups
                    for i in range(3)
                    for j in range(i)
                ),
            }
        )
    )
    if opts.accept is None and opts.reject is None:
        low = max(0, max(other))
        high = min(genuine)
        if high <= low:
            parser.error(
                "Overlapping tuning scores. Collect more trials before choosing thresholds."
            )
        reject = low + (high - low) / 3
        accept = high - (high - low) / 3
    else:
        reject, accept = opts.reject, opts.accept
        if reject is None or accept is None or not 0 <= reject < accept <= 1:
            parser.error("Set both valid cutoffs")
    for group in groups:
        aggregate(group[:3], reject)
    print(json.dumps({"reject": reject, "accept": accept}))
    for same in (True, False):
        scores = [
            float(ref @ x)
            for i, ref in enumerate(profiles)
            for j, g in enumerate(groups)
            if (i == j) == same
            for x in g[4:]
        ]
        states = [classify(x, reject, accept) for x in scores]
        print(
            json.dumps(
                {
                    "genuine": same,
                    "scores": scores,
                    "n": len(states),
                    "repeats": states.count("REPEAT"),
                    "repeat_rate": states.count("REPEAT") / len(states),
                    "false_reject_rate" if same else "false_accept_rate": states.count(
                        "REJECTED" if same else "VERIFIED"
                    )
                    / len(states),
                }
            )
        )


if __name__ == "__main__":
    main()
