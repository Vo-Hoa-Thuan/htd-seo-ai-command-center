"""Offline regression runner: 120s per module, 1800s total, no automatic retries."""
from pathlib import Path
import argparse
from datetime import datetime, timezone
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from recovery_verify import bounded

MAX_SUITE_SECONDS = 120.0
MAX_TOTAL_SECONDS = 1800.0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args(argv)
    started = time.monotonic()
    failures = 0
    modules = sorted((ROOT / "tests").glob("test_*.py"))
    logs = args.output_dir or ROOT / 'logs' / ('regression_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f'))
    logs = logs.resolve()
    if not logs.is_relative_to((ROOT / 'logs').resolve()):
        parser.error('output-dir must be inside the project logs directory')
    logs.mkdir(parents=True, exist_ok=False)
    print(f'EVIDENCE: {logs}', flush=True)
    results = []
    for module in modules:
        remaining = MAX_TOTAL_SECONDS - (time.monotonic() - started)
        if remaining <= 0:
            results.append(f"{module.name} | TIMEOUT | 0s | Full-suite budget exhausted | NOT_RUN")
            failures += 1
            break
        before = time.monotonic()
        code = bounded(["-q", str(module), "-p", "no:cacheprovider", "--tb=short",
                        f"--junitxml={logs / ('regression_' + module.stem + '.xml')}"],
                       min(MAX_SUITE_SECONDS, remaining))
        state = "PASS" if code == 0 else "TIMEOUT" if code == 124 else "FAIL"
        line = f"{module.name} | {state} | {time.monotonic()-before:.2f}s | exit={code} | See matching JUnit XML"
        print(line, flush=True)
        results.append(line)
        failures += code != 0
    (logs / "recovery_regression.log").write_text("\n".join(results) + "\n", encoding="utf-8")
    print(f"RESULT: {'FAIL' if failures else 'PASS'} | {time.monotonic()-started:.2f}s", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
