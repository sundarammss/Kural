"""Prepare public FSDD recordings locally for an offline regression, never upload."""

import io
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import soundfile as sf


def main() -> None:
    root = Path("models/probes/fsdd")
    with ZipFile(root / "samples.zip") as z:
        folder = next(
            n.split("/recordings/")[0] for n in z.namelist() if "/recordings/" in n
        )
        for name in ("jackson", "nicolas"):
            for i in range(5):
                clips = []
                for digit in range(10):
                    content = z.read(f"{folder}/recordings/{digit}_{name}_{i}.wav")
                    data, rate = sf.read(io.BytesIO(content))
                    if rate != 8000:
                        raise ValueError("Unexpected sample rate")
                    clips.append(data)
                sf.write(root / f"{name}{i}.wav", np.concatenate(clips), 8000)


if __name__ == "__main__":
    main()
