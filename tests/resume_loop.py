#!/usr/bin/env python3
"""Auto-resume a harness-bench run through transient runner proxy errors."""
import os
import subprocess
import sys
import time

RUN_ID = sys.argv[1] if len(sys.argv) > 1 else "run_q7elzjpomi7bv2vqglryhw46bd"
EXE = r"C:\Users\huawei\WorkBuddy\2026-12-31-20-17-55\agent\dist\dsh\dsh.exe"
RUNNER = r"C:\Users\huawei\Downloads\harness-bench.exe"

env = os.environ.copy()
env["HARNESS_BENCH_ALLOW_INSPECTION"] = "1"

for i in range(80):
    cmd = [RUNNER, "run", "--resume", RUN_ID, "--", EXE]
    p = subprocess.run(cmd, cwd=r"C:\Users\huawei\Downloads", env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    print(f"=== attempt {i+1} ===", flush=True)
    # Print only progress lines
    for line in out.splitlines():
        if any(k in line for k in ("已提交", "执行成功", "执行超时", "HTTPS", "预检", "已发布", "评判", "恢复跑分", "全部题目")):
            print("  " + line.strip(), flush=True)
    if "全部题目已提交" in out or "已发布" in out or "答案已提交" in out:
        print("ROUND COMPLETE", flush=True)
        break
    if any(k in out for k in ("无法验证 HTTPS 连接", "预检未通过", "临时代理不可用")):
        time.sleep(2)
        continue
    # Unexpected failure: stop and show full output
    print(out[-3000:], flush=True)
    print("STOPPED ON UNEXPECTED CONDITION", flush=True)
    break
