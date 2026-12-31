"""Reproducible v0.9.2 acceptance, with one immutable folder per invocation."""

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
PY = sys.executable
IMAGE = os.getenv("TRUEINTENT_VERIFY_IMAGE", "trueintent:verify-v092")
SUITES = ["prepare", "regression", "browser", "ocr", "docker"]


class Blocked(Exception):
    pass


def write(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


def execute(args, timeout=300, log=None):
    if not shutil.which(str(args[0])):
        raise Blocked("missing " + str(args[0]))
    proc = subprocess.run(
        args,
        check=False,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        encoding="utf8",
        errors="replace",
    )
    if log:
        clean = proc.stdout.replace(str(ROOT), ".").replace(str(Path.home()), "<home>")
        log.write_text(
            re.sub(r"(?i)(token|api_key|cookie)=[^ &\n]+", r"\1=[removed]", clean),
            encoding="utf8",
        )
    if proc.returncode:
        raise ValueError(
            f"{args[0]} exit {proc.returncode} ({log.name if log else 'check environment'})"
        )
    return proc.stdout.strip()


def browser_path():
    return Path(
        os.getenv("CHROME_PATH")
        or execute(
            [
                "node",
                "-e",
                "console.log(require('./frontend/node_modules/playwright').chromium.executablePath())",
            ]
        )
    )


def prepare(out, tmp):
    missing = []
    for mod in [
        "pytest",
        "fastapi",
        "catboost",
        "sklearn",
        "pandas",
        "PIL",
        "psutil",
        "onnxruntime",
        "rapidocr_onnxruntime",
    ]:
        if not importlib.util.find_spec(mod):
            missing.append(mod)
    for cmd in ["node", "npm", "docker"]:
        if not shutil.which(cmd):
            missing.append(cmd)
    if not (ROOT / "frontend/node_modules/playwright").exists():
        missing.append("npm ci")
    elif not browser_path().is_file():
        missing.append("Chromium or CHROME_PATH")
    if not missing:
        from trueintent.ocr_local import status

        if not status()["available"]:
            missing.append("OCR weights")
        try:
            execute(["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"])
        except ValueError:
            missing.append("docker build -t " + IMAGE + " .")
    if missing:
        raise Blocked(", ".join(missing))
    return {
        "node": execute(["node", "-v"]),
        "python": platform.python_version(),
        "image": IMAGE,
    }


def regression(out, tmp):
    from trace_v092 import nodes_from_xml

    failed = []
    for path in sorted((ROOT / "extensions/chrome-sidebar").glob("*.js")):
        try:
            execute(["node", "--check", str(path)], log=out / (path.name + ".log"))
        except ValueError:
            failed.append(path.name)
    for label, cmd in [
        (
            "build",
            ["node", "frontend/node_modules/typescript/bin/tsc", "-b", "frontend"],
        ),
        (
            "vite",
            ["node", "frontend/node_modules/vite/bin/vite.js", "build", "frontend"],
        ),
        ("capture", ["node", "scripts/capture_v092.cjs"]),
    ]:
        try:
            execute(cmd, log=out / (label + ".log"))
        except ValueError:
            failed.append(label)
    os.environ["TI_GH_EVIDENCE"] = str((out / "journey-training.json").resolve())
    baseline = (
        (ROOT / "reports/v092/baseline-nodes.txt")
        .read_text(encoding="utf8")
        .splitlines()
    )
    test = [
        PY,
        "-m",
        "pytest",
        "backend/tests",
        "-q",
        "-ra",
        "--tb=short",
        "--basetemp=" + str(tmp / "pytest"),
    ]
    try:
        execute(
            [*test, "--junitxml=" + str(tmp / "suite.xml")], 1800, out / "pytest.log"
        )
    except ValueError:
        failed.append("pytest")
    try:
        execute([PY, "scripts/legacy_v092.py", str(out)], 300, out / "legacy.log")
    except ValueError:
        failed.append("old_version_replay")
    nodes = nodes_from_xml(tmp / "suite.xml")
    write(out / "nodes.json", nodes)
    missing = sorted(set(baseline) - nodes.keys())
    skipped = [name for name, v in nodes.items() if v == "skipped"]
    if missing or any(name not in baseline for name in skipped):
        failed.append("baseline_or_new_skip")
    return {
        "status": "failed" if failed else "passed",
        "counts": dict(Counter(nodes.values())),
        "baseline": len(baseline),
        "missing": missing,
        "skipped": skipped,
        "failed": failed,
    }


def browser(out, tmp):
    if not browser_path().is_file():
        raise Blocked("missing Chromium")
    os.environ.update(PYTHON_BINARY=PY, JOURNEY_OUTPUT=str(out))
    execute(["node", "scripts/browser_v092.cjs"], 480, out / "browser.log")
    report = json.loads((out / "mv3.json").read_text(encoding="utf8"))
    assert report["passed"] and not report["errors"]
    return {"requests": len(report["network"]), "checks": report["checks"]}


def ocr(out, tmp):
    from trueintent.ocr_local import status

    if not status()["available"] or not importlib.util.find_spec("psutil"):
        raise Blocked("install backend/requirements-ocr.txt")
    if not any(
        Path(f).exists()
        for f in (
            "C:/Windows/Fonts/msyh.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        )
    ):
        raise Blocked("install Noto Sans CJK")
    execute([PY, "scripts/ocr_v092.py", str(out)], 240, out / "ocr.log")
    data = json.loads((out / "ocr.json").read_text(encoding="utf8"))
    return {k: v for k, v in data.items() if k not in ("example", "environment")}


def docker(out, tmp):
    try:
        image_id = execute(["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"])
    except ValueError as e:
        raise Blocked("prepare image with docker build -t " + IMAGE + " .") from e
    project = "ti092" + uuid.uuid4().hex[:12]
    config = tmp / "compose.json"
    write(
        config,
        {
            "services": {
                "app": {
                    "image": image_id,
                    "pull_policy": "never",
                    "ports": ["127.0.0.1::8000"],
                    "volumes": ["isolated:/app/data"],
                    "environment": {"TRUEINTENT_LOOPBACK_CONTAINER": "1"},
                }
            },
            "volumes": {"isolated": {}},
        },
    )
    compose = ["docker", "compose", "-f", str(config), "-p", project]
    try:
        execute(
            [*compose, "up", "-d", "--no-build", "--pull", "never"],
            log=out / "docker.log",
        )
        endpoint = (
            "http://" + execute([*compose, "port", "app", "8000"]).splitlines()[-1]
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def fetch(path, data=None):
            req = urllib.request.Request(
                endpoint + path,
                data=json.dumps(data).encode() if data else None,
                headers={"Content-Type": "application/json"},
            )
            with opener.open(req, timeout=8) as r:
                return r.read()

        for n in range(40):
            try:
                health = json.loads(fetch("/api/health"))
                break
            except OSError:
                if n == 39:
                    raise
                time.sleep(1)
        assert b'<div id="root">' in fetch("/")
        for key in ("aa-stability", "hillstrom-email-rct"):
            data = json.loads(fetch("/api/research/" + key))
            assert data and data.get("evaluation_status") != "not_run"
        q = json.loads(
            (ROOT / "examples/v092/quote-parallel.json").read_text(encoding="utf8")
        )["input"]
        result = json.loads(fetch("/api/promotions/quote", q))
        assert result["scenarios"][0]["checkout_pay_now_fen"] == 90000
        assert not json.loads(fetch("/api/materials/ocr-local/status"))["available"]
        return {
            "image_id": image_id,
            "health": health,
            "checkout_pay_now_fen": 90000,
            "research": 2,
        }
    finally:
        execute([*compose, "down", "-v"], log=out / "docker-cleanup.log")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--suite", choices=SUITES + ["all-offline", "field"], required=True
    )
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if (
        args.suite == "field"
        and args.manifest
        and args.out.resolve().is_relative_to(ROOT)
    ):
        print("现场输出须使用外部私有目录")
        return 2
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    out = args.out.resolve() / run_id
    out.mkdir(parents=True)
    scratch = ROOT / ".tmp"
    scratch.mkdir(exist_ok=True)
    os.environ.update(
        PYTHONPATH=str(ROOT / "backend") + os.pathsep + str(ROOT), PYTHONUTF8="1"
    )
    results = {}
    suites = SUITES if args.suite == "all-offline" else [args.suite]
    print(out, flush=True)
    for name in suites:
        tmp = Path(tempfile.mkdtemp(prefix="verify-" + name + "-", dir=scratch))
        os.environ.update(
            TRUEINTENT_DB=str(tmp / "db.sqlite3"),
            TMP=str(tmp),
            TEMP=str(tmp),
            TMPDIR=str(tmp),
        )
        start = time.monotonic()
        try:
            if name == "field":
                from field_v092 import run

                result = run(args.manifest, out)
            else:
                result = globals()[name](out, tmp)
            result.setdefault("status", "passed")
        except Blocked as e:
            result = {"status": "blocked", "reason": str(e)}
        except Exception as e:  # noqa: BLE001 - keep independent suites running and report each failure
            result = {
                "status": "failed",
                "reason": type(e).__name__
                + (": " + str(e)[:240] if name != "field" else ""),
            }
        results[name] = dict(result, duration_s=round(time.monotonic() - start, 2))
        write(out / (name + "-result.json"), results[name])
        print(name, results[name]["status"], flush=True)
    if args.suite == "all-offline" and all(
        r["status"] == "passed" for r in results.values()
    ):
        from trace_v092 import trace

        try:
            tally = trace(out)
            results["trace"] = {
                "status": "passed" if tally == {"passed": 100} else "failed",
                "cases": tally,
            }
        except (ValueError, KeyError, OSError) as exc:
            results["trace"] = {"status": "failed", "reason": str(exc)}
    codes = {"passed": 0, "failed": 1, "blocked": 2}
    statuses = [codes.get(r["status"], 1) for r in results.values()]
    code = 1 if 1 in statuses else max(statuses)
    write(
        out / "summary.json",
        {
            "run_id": run_id,
            "suites": results,
            "exit_code": code,
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
