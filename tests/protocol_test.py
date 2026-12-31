#!/usr/bin/env python3
"""Strict local protocol self-test for dsh.py (mirrors Runner validation rules)."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PY = sys.executable
AGENT = Path(__file__).resolve().parents[1]
KEY = "SECRET_TEST_KEY_12345"
PORT = 29371
BASEURL = f"http://127.0.0.1:{PORT}/model/v1"


def check(cond, msg):
    if not cond:
        raise AssertionError("PROTOCOL FAIL: " + msg)


def validate_trace(path):
    check(path.is_absolute() and path.is_file(), "trace file missing or relative")
    check(path.suffix == ".jsonl", "trace extension must be .jsonl")
    raw = path.read_bytes()
    check(0 < len(raw) <= 4 * 1024 * 1024, "trace size invalid")
    lines = raw.decode("utf-8").splitlines()
    check(all(l.strip() for l in lines), "blank line in trace")
    for seq, line in enumerate(lines):
        obj = json.loads(line)
        check(isinstance(obj, dict), f"line {seq} not object")
        check(set(obj) == {"seq", "turn", "time", "role", "content"}
              or set(obj) == {"seq", "turn", "time", "role", "name", "arguments", "result"},
              f"line {seq} fields unexpected: {set(obj)}")
        check(obj["seq"] == seq, f"line {seq} seq should be {seq}")
        check(isinstance(obj["turn"], int) and obj["turn"] >= 0, f"line {seq} turn")
        check(isinstance(obj["time"], int) and obj["time"] > 1_000_000_000_000,
              f"line {seq} time not ms")
        check(obj["role"] in ("system", "user", "context", "assistant", "tool"),
              f"line {seq} bad role")
        for k, v in obj.items():
            check(not isinstance(v, (list, type(None))), f"line {seq} field {k} array/null")
        if obj["role"] == "tool":
            check(isinstance(obj["arguments"], dict), f"line {seq} arguments not object")
            check(isinstance(obj["name"], str) and isinstance(obj["result"], str),
                  f"line {seq} tool name/result")
        else:
            check(isinstance(obj["content"], str), f"line {seq} content not string")
    return len(lines)


def run_case(title, prompt, workdir, expect_answer=None):
    print(f"\n=== {title} ===")
    cmd = [PY, str(AGENT / "dsh.py"), "--baseurl", BASEURL, "--key", KEY,
           "prompt", prompt]
    p = subprocess.run(cmd, cwd=str(workdir), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    print("exit:", p.returncode, "stderr:", p.stderr.strip()[:300])
    check(p.returncode == 0, "nonzero exit")
    check(KEY not in p.stdout and KEY not in p.stderr, "credential leaked to stdout/stderr")
    out = p.stdout
    check(out.count("<hb_result>") == 1 and out.count("</hb_result>") == 1,
          "result markers not exactly one pair")
    blob = out.split("<hb_result>", 1)[1].split("</hb_result>", 1)[0]
    # No logs mixed into the marker
    obj = json.loads(blob)
    check(set(obj) == {"answer", "outputs", "trace"}, f"bad result keys {set(obj)}")
    check(isinstance(obj["answer"], str) and obj["answer"].strip(), "empty answer")
    check(isinstance(obj["outputs"], list), "outputs not list")
    for o in obj["outputs"]:
        check(set(o) == {"path", "content"}, "bad output item")
        check(os.path.isfile(os.path.join(str(workdir), o["path"])) or
              os.path.isabs(o["path"]), "output file missing")
        check(o["content"].strip(), "empty content")
    n = validate_trace(Path(obj["trace"]))
    check(KEY not in Path(obj["trace"]).read_text(encoding="utf-8"), "credential in trace")
    print("answer:", obj["answer"][:90])
    print("trace lines:", n, "outputs:", obj["outputs"])
    if expect_answer:
        check(obj["answer"] == expect_answer, f"answer mismatch, got {obj['answer']!r}")


def main():
    srv = subprocess.Popen([PY, str(AGENT / "tests" / "mock_server.py"),
                            "--port", str(PORT)],
                           stdout=subprocess.PIPE, text=True)
    try:
        time.sleep(0.8)
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            # Case 1: cipher question -> must use bash tool + crypto_solver, 2 model calls
            cipher = "KHOOR ZRUOG"
            run_case("cipher via bash tool",
                     f"Decrypt the following classical cipher and give the plaintext.\n{cipher}",
                     wd, expect_answer="HELLO WORLD")
            # Case 2: preflight-like math + write_file
            run_case("math + write_file",
                     "求 19 与 23 的和，并把结果写入 answer.txt。", wd)
            check((wd / "answer.txt").read_text(encoding="utf-8").strip() == "42",
                  "answer.txt wrong")
        print("\nALL PROTOCOL CHECKS PASSED")
    finally:
        srv.terminate()
        srv.wait(timeout=5)


if __name__ == "__main__":
    main()
