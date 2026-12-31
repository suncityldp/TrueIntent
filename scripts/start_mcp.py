"""Launch from a checkout using the same runtime as the local workbench."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--xhs",
        metavar="JSON",
        help="Local skill invocation from a UTF-8 file or - for stdin",
    )
    options = parser.parse_args()
    override = os.environ.get("TRUEINTENT_PYTHON")
    relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    candidates = (
        [Path(override)]
        if override
        else [
            ROOT / ".tmp/v092" / relative,
            ROOT / ".venv" / relative,
            Path(sys.executable),
        ]
    )
    interpreter = next((p.absolute() for p in candidates if p.is_file()), None)
    if not interpreter:
        parser.error("请核对 TRUEINTENT_PYTHON 或项目虚拟环境。")
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "backend"),
        "PYTHONUTF8": "1",
        "PYTHONNOUSERSITE": "1",
    }
    env.pop("PYTHONHOME", None)
    module = "trueintent.xhs_cli" if options.xhs else "trueintent.mcp_server"
    # Resolve caller-relative paths before changing the working directory.
    args = (
        []
        if not options.xhs
        else ["-" if options.xhs == "-" else str(Path(options.xhs).absolute())]
    )
    command = [str(interpreter), "-B", "-m", module, *args]
    # Inherit both pipes. On Windows os.execv can return control to the MCP host early.
    if os.name != "nt":
        os.chdir(ROOT)
        os.execve(str(interpreter), command, env)
    return subprocess.call(command, cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
