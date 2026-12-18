"""One short-lived recovery process per dock session; no network or app input.

Run with Blender's bundled Python, never Blender.exe. Restore a borderless or
hidden Cascadeur window if the Blender process exits/crashes. PID creation time
and executable identity prevent touching a subsequently reused process/window.
"""
import json
from pathlib import Path
import sys
import time

from window_dock import NativeWindows


def watch(state_path):
    state_path = Path(state_path)
    native = NativeWindows()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    ready = state_path.with_suffix(".ready")
    ready.write_text("ready", encoding="ascii")
    try:
        while True:
            if not state_path.exists():
                return
            if not native.valid(state["window"]):
                return
            if native.process_identity(state["host"]["pid"]) != state["host"]:
                native.restore(state["window"])
                return
            time.sleep(0.5)
    finally:
        for path in (state_path, ready):
            path.unlink(missing_ok=True)
        try:
            state_path.parent.rmdir()
        except OSError:
            pass


if __name__ == "__main__":
    watch(sys.argv[1])
