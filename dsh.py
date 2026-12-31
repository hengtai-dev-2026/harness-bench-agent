#!/usr/bin/env python3
"""
dsh - general-purpose headless agent for harness-bench.

Usage (fixed 6 arguments supplied by the Runner):
    dsh --baseurl <model_url> --key <temp_credential> prompt "<full prompt>"

Design principles (aligned with the course requirements):
  * Static system prompt -> high KV-cache hit, no dynamic time / dynamic tool list.
  * General tools only (bash + write_file + read_file + fetch_url).
  * Progressive disclosure of domain skills via read_file.
  * Let the LLM decide: no hard timers that abort in-flight model requests.
  * Batch multiple tool calls per model turn to minimize model calls (429 model_limit).
  * Strict <hb_result> / .jsonl trace protocol, credentials scrubbed everywhere.
  * Inherit HTTP_PROXY / HTTPS_PROXY / temporary CA from the Runner.

No answers, keys, or task-specific constants are embedded.
"""

import base64
import json
import mimetypes
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    AGENT_DIR = Path(sys._MEIPASS).resolve()
else:
    AGENT_DIR = Path(__file__).resolve().parent
SKILLS_DIR = (AGENT_DIR / "skills").resolve()
MAX_TURNS = int(os.environ.get("HB_MAX_TURNS", "7"))
TOOL_OUTPUT_LIMIT = int(os.environ.get("HB_TOOL_OUTPUT_LIMIT", "12000"))
READ_FILE_LIMIT = int(os.environ.get("HB_READ_FILE_LIMIT", "16000"))
# Never put a timer on LLM/model HTTP requests (Runner owns per-task deadlines
# and checks TLS/usage completeness). But manage child tool stability: a stuck
# bash command must return promptly as a text result so the LLM decides next.
MODEL_HTTP_TIMEOUT = int(os.environ.get("HB_MODEL_TIMEOUT", "1800"))
BASH_TIMEOUT = float(os.environ.get("HB_BASH_TIMEOUT", "40"))
DOWNLOAD_TIMEOUT = int(os.environ.get("HB_DOWNLOAD_TIMEOUT", "60"))
MAX_DOWNLOAD_BYTES = 12 * 1024 * 1024
MAX_ATTACHMENTS = 6

# Prefer a real bash (heredoc/pipes/curl) over Windows cmd.exe for the bash tool.
BASH_EXE = ""
for _cand in (shutil.which("bash"),
              r"C:\Users\huawei\.workbuddy\vendor\PortableGit\usr\bin\bash.exe",
              r"C:\Program Files\Git\bin\bash.exe"):
    if _cand and os.path.isfile(_cand):
        BASH_EXE = _cand
        break

# Static prefix of the system prompt: identical on every task for KV-cache hit.
# Only the absolute skills path (constant on a given machine) is appended.
SYSTEM_PROMPT_STATIC = """\
You are a general-purpose autonomous agent in a headless shell environment.
Solve the user's task accurately while using as few model calls as possible.
You have general-purpose tools and on-demand reference manuals; derive every
answer from data and computation, never from guesswork or hardcoded answers.

ENVIRONMENT
- Launch directory is your working directory; use relative paths for outputs.
- Shell is Windows cmd.exe; prefer `python -c ...` or file tools for text work.
- Web access goes through the inherited HTTP(S) proxy (curl/urllib work).

TOOLS
Emit tool calls wrapped in <tool> ... </tool>, one JSON object per block:
<tool>{"name":"bash","arguments":{"command":"python skills/crypto_solver.py --auto 'CIPHERTEXT'"}}</tool>
<tool>{"name":"write_file","arguments":{"path":"answer.txt","text":"result"}}</tool>
<tool>{"name":"read_file","arguments":{"path":"skills/classical-ciphers.md"}}</tool>
<tool>{"name":"fetch_url","arguments":{"url":"https://example.org/a.txt","path":"a.txt"}}</tool>
Allowed names: bash, write_file, read_file, fetch_url.
You MAY emit several <tool> blocks in ONE response; they all run and their
results are returned together. Batching independent calls saves model calls.

FINAL ANSWER
When done, emit ONLY this block (no tools, no extra text):
<final>{"answer":"<the concise exact answer>","outputs":[{"path":"<file>","content":"<brief description>"}]}</final>
answer: non-empty string, the exact answer to the question (e.g. decrypted
plaintext, number, or short conclusion).
outputs: list of files the task asks you to create; [] if none. Each item has
a readable relative path and a short non-empty description of its contents.

WORKING RULES
0. If the answer is directly readable from the question or an attached image,
   answer immediately with <final> in ONE call — no tool round trips needed.
1. Think before acting; batch independent checks into a single response.
2. Use general tools (bash + Python + file I/O). Prefer computing over guessing.
3. Classical ciphers / encodings: read SKILLS/classical-ciphers.md once with
   read_file. For letter-based ciphers use SKILLS/crypto_solver.py; for
   byte-level (mod 256) ciphers on UTF-8/Chinese plaintext given as Base64 or
   integer lists (Hill/Vigenere/Affine/Columnar/RailFence) use
   SKILLS/byte_cipher_solver.py via bash --auto "<base64>". Both print ranked
   candidate plaintexts and an ANSWER: line.
4. Math, data, images, documents: consult SKILLS/general-problem-solving.md
   if useful; use Python via bash to compute and cross-check.
5. Attachments: image attachments are provided to you directly and also saved
   under attachments/. Text/file attachments are saved under attachments/ and
   their contents are included in your prompt.
6. Never print, write, or echo any credential, API key, or Bearer token.
7. Keep tool output small; avoid dumping huge files into context.
"""

