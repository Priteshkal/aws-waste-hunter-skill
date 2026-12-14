#!/usr/bin/env python3
"""Check that aws-waste-hunter is available and new enough, and list local AWS profile NAMES.

Reads only section headers of ~/.aws/config and ~/.aws/credentials; never reads keys or secrets.
Prints JSON. Exit 0 when the scanner is usable, 1 when it is missing or too old.
Python 3.9+, standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

MIN_VERSION = (0, 1, 0)


def parse_version(text: str):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(x) for x in m.groups()) if m else None


def scanner_info() -> dict:
    exe = shutil.which("aws-waste-hunter")
    info = {"on_path": bool(exe), "version": None, "ok": False,
            "uvx": bool(shutil.which("uvx")), "pipx": bool(shutil.which("pipx")),
            "docker": bool(shutil.which("docker")), "min_version": ".".join(map(str, MIN_VERSION))}
    if exe:
        try:
            out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20).stdout
            v = parse_version(out)
            info["version"] = ".".join(map(str, v)) if v else None
            info["ok"] = bool(v and v >= MIN_VERSION)
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def profile_names() -> list:
    names = []
    base = Path(os.environ.get("AWS_CONFIG_FILE", Path.home() / ".aws" / "config"))
    cred = Path(os.environ.get("AWS_SHARED_CREDENTIALS_FILE", Path.home() / ".aws" / "credentials"))
    for path, prefix in ((base, "profile "), (cred, "")):
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                m = re.match(r"\s*\[(.+?)\]\s*$", line)
                if m:
                    n = m.group(1).strip()
                    n = n[len(prefix):] if prefix and n.startswith(prefix) else n
                    if n and not n.startswith(("sso-session", "services")) and n not in names:
                        names.append(n)
        except OSError:
            continue
    return names


def main() -> int:
    info = scanner_info()
    print(json.dumps({"scanner": info, "profiles": profile_names()}, indent=2))
    return 0 if info["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
