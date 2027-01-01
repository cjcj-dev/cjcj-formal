"""Expose standalone sources at the paths hashed by historical proof suites."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory


@contextmanager
def witness_root(checkout):
    if checkout is None or not (checkout / "libs/std").is_dir():
        yield checkout
        return

    # ObjectPoolWeakRef also probes one file outside the old stdlib subtree.
    # Preserve the exact 9343ef9 input, not a substitute from today's runtime.
    barrier = Path(__file__).resolve().parents[1] / "fixtures/9343ef9/zBarrier.cpp.txt"
    data = barrier.read_bytes()
    if sha256(data).hexdigest() != "6145267ad1fb89eea61ebb449afefe72b5133c7a4eebbbb7098573a7b0f54804":
        raise ValueError(f"Changed ObjectPoolWeakRef source: {barrier}")
    with TemporaryDirectory(prefix="formal-std-") as view:
        root = Path(view).resolve()
        # Wave 31 checks that even resolved source paths stay inside the pin.
        for directory in ("libs", "third_party"):
            if (checkout / directory).is_dir():
                copytree(checkout / directory, root / "stdlib" / directory, symlinks=True)
        target = root / "runtime/src/Heap/z/zBarrier.cpp"
        target.parent.mkdir(parents=True)
        target.write_bytes(data)
        yield root
