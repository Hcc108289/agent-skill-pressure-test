#!/usr/bin/env python3
"""Offline sample replay only; uses built-in Python modules; no install or network."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import webbrowser

ROOT = Path(__file__).resolve().parent

def main():
    args = argparse.ArgumentParser(description="Recheck only the synthetic A/B sample; no AI.")
    args.add_argument("--check", action="store_true", help="Check resources without creating reports")
    args.add_argument("--open", action="store_true", help="Open a local report in your browser")
    options = args.parse_args()
    if sys.version_info < (3,10):
        raise RuntimeError("Need Python 3.10 or newer. Offline read-only report: demo-report/index.html")
    for name in ["SKILL.md", "cases/suite.json", "demo-report/index.html", "demo-report/report.json",
                 "runner/check.py", "runs/A", "runs/B"]:
        if not (ROOT / name).exists():
            raise RuntimeError("Missing: " + name + ". Extract the whole ZIP, not a single file.")
    if options.check:
        print("Python %s and required files found. No model was called." % sys.version.split()[0])
        return 0
    out = ROOT / "local-reports" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    out.parent.mkdir(exist_ok=True)
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", "runner/check.py", "--suite", "cases/suite.json",
                 "--run", "runs/A", "--against", "runs/B", "--out", str(out)], cwd=ROOT, check=False, timeout=90)
    if result.returncode:
        raise RuntimeError("Replay did not finish. Check folder permissions and file integrity.")
    actual = json.loads((out / "report.json").read_text(encoding="utf-8"))
    expected = json.loads((ROOT / "demo-report" / "report.json").read_text(encoding="utf-8"))
    if actual != expected:
        raise RuntimeError("Replay differs from the bundled report. Review the output before relying on it.")
    print("Synthetic replay OK. Differences between A/B are intentional. No model was called.")
    print("SHA256", sha256((out / "report.json").read_bytes()).hexdigest())
    print("Open:", (out/"index.html").relative_to(ROOT))
    if options.open:
        webbrowser.open((out/"index.html").as_uri())
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print("Cannot run:", str(exc), file=sys.stderr)
        raise SystemExit(1)
