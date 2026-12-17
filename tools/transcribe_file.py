"""What Explorer's "Transcribe with LocalFlow" runs (see localflow/explorer_menu.py).

    python -I tools/transcribe_file.py FILE
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from localflow.filetranscribe import run  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: transcribe_file.py FILE")
    sys.exit(run(sys.argv[1], dialog=True))
