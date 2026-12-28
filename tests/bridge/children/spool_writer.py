"""Child process for the parallel-append test: appends big hook records through the real bridge."""
import io
import json
import sys
from pathlib import Path

from gyrus.bridge import main


def run(home: str, sid: str, count: int) -> None:
    payload = json.dumps({"hook_event_name": "Stop", "last_assistant_message": "x" * 20_000})
    for _ in range(count):
        main(["bridge", "hook", sid], io.StringIO(payload), io.StringIO(), Path(home))


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], int(sys.argv[3]))
