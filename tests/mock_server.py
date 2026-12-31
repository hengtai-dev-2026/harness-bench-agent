#!/usr/bin/env python3
"""
Local mock OpenAI-compatible model server for protocol self-testing.
Simulates a competent LLM that uses the general bash tool + crypto_solver.py.
Does NOT contain any exam answers: it reads the ciphertext from the prompt
and asks the agent to run the general cryptanalysis toolkit.
"""
import argparse
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CALLS = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            self.send_error(401)
            return
        CALLS.append(body)
        msgs = body.get("messages", [])
        user_text = ""
        for m in msgs:
            if m.get("role") == "user":
                c = m.get("content")
                user_text = c if isinstance(c, str) else " ".join(
                    p.get("text", "") for p in c if isinstance(p, dict))
        # Combine all user messages (original prompt + tool results)
        all_text = "\n".join(
            (m.get("content") if isinstance(m.get("content"), str) else "")
            for m in msgs if m.get("role") == "user")

        if "[bash 结果]" in all_text or "ANSWER:" in all_text:
            m = re.search(r"^ANSWER:\s*(.+)$", all_text, re.MULTILINE)
            ans = m.group(1).strip() if m else "UNKNOWN"
            content = json.dumps({"answer": ans, "outputs": []}, ensure_ascii=False)
            reply = f"<final>{content}</final>"
        elif "Decrypt the following classical cipher" in user_text or "ciphertext" in user_text.lower():
            lines = [l.strip() for l in user_text.splitlines() if l.strip()]
            cipher = lines[-1] if lines else ""
            skills = "C:/Users/huawei/WorkBuddy/2026-12-31-20-17-55/agent/skills"
            cmd = f'python "{skills}/crypto_solver.py" --auto "{cipher}" --top 5'
            call = json.dumps({"name": "bash", "arguments": {"command": cmd}},
                              ensure_ascii=False)
            reply = f"<tool>{call}</tool>"
        elif "19" in user_text and "23" in user_text:
            # Simple preflight-like prompt: 1 model call, write answer.txt
            w = json.dumps({"name": "write_file", "arguments": {"path": "answer.txt",
                                                                 "text": "42"}})
            reply = f"<tool>{w}</tool>"
        else:
            reply = '<final>{"answer": "42", "outputs": []}</final>'

        payload = {"choices": [{"message": {"role": "assistant", "content": reply}}],
                   "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140}}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18765)
    args = ap.parse_args()
    class StrictServer(ThreadingHTTPServer):
        allow_reuse_address = False

    srv = StrictServer(("127.0.0.1", args.port), Handler)
    print(f"mock server on {args.port}", flush=True)
    srv.serve_forever()
