#!/usr/bin/env python3
"""Create a new GitHub repo (default: harness-bench-agent) and push this agent.

Requires local GitHub auth already configured (one of):
  - `gh auth login` (GitHub CLI), or
  - SSH key added to GitHub, or
  - git HTTPS credential (Windows Credential Manager / .git-credentials).
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = sys.argv[1] if len(sys.argv) > 1 else "harness-bench-agent"
VISIBILITY = sys.argv[2] if len(sys.argv) > 2 else "--public"


def run(cmd, check=True):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], cwd=str(HERE), check=check,
                          text=True, capture_output=True, encoding="utf-8", errors="replace")


def main():
    # Try GitHub CLI first (can create the remote repo automatically).
    gh = None
    for cand in ("gh", r"C:\Program Files\GitHub CLI\gh.exe",
                 r"C:\Users\huawei\AppData\Local\Programs\GitHub CLI\gh.exe"):
        p = subprocess.run([cand, "auth", "status"], capture_output=True, text=True)
        if p.returncode == 0:
            gh = cand
            print("gh authenticated:", cand)
            print(p.stdout.strip())
            break
    if gh:
        run([gh, "repo", "create", REPO, VISIBILITY, "--source=.", "--remote=origin", "--push"])
        print("DONE via gh")
        return

    # Fallback: git over HTTPS/SSH (remote repo must already exist on GitHub).
    res = run(["git", "remote", "get-url", "origin"], check=False)
    url = res.stdout.strip() if res.returncode == 0 else ""
    if not url:
        print("No gh auth detected. Please either:")
        print("  1) run `gh auth login` (GitHub CLI), or")
        print("  2) create an empty repo named", REPO, "on github.com, then pass its URL:")
        print("       python push_to_github.py <repo-url>")
        sys.exit(1)
    run(["git", "push", "-u", "origin", "main"])
    print("DONE via git")


if __name__ == "__main__":
    main()
