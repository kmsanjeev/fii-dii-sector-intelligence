"""
Backup Runner -- Phase R1-D1 (Data Control integration)
Python wrapper around backup.ps1 so the Data Control page's SSE engine
runner (which spawns Python scripts) can trigger and live-stream a backup.

Streams every backup.ps1 log line to stdout unbuffered and exits with the
script's exit code (0 = mirrored + verified, 1 = failure/mismatch).

Run:  py -3.11 engines/ops/backup_runner.py [target_path]

Target safety: an explicit target_path is accepted only when it matches the
configured FII_DII_BACKUP_TARGET environment variable (normalised absolute
path) and is not inside the repository. Without an explicit target, backup.ps1
uses the environment/default target. This prevents arbitrary robocopy /MIR
targets from being supplied on the command line.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT       = Path(__file__).resolve().parents[2]
BACKUP_PS1 = ROOT / "backup.ps1"


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def resolve_backup_target(
    argv_target: str | None,
    env_target: str | None,
    repo_root: Path = ROOT,
) -> tuple[str | None, str]:
    """Return ``(target, error)`` for the optional CLI target.

    - No CLI target -> ``(None, "")`` (delegate to backup.ps1 default/env).
    - CLI target must be absolute, contain no wildcard/control characters,
      equal the configured ``FII_DII_BACKUP_TARGET`` path, and be outside the repo.
    """
    if argv_target is None or not str(argv_target).strip():
        return None, ""
    raw = str(argv_target).strip()
    if any(ch in raw for ch in ("*", "?", "\x00", "\n", "\r", "\t")):
        return None, "target path contains invalid characters"
    if len(raw) >= 2 and raw[1] == ":":
        is_abs = True
    else:
        is_abs = os.path.isabs(raw)
    if not is_abs:
        return None, "target path must be absolute (for example an attached drive path)"
    configured = (env_target or "").strip()
    if not configured:
        return None, "explicit target requires FII_DII_BACKUP_TARGET to be configured"
    target_norm = _norm(raw)
    configured_norm = _norm(configured)
    if target_norm != configured_norm:
        return None, "target path does not match configured FII_DII_BACKUP_TARGET"
    repo_norm = _norm(str(repo_root))
    if target_norm == repo_norm or target_norm.startswith(repo_norm + os.sep):
        return None, "target path must be outside the repository"
    return raw, ""


def main() -> int:
    if not BACKUP_PS1.exists():
        print("ERROR: backup.ps1 not found at repo root")
        return 1

    target, err = resolve_backup_target(
        sys.argv[1] if len(sys.argv) > 1 else None,
        os.environ.get("FII_DII_BACKUP_TARGET"),
        ROOT,
    )
    if err:
        print(f"ERROR: {err}")
        return 2

    cmd = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(BACKUP_PS1),
    ]
    if target:
        cmd += ["-Target", target]

    print("Backup starting (backup.ps1) -- mirrors raw data dirs, then verifies...")
    sys.stdout.flush()

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        print(line.rstrip())
        sys.stdout.flush()
    proc.wait()

    if proc.returncode == 0:
        print("Backup finished: COMPLETE AND VERIFIED")
    else:
        print(f"ERROR: backup exited with code {proc.returncode} -- check logs/backup.log")
    return proc.returncode or 0


if __name__ == "__main__":
    sys.exit(main())
