"""Linux process high-water mark, including loaded libraries."""

import json
import resource
from contextlib import contextmanager
from time import perf_counter


@contextmanager
def timed(stage):
    start = perf_counter()
    try:
        yield
    finally:
        print(
            json.dumps(
                {
                    "stage": stage,
                    "ms": round((perf_counter() - start) * 1000, 3),
                    "peak_mib": round(
                        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2
                    ),
                }
            ),
            flush=True,
        )
