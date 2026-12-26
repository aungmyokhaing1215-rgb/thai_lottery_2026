"""omega_run: offline dream-only by default; --online adds council then lab."""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
MODES = ("quick", "deep", "ultra", "omega", "research")
REQUIRED = ("roles", "rounds", "completed", "calls", "tokens", "hypotheses")


def _atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(data, handle, sort_keys=True, allow_nan=False)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _lock(handle):
    """Acquire an exclusive non-blocking lock; close releases it."""
    if os.name == "nt" or sys.platform.startswith("win"):
        import msvcrt
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _publish_json(out, name, data, publish):
    _atomic_json(out / name, data)
    if publish:
        _atomic_json(out.parent / name, data)


def _run_json(project, args):
    proc = subprocess.run([sys.executable, *args], cwd=str(project),
                          capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(f"{args[1]} exited {proc.returncode}: {proc.stderr.strip()}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{args[1]} printed invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"{args[1]} stdout must be a JSON object")
    return data


def _finite(value):
    return (not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(float(value)))


def _context(dream, worlds):
    if not _finite(dream.get("worlds")) or int(dream["worlds"]) != worlds:
        raise ValueError("dream worlds mismatch")
    groups = dream.get("groups")
    if not isinstance(groups, dict):
        raise ValueError("dream output missing groups object")
    clean = {}
    for key, stats in groups.items():
        if not isinstance(key, str) or not isinstance(stats, dict):
            raise ValueError("invalid dream group entry")
        item = {}
        for name in ("n", "mean_gain", "control_gain"):
            value = stats.get(name)
            if not _finite(value):
                raise ValueError(f"group {key!r} has invalid {name}")
            item[name] = value
        clean[key] = item
    return {"worlds": worlds, "groups": clean}


def run(argv=None, project=PROJECT):
    parser = argparse.ArgumentParser(prog="omega_run")
    parser.add_argument("--mode", choices=MODES, default="quick")
    parser.add_argument("--worlds", type=int, default=1000000)
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args(argv)
    if args.worlds <= 0:
        parser.error("--worlds must be positive")
    project = Path(project)
    out = project / "astra_runtime" / "omega" / f"{args.mode}_{args.worlds}"
    out.mkdir(parents=True, exist_ok=True)
    publish = args.mode == "omega" and args.worlds == 100000000
    dream_db = out / "dream.sqlite"
    council_db = out / "council.sqlite"
    lab_db = out / "lab.sqlite"
    with open(out / ".lock", "a") as lock:
        if not _lock(lock):
            print(f"[omega_run] busy: {args.mode}/{args.worlds} already running",
                  file=sys.stderr)
            return 75
        try:
            print(f"[dream] start mode={args.mode} worlds={args.worlds} db={dream_db}")
            dream = _run_json(project, ["-m", "omega_dream", "--db", str(dream_db),
                                        "--worlds", str(args.worlds)])
            context = _context(dream, args.worlds)
            _publish_json(out, "dream.json", dream, publish)
            print(f"[dream] done -> {out / 'dream.json'}")
            if not args.online:
                print("[omega_run] offline: dream only")
                return 0
            print("[council] start")
            import omega_council
            council = omega_council.run(str(council_db), context, args.mode)
            if not isinstance(council, dict):
                raise RuntimeError("omega_council.run did not return a dict")
            payload = {key: council.get(key) for key in REQUIRED}
            payload["verdict"] = council.get("verdict", "abstain")
            _publish_json(out, "council.json", payload, publish)
            incomplete = (payload["completed"] is not True
                          or not isinstance(payload["hypotheses"], list)
                          or any(key not in council for key in REQUIRED))
            if incomplete:
                print("[council] incomplete; rerun same mode/worlds to resume",
                      file=sys.stderr)
                return 3
            print(f"[council] done -> {out / 'council.json'}")
            print("[lab] start")
            lab = _run_json(project, ["-m", "omega_lab", "--db", str(lab_db),
                                      "--council", str(out / "council.json")])
            _publish_json(out, "lab.json", lab, publish)
            print(f"[lab] done -> {out / 'lab.json'}")
            return 0
        except (RuntimeError, ValueError) as exc:
            print(f"[omega_run] error: {exc}", file=sys.stderr)
            return 1


if __name__ == "__main__":
    raise SystemExit(run())
