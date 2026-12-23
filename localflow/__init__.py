"""LocalFlow: fully local push-to-talk dictation for Windows 11."""

__version__ = "0.6.0"

import os

# Before numpy is imported: its OpenBLAS would start a thread for every core, each with its own buffer,
# for work that takes a few milliseconds. One saves 480 MB of committed memory.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