# --------------------------------------------------------------------------- #
# Globals for the current run
# --------------------------------------------------------------------------- #
KEY = ""
WORKDIR = Path.cwd()
TRACE_PATH = Path()
TRACE_LINES = []
SEQ = 0
TURN = 0
OPENER = None
SSL_CTX = None
DIAG = None
DIAG_DIR = None


def save_diag():
    if DIAG is None or DIAG_DIR is None:
        return
    try:
        (DIAG_DIR / f"proc_{os.getpid()}.json").write_text(
            json.dumps(DIAG, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def now_ms():
    return int(time.time() * 1000)


def scrub(text):
    """Remove the temporary credential from any string before persisting."""
    if not isinstance(text, str):
        return text
    if KEY:
        text = text.replace(KEY, "[REDACTED]")
        text = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{6,}", r"\1[REDACTED]", text)
    return text


def log(msg):
    """Debug logs go to stderr only (Runner ignores them; stdout stays clean)."""
    sys.stderr.write("[dsh] " + scrub(str(msg)) + "\n")
    sys.stderr.flush()


def die(msg, code=1):
    sys.stderr.write("dsh: " + scrub(str(msg)) + "\n")
    sys.stderr.flush()
    sys.exit(code)


# --------------------------------------------------------------------------- #
# Trace (strict .jsonl protocol)
# --------------------------------------------------------------------------- #
def trace_add(role, content="", name=None, arguments=None, result=None):
    """Append one strict trace record. Fields match the Runner example exactly."""
    global SEQ
    rec = {"seq": SEQ, "turn": TURN, "time": now_ms(), "role": role}
    if role == "tool":
        rec["name"] = scrub(str(name))
        rec["arguments"] = {str(k): scrub(str(v)) for k, v in (arguments or {}).items()}
        rec["result"] = scrub(str(result))
    else:
        rec["content"] = scrub(str(content))
    TRACE_LINES.append(json.dumps(rec, ensure_ascii=False, separators=(",", ":")))
    SEQ += 1


def flush_trace():
    TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(TRACE_PATH, "w", encoding="utf-8", newline="\n") as f:
        for line in TRACE_LINES:
            f.write(line + "\n")
    # Verify no accidental blank lines and no nested arrays.
    assert TRACE_LINES and all(isinstance(json.loads(x), dict) for x in TRACE_LINES)


# --------------------------------------------------------------------------- #
# Proxy / CA aware HTTP
# --------------------------------------------------------------------------- #
def make_ssl_context():
    ctx = ssl.create_default_context()
    added = False
    for var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
                "NODE_EXTRA_CA_CERTS", "HB_CA_BUNDLE"):
        p = os.environ.get(var)
        if p and os.path.isfile(p):
            try:
                ctx.load_verify_locations(cafile=p)
                added = True
            except Exception as e:
                log(f"ignore CA file {var}: {e}")
    capath = os.environ.get("SSL_CERT_DIR")
    if capath and os.path.isdir(capath):
        try:
            ctx.load_verify_locations(capath=capath)
            added = True
        except Exception as e:
            log(f"ignore CA dir: {e}")
    if added:
        log("loaded Runner temporary CA")
    return ctx


def make_opener():
    # Explicitly use the Runner-injected proxy env vars. Do NOT rely on
    # ProxyHandler()'s Windows registry lookup or proxy_bypass heuristics,
    # which can silently bypass the Runner's MITM proxy and fail TLS checks.
    proxies = {}
    for k, v in os.environ.items():
        kl = k.lower()
        if kl in ("http_proxy", "https_proxy", "all_proxy") and v:
            scheme = kl.replace("_proxy", "")
            proxies[scheme] = v
    class StrictProxyHandler(urllib.request.ProxyHandler):
        def proxy_bypass(self, host):
            return False
    return urllib.request.build_opener(
        StrictProxyHandler(proxies),
        urllib.request.HTTPSHandler(context=SSL_CTX),
        urllib.request.HTTPHandler(),
    )


def http_post_json(url, payload, headers, timeout=MODEL_HTTP_TIMEOUT):
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with OPENER.open(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_get_bytes(url, timeout=DOWNLOAD_TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": "dsh/1.0"})
    with OPENER.open(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "application/octet-stream")
        raw = resp.read(MAX_DOWNLOAD_BYTES + 1)
        if len(raw) > MAX_DOWNLOAD_BYTES:
            raw = raw[:MAX_DOWNLOAD_BYTES]
        return raw, ctype


# --------------------------------------------------------------------------- #
# Attachments
# --------------------------------------------------------------------------- #
IMG_RE = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)")
LNK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\((https?://[^)\s]+)\)")


def safe_filename(label, url, idx):
    parsed = urllib.parse.urlparse(url)
    base = os.path.basename(parsed.path) or ""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)[:60]
    if not base or base in (".", ".."):
        ext = mimetypes.guess_extension(parsed.params.get("content-type", "")) or ""
        base = f"attachment_{idx}{ext}"
    return f"{idx:02d}_{base}"


def prepare_attachments(prompt):
    """
    Download linked attachments through the Runner proxy.
    Returns (sanitized_prompt, vision_blocks, extra_text_blocks).
    Sanitized prompt keeps only attachment numbers, no signed URLs.
    """
    att_dir = WORKDIR / "attachments"
    pairs = []
    seen = set()

    for m in IMG_RE.finditer(prompt):
        label, url = m.group(1), m.group(2)
        if url not in seen and len(seen) < MAX_ATTACHMENTS:
            seen.add(url)
            pairs.append(("image", label, url))
    for m in LNK_RE.finditer(prompt):
        label, url = m.group(1), m.group(2)
        if url not in seen and len(seen) < MAX_ATTACHMENTS:
            seen.add(url)
            pairs.append(("file", label, url))

    if not pairs:
        return prompt, [], []

    att_dir.mkdir(parents=True, exist_ok=True)
    vision_blocks = []
    extra_text = []
    sanitized = prompt
    idx = 0
    for kind, label, url in pairs:
        idx += 1
        tag = f"附件 {idx}" if not label or label.startswith("附件") else label
        try:
            raw, ctype = http_get_bytes(url)
        except Exception as e:
            log(f"attachment {idx} download failed: {e}")
            sanitized = sanitized.replace(url, f"[{tag} 下载失败]")
            extra_text.append(f"[{tag}] 下载失败: {e}")
            continue

        fname = safe_filename(label if label and not label.startswith("附件") else "", url, idx)
        fpath = att_dir / fname
        fpath.write_bytes(raw)
        sanitized = sanitized.replace(url, f"[{tag}: attachments/{fname}]")

        if kind == "image" or ctype.startswith("image/"):
            mime = ctype.split(";")[0].strip() or "image/png"
            b64 = base64.b64encode(raw).decode("ascii")
            vision_blocks.append({
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{b64}"},
            })
            extra_text.append(f"[{tag}] 已保存为 attachments/{fname} ({len(raw)} bytes, {mime})")
        else:
            # Text-like files get their content included directly.
            is_text = (ctype.startswith("text/") or "json" in ctype or "xml" in ctype
                       or ctype in ("application/octet-stream", "") or
                       fname.lower().endswith((".txt", ".csv", ".md", ".json", ".log",
                                               ".py", ".yaml", ".yml", ".xml", ".html",
                                               ".ini", ".sql", ".js", ".ts")))
            if is_text:
                try:
                    txt = raw.decode("utf-8")
                except UnicodeDecodeError:
                    txt = raw.decode("gbk", errors="replace")
                extra_text.append(f"[{tag}] attachments/{fname} 内容:\n{txt[:READ_FILE_LIMIT]}")
            else:
                extra_text.append(f"[{tag}] 已保存二进制文件 attachments/{fname} ({len(raw)} bytes)")

    return sanitized, vision_blocks, extra_text


def build_user_message(sanitized_prompt, vision_blocks, extra_text):
    if not vision_blocks and not extra_text:
        return sanitized_prompt
    parts = [{"type": "text", "text": sanitized_prompt}]
    for b in vision_blocks:
        parts.append(b)
    if extra_text:
        parts.append({"type": "text", "text": "\n\n".join(extra_text)})
    return parts


# --------------------------------------------------------------------------- #
# Model call
# --------------------------------------------------------------------------- #
class RateLimitError(Exception):
    pass


class ModelError(Exception):
    pass


def extract_content(data):
    choices = data.get("choices") or []
    if not choices:
        raise ModelError("empty choices in model response")
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, list):
        content = "".join(
            c.get("text", "") for c in content
            if isinstance(c, dict) and c.get("type") == "text"
        )
    if not isinstance(content, str):
        content = msg.get("reasoning_content") or ""
    if not isinstance(content, str):
        content = ""
    # Defensive: handle native function-calling responses if a gateway emits them.
    tcs = msg.get("tool_calls")
    if tcs and not content.strip():
        blocks = []
        for tc in tcs:
            fn = tc.get("function") or {}
            args = fn.get("arguments", "{}")
            try:
                a = json.loads(args) if isinstance(args, str) else args
            except Exception:
                a = {"raw": args}
            blocks.append(json.dumps({"name": fn.get("name", "bash"), "arguments": a},
                                     ensure_ascii=False))
        content = "\n".join(f"<tool>{b}</tool>" for b in blocks)
    return content


def call_model(messages):
    global SSL_CTX, OPENER
    url = BASEURL.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": "Bearer " + KEY,
        "Content-Type": "application/json",
    }
    # Try a minimal, maximally-compatible payload; fall back only on model errors.
    variants = [
        {"model": os.environ.get("HB_MODEL", "default"),
         "messages": messages, "stream": False},
        {"messages": messages, "stream": False},
        {"model": "gpt-4o-mini", "messages": messages, "stream": False},
    ]
    last_err = None
    for i, payload in enumerate(variants):
        # Retry transient TLS/proxy handshake errors a few times with backoff.
        # Never abort a response that is already in flight (no read deadline).
        for attempt in range(4):
            try:
                if DIAG is not None:
                    DIAG["stage"] = f"model_request_attempt_{attempt}"
                save_diag()
                raw = http_post_json(url, payload, headers)
                if DIAG is not None:
                    DIAG["stage"] = "model_response_ok"
                save_diag()
                data = json.loads(raw)
                return extract_content(data)
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")
                if e.code == 429 or "model_limit" in body or "rate" in body.lower():
                    log("model rate limit (429): " + body[:300])
                    raise RateLimitError(body)
                last_err = f"HTTP {e.code}: {body[:400]}"
                if e.code in (400, 404) and i < len(variants) - 1 and "model" in body.lower():
                    log("retrying with alternate model field")
                    break
                raise ModelError(last_err)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_err = f"network error: {type(e).__name__}: {e}"
                log(last_err)
                if attempt < 3:
                    # Runner refreshes its temporary CA/proxy per task; reload
                    # SSL context & opener in case the CA bundle was just updated.
                    SSL_CTX = make_ssl_context()
                    OPENER = make_opener()
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if i == 0:
                    break  # try alternate model payload
                raise ModelError(last_err)
            except (ValueError, KeyError) as e:
                last_err = f"bad response json: {e}"
                raise ModelError(last_err)
    raise ModelError(last_err or "unknown model error")


# --------------------------------------------------------------------------- #
# General-purpose tools
# --------------------------------------------------------------------------- #
def child_env():
    env = os.environ.copy()
    if not getattr(sys, "frozen", False):
        # Make sure `python` inside bash resolves to a working Python 3 runtime.
        py_dir = str(Path(sys.executable).resolve().parent)
        env["PATH"] = py_dir + os.pathsep + env.get("PATH", "")
        env["HB_PYTHON"] = sys.executable
    env["HB_SKILLS_DIR"] = str(SKILLS_DIR)
    return env


def run_tool(name, arguments):
    if not isinstance(arguments, dict):
        arguments = {}
    try:
        if name == "bash":
            cmd = str(arguments.get("command", ""))
            if not cmd.strip():
                return "error: empty command"
            # Strip any trailing DSML fragment accidentally glued to the command.
            cmd = re.split(r"</?｜｜DSML｜｜", cmd)[0].rstrip()
            if BASH_EXE:
                argv = [BASH_EXE, "-c", cmd]
                use_shell = False
            else:
                argv = cmd
                use_shell = True
            try:
                p = subprocess.run(
                    argv, shell=use_shell, cwd=str(WORKDIR), env=child_env(),
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    timeout=BASH_TIMEOUT, text=True, encoding="utf-8", errors="replace",
                )
            except subprocess.TimeoutExpired as te:
                partial = te.stdout or b""
                if isinstance(partial, bytes):
                    partial = partial.decode("utf-8", errors="replace")
                return (partial.strip()[:2000] +
                        f"\n[bash timed out after {BASH_TIMEOUT:g}s - the LLM decides whether to retry or proceed]")
            out = (p.stdout or "").strip()
            if len(out) > TOOL_OUTPUT_LIMIT:
                out = out[:TOOL_OUTPUT_LIMIT] + f"\n...[truncated, exit={p.returncode}]"
            return out if out else f"(no output, exit={p.returncode})"

        if name == "write_file":
            path = Path(str(arguments.get("path", "")))
            text = str(arguments.get("text", ""))
            if not path.parts:
                return "error: empty path"
            full = path if path.is_absolute() else (WORKDIR / path)
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(text, encoding="utf-8")
            return f"写入成功: {path} ({len(text.encode('utf-8'))} bytes)"

        if name == "read_file":
            path = Path(str(arguments.get("path", "")))
            full = path if path.is_absolute() else (WORKDIR / path)
            if not full.is_file():
                return f"error: file not found: {path}"
            txt = full.read_text(encoding="utf-8", errors="replace")
            if len(txt) > READ_FILE_LIMIT:
                txt = txt[:READ_FILE_LIMIT] + "\n...[truncated]"
            return txt

        if name == "fetch_url":
            url = str(arguments.get("url", ""))
            path = Path(str(arguments.get("path", "downloaded.bin")))
            full = path if path.is_absolute() else (WORKDIR / path)
            full.parent.mkdir(parents=True, exist_ok=True)
            raw, ctype = http_get_bytes(url)
            full.write_bytes(raw)
            return f"下载成功: {path} ({len(raw)} bytes, {ctype})"

        return f"error: unknown tool '{name}'"
    except subprocess.TimeoutExpired:
        return f"error: bash timed out after {BASH_TIMEOUT:g}s"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"


TOOL_RE = re.compile(r"<tool>\s*(\{.*?\})\s*</tool>", re.DOTALL)
FINAL_RE = re.compile(r"<final>\s*(\{.*?\})\s*</final>", re.DOTALL)
# Platform model emits DeepSeek DSML tool calls using fullwidth bar U+FF5C.
DSML_INVOKE_RE = re.compile(
    r"<｜｜DSML｜｜\s*invoke\s+name\s*=\s*\"([^\"]+)\"\s*>(.*?)</｜｜DSML｜｜\s*invoke\s*>",
    re.DOTALL)
DSML_PARAM_RE = re.compile(
    r"<｜｜DSML｜｜\s*parameter\s+name\s*=\s*\"([^\"]+)\"[^>]*>(.*?)</｜｜DSML｜｜\s*parameter\s*>",
    re.DOTALL)


def _infer_tool_name(args):
    if "command" in args:
        return "bash"
    if "url" in args:
        return "fetch_url"
    if "text" in args and "path" in args:
        return "write_file"
    if "path" in args:
        return "read_file"
    return None


def parse_dsml_calls(text):
    """Parse the platform model's native <｜｜DSML｜｜ invoke ...> tool calls.
    Also tolerates truncated invokes that keep only the parameter block."""
    calls = []
    for m in DSML_INVOKE_RE.finditer(text):
        name = m.group(1).strip()
        args = {}
        for pm in DSML_PARAM_RE.finditer(m.group(2)):
            args[pm.group(1).strip()] = pm.group(2)
        # Some DSML emits a single parameter named "arguments" holding a JSON
        # object string (string="false"): unpack it into real tool arguments.
        if set(args) == {"arguments"}:
            obj = _extract_json_object(args["arguments"])
            if isinstance(obj, dict):
                args = obj
        if args:
            calls.append((name, args))
    if calls:
        return calls
    # Fallback: the stream occasionally drops the <invoke name=...> opener and
    # leaves a bare <｜｜DSML｜｜ parameter ...>VALUE</｜｜DSML｜｜ parameter>.
    params = {}
    for pm in DSML_PARAM_RE.finditer(text):
        params[pm.group(1).strip()] = pm.group(2)
    if set(params) == {"arguments"}:
        obj = _extract_json_object(params["arguments"])
        if isinstance(obj, dict):
            params = obj
    inferred = _infer_tool_name(params)
    if inferred:
        calls.append((inferred, params))
    return calls


def _extract_json_object(s):
    """Extract the first balanced {...} JSON object from s."""
    start = s.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(s)):
        c = s[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(s[start:i + 1])
                    except Exception:
                        return None
    return None


def parse_tool_calls(text):
    calls = []
    for m in TOOL_RE.finditer(text):
        obj = _extract_json_object(m.group(1))
        if isinstance(obj, dict) and obj.get("name"):
            calls.append((str(obj["name"]), obj.get("arguments", {})))
    # Tolerate <tool>{...} missing its closing </tool>.
    if not calls and "<tool>" in text:
        obj = _extract_json_object(text.split("<tool>", 1)[1])
        if isinstance(obj, dict) and obj.get("name"):
            calls.append((str(obj["name"]), obj.get("arguments", {})))
    if not calls:
        calls = parse_dsml_calls(text)
    if not calls:
        calls = parse_short_tags(text)
    return calls


SHORT_TAG_RE = re.compile(
    r"<(bash|write_file|read_file|fetch_url|python|sh)>(.*?)(?:</\1>|</｜｜DSML｜｜|$)",
    re.DOTALL)


def parse_short_tags(text):
    """Gateway sometimes rewrites the DSML opener into a short tag like <bash>."""
    calls = []
    for m in SHORT_TAG_RE.finditer(text):
        tag = m.group(1)
        body = re.split(r"</?｜｜DSML｜｜", m.group(2))[0].strip()
        if not body:
            continue
        name = "bash" if tag in ("bash", "python", "sh") else tag
        if name == "bash":
            calls.append((name, {"command": body}))
        else:
            obj = _extract_json_object(body)
            if isinstance(obj, dict):
                calls.append((name, obj))
            elif name == "read_file":
                calls.append((name, {"path": body.strip().strip('"')}))
    return calls


def parse_final(text):
    m = FINAL_RE.search(text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(1))
        if isinstance(obj, dict):
            return obj
    except Exception as e:
        log(f"could not parse final JSON: {e}")
    return None


# --------------------------------------------------------------------------- #
# Output assembly
# --------------------------------------------------------------------------- #
def clean_outputs(raw_outputs):
    """Validate and normalize outputs so the Runner never rejects them."""
    result = []
    seen_names = set()
    if not isinstance(raw_outputs, list):
        return result
    for item in raw_outputs[:100]:
        if not isinstance(item, dict):
            continue
        p = item.get("path")
        c = item.get("content")
        if not isinstance(p, str) or not p.strip():
            continue
        p = p.strip().replace("\\", "/")
        if ".." in p.split("/") or (not os.path.isabs(p) and p.startswith("/")):
            continue
        full = Path(p) if os.path.isabs(p) else (WORKDIR / p)
        if not full.is_file():
            log(f"skipping missing output file: {p}")
            continue
        submit_name = full.name if os.path.isabs(p) else p
        if submit_name in seen_names:
            continue
        seen_names.add(submit_name)
        desc = scrub(str(c)).strip() if c is not None else ""
        if not desc:
            desc = f"任务产物 {submit_name}"
        result.append({
            "path": p if not os.path.isabs(p) else str(full),
            "content": desc[:500],
        })
    return result


def emit_result(answer, outputs):
    ans = scrub(str(answer)).strip() if answer is not None else ""
    if not ans:
        ans = "未能得出确定答案"
    payload = {
        "answer": ans[:1024 * 1024],
        "outputs": outputs,
        "trace": str(TRACE_PATH.resolve()),
    }
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.write("<hb_result>" + blob + "</hb_result>\n")
    sys.stdout.flush()


def best_effort_answer(last_assistant, tool_results):
    """Called only if the model rate limit / turn cap stops the loop."""
    # Prefer an explicit ANSWER: line printed by the cryptanalysis toolkit.
    for r in reversed(tool_results):
        for line in reversed(r.splitlines()):
            m = re.match(r"^\s*ANSWER\s*:\s*(.+)$", line, re.IGNORECASE)
            if m:
                return m.group(1).strip()
    # Prefer a readable Chinese/English plaintext line from a tool result
    # (e.g. decrypted ciphertext printed by the cryptanalysis toolkits).
    for r in reversed(tool_results):
        for line in r.splitlines():
            s = line.strip()
            if 8 <= len(s) <= 400 and not s.startswith(("<", "$", "#", "{", "[", "Traceback",
                                                          "File ", "error:", "---", "ANSWER")):
                zh = sum(1 for c in s if "\u4e00" <= c <= "\u9fff")
                eng = sum(1 for c in s if c.isalpha() and ord(c) < 128)
                if zh >= 6 or eng >= 25:
                    if not re.search(r"\b(import |def |print\(|curl |requests\.|urllib|open\()", s):
                        return s
    if last_assistant:
        txt = FINAL_RE.sub("", last_assistant)
        txt = TOOL_RE.sub("", txt)
        txt = DSML_INVOKE_RE.sub("", txt)
        txt = re.sub(r"</?｜｜DSML｜｜[^>]*>", "", txt).strip()
        # Reject command/code/protocol fragments masquerading as answers.
        if (txt and not txt.startswith("{")
                and "｜｜DSML｜｜" not in txt
                and not re.search(r"\b(python|curl|echo|bash|import |def |print\()\b", txt)
                and not txt.startswith(("<", "$", "#!"))):
            return txt[:2000]
    return ""


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def parse_cli(argv):
    # Fixed: --baseurl URL --key KEY prompt "PROMPT"
    opts = {}
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in ("--baseurl", "--key", "prompt"):
            if i + 1 >= len(argv):
                die(f"missing value for {tok}")
            opts[tok.lstrip("-")] = argv[i + 1]
            i += 2
        elif tok.startswith("--baseurl="):
            opts["baseurl"] = tok.split("=", 1)[1]; i += 1
        elif tok.startswith("--key="):
            opts["key"] = tok.split("=", 1)[1]; i += 1
        else:
            die(f"unexpected argument: {tok}")
    for req in ("baseurl", "key", "prompt"):
        if req not in opts or not opts[req]:
            die(f"missing required argument: {req}")
    return opts["baseurl"], opts["key"], opts["prompt"]


def main():
    global KEY, WORKDIR, TRACE_PATH, SSL_CTX, OPENER, BASEURL, TURN, DIAG, DIAG_DIR
    # Runner requires UTF-8 bytes on stdout; Windows defaults to GBK/cp936.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    BASEURL, KEY, PROMPT = parse_cli(sys.argv[1:])
    WORKDIR = Path.cwd()
    TRACE_PATH = (WORKDIR / ".dsh_trace.jsonl").resolve()
    SSL_CTX = make_ssl_context()
    OPENER = make_opener()

    system_prompt = SYSTEM_PROMPT_STATIC.replace("SKILLS", str(SKILLS_DIR))

    DIAG_DIR = Path(os.environ.get("TEMP", str(WORKDIR))) / "dsh_diag"
    try:
        DIAG_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        DIAG_DIR = None
    diag = {"stage": "start", "prompt": scrub(PROMPT), "baseurl": scrub(BASEURL),
            "turns": [], "env_proxy": scrub(os.environ.get("HTTPS_PROXY", "")),
            "env_ca": scrub(os.environ.get("SSL_CERT_FILE", ""))}
    DIAG = diag
    save_diag()

    # 1) Attachments (through Runner proxy) + sanitized prompt for trace.
    sanitized, vision_blocks, extra_text = prepare_attachments(PROMPT)
    diag["stage"] = "attachments_done"
    diag["attachments"] = scrub("\n".join(extra_text))[:1500]
    save_diag()
    user_msg = build_user_message(sanitized, vision_blocks, extra_text)

    # 2) Trace system + user turns (trace stores sanitized text, no signed URLs).
    TURN = 0
    trace_add("system", system_prompt)
    TURN = 1
    user_trace_content = sanitized
    if extra_text:
        # Strip signature-bearing URLs from trace content as required.
        user_trace_content += "\n" + scrub("\n".join(extra_text))
    trace_add("user", user_trace_content)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg},
    ]

    last_assistant = ""
    tool_results = []
    final_obj = None
    rate_limited = False

    # 3) Agent loop: let the LLM decide when to stop; no abort timers.
    for turn_idx in range(MAX_TURNS):
        TURN = turn_idx + 1
        try:
            assistant_text = call_model(messages)
        except RateLimitError:
            rate_limited = True
            diag["turns"].append({"turn": TURN, "error": "RATE_LIMIT_429"})
            log("stopping: model call limit reached")
            break
        except ModelError as e:
            diag["turns"].append({"turn": TURN, "error": "MODEL_ERROR: " + str(e)})
            save_diag()
            die(str(e))

        diag["turns"].append({"turn": TURN, "assistant": scrub(assistant_text)})
        last_assistant = assistant_text
        trace_add("assistant", assistant_text)
        messages.append({"role": "assistant", "content": assistant_text})

        final_obj = parse_final(assistant_text)
        if final_obj is not None:
            break

        calls = parse_tool_calls(assistant_text)
        if not calls:
            # Plain text answer with no tool/final block: accept it directly
            # rather than spending another model call on a nudge (429 budget).
            break

        # Execute all tool calls from this turn and return results together.
        result_msgs = []
        for name, args in calls:
            TURN = turn_idx + 1
            res = run_tool(name, args)
            tool_results.append(res)
            diag["turns"].append({"turn": TURN, "tool": name,
                                  "arguments": scrub(json.dumps(args, ensure_ascii=False)),
                                  "result": scrub(res)[:3000]})
            trace_add("tool", name=name, arguments=args, result=res)
            result_msgs.append(f"[{name} 结果]\n{res}")
        combined = "\n\n".join(result_msgs)
        if turn_idx >= MAX_TURNS - 3:
            combined += ("\n\n[预算提示] 剩余轮次不多，请基于目前掌握的信息直接给出 "
                         "<final>{\"answer\":\"...\",\"outputs\":[]}</final> 最终答案；"
                         "即使不确定，也请给出最可能的答案，不要再反复试探。")
        TURN = turn_idx + 2
        trace_add("user", combined)
        messages.append({"role": "user", "content": combined})

    # 4) Assemble final result.
    if final_obj is not None:
        answer = final_obj.get("answer", "")
        outputs = clean_outputs(final_obj.get("outputs", []))
    else:
        answer = best_effort_answer(last_assistant, tool_results)
        outputs = []
        if rate_limited:
            log("emitting best-effort answer after rate limit")

    diag["stage"] = "done"
    diag["final_answer"] = scrub(answer)
    diag["outputs"] = outputs
    diag["rate_limited"] = rate_limited
    save_diag()

    flush_trace()
    emit_result(answer, outputs)


if __name__ == "__main__":
    main()
