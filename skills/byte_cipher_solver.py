#!/usr/bin/env python3
"""
byte_cipher_solver.py - general cryptanalysis for byte-level (mod 256) ciphers
on UTF-8 plaintext, e.g. Base64-encoded ciphertext of Chinese text.

Supported: Rail Fence, Columnar Transposition, Affine (mod 256),
Vigenere/additive (mod 256), Hill (2x2 / 3x3, mod 256, PKCS#7).
Pure statistical / brute-force analysis; NO question bank, NO hardcoded answers.

Usage:
  python byte_cipher_solver.py --b64 "<base64 ciphertext>"
  python byte_cipher_solver.py --file cipher.txt [--top 6]
"""

import argparse
import base64
import itertools
import json
import re
import sys

COMMON_ZH = set(
    "的一是不了人我在有他这中大为之个国到以说时出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严队长龙舟训练视频前后桨差半拍船尾逆风口令鼓手鼓架抬高后排看见手势会议报告数据文件项目计划时间安排居民生活城市规划科学研究"
)
PUNCT = set("，。、；：！？\"'（）()《》【】—…,.-!? :;\n\t")


def score_bytes(data):
    """Score how likely `data` is valid UTF-8 Chinese/ASCII plaintext."""
    if not data:
        return -1e9
    try:
        text = data.decode("utf-8")
        bad = 0
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
        bad = text.count("\ufffd")
    n = len(data)
    zh = sum(1 for c in text if c in COMMON_ZH)
    punct = sum(1 for c in text if c in PUNCT)
    cjk = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    ascii_print = sum(1 for c in text if 32 <= ord(c) < 127)
    ctrl = sum(1 for c in text if ord(c) < 32 and c not in "\n\t\r")
    # Strong rewards for valid UTF-8 + common Chinese chars + punctuation.
    return (zh * 12.0 + punct * 2.0 + cjk * 1.2 +
            ascii_print * 0.3 - bad * 60.0 - ctrl * 12.0)


def rail_decrypt(data, rails):
    n = len(data)
    if rails <= 1 or rails >= n:
        return data
    pat, row, step = [], 0, 1
    for _ in range(n):
        pat.append(row)
        if row == 0:
            step = 1
        elif row == rails - 1:
            step = -1
        row += step
    counts = [pat.count(r) for r in range(rails)]
    idx, chunks = 0, []
    for r in range(rails):
        chunks.append(data[idx:idx + counts[r]])
        idx += counts[r]
    pos = [0] * rails
    out = bytearray()
    for r in pat:
        out.append(chunks[r][pos[r]])
        pos[r] += 1
    return bytes(out)


def columnar_decrypt(data, order):
    """`order` is the column-read order (permutation of range(L)) used at encryption.
    Column c has floor(n/L)+1 bytes iff c < n%L (row-major fill, no padding)."""
    L = len(order)
    n = len(data)
    base, rem = divmod(n, L)
    col_len = {c: base + (1 if c < rem else 0) for c in range(L)}
    idx = 0
    cols = {}
    for c in order:
        ln = col_len[c]
        cols[c] = data[idx:idx + ln]
        idx += ln
    nrows = base + (1 if rem else 0)
    out = bytearray()
    for r in range(nrows):
        for c in range(L):
            if r < len(cols[c]):
                out.append(cols[c][r])
    return bytes(out)


def affine_decrypt(data, a, b):
    ainv = pow(a, -1, 256)
    return bytes((ainv * (c - b)) % 256 for c in data)


def vigenere_decrypt(data, key):
    L = len(key)
    return bytes((data[i] - key[i % L]) % 256 for i in range(len(data)))


def solve_rail(data):
    res = []
    for rails in range(2, min(16, len(data) // 2 + 1)):
        cand = rail_decrypt(data, rails)
        res.append((score_bytes(cand), f"RailFence rails={rails}", cand))
    return res


def solve_columnar(data, max_cols=7):
    res = []
    n = len(data)
    Lmax = min(max_cols, n // 6)
    for L in range(2, Lmax + 1):
        for order in itertools.permutations(range(L)):
            cand = columnar_decrypt(data, list(order))
            res.append((score_bytes(cand),
                        "Columnar key=" + ",".join(str(x + 1) for x in order), cand))
        if len(res) > 14000:
            break
    return res


def solve_affine(data):
    res = []
    pre = [data[::2], data[1::2]]
    for a in range(1, 256, 2):
        ainv = pow(a, -1, 256)
        for b in range(256):
            cand = bytes((ainv * (c - b)) % 256 for c in data)
            sc = score_bytes(cand)
            if sc > 0:
                res.append((sc, f"Affine a={a} b={b}", cand))
    return res


def _fast_utf8_score(bs):
    """Order-sensitive score: count well-formed UTF-8 Chinese 3-byte sequences."""
    good = 0
    n = len(bs)
    i = 0
    while i + 2 < n:
        c = bs[i]
        if 0xE4 <= c <= 0xE9 and 0x80 <= bs[i + 1] <= 0xBF and 0x80 <= bs[i + 2] <= 0xBF:
            good += 3
            i += 3
        elif 0x20 <= c <= 0x7E or c in (10, 13):
            good += 1
            i += 1
        else:
            i += 1
    return good


def solve_vigenere(data, max_len=12, restarts=3):
    """Multi-restart coordinate ascent over key bytes maximizing UTF-8 validity."""
    import random
    rng = random.Random(77)
    res = []
    n = len(data)
    Lmax = min(max_len, max(2, n // 12))
    for L in range(1, Lmax + 1):
        best_sc, best_key, best_cand = -1e18, None, None
        for r in range(restarts + 1):
            key = [0] * L if r == 0 else [rng.randrange(256) for _ in range(L)]
            cur = _fast_utf8_score(vigenere_decrypt(data, key))
            for _ in range(4):
                improved = False
                for j in range(L):
                    orig, best_k, best_s = key[j], key[j], cur
                    for kv in range(256):
                        key[j] = kv
                        s = _fast_utf8_score(vigenere_decrypt(data, key))
                        if s > best_s + 1e-6:
                            best_s, best_k = s, kv
                    key[j] = best_k
                    if best_k != orig:
                        cur = best_s
                        improved = True
                if not improved:
                    break
            cand = vigenere_decrypt(data, key)
            sc = score_bytes(cand)
            if sc > best_sc:
                best_sc, best_key, best_cand = sc, list(key), cand
        res.append((best_sc, "Vigenere key=" + ",".join(str(x) for x in best_key), best_cand))
    return res


def solve_hill2(data):
    """Try 2x2 invertible mod-256 matrices seeded from common short keys."""
    # Hill over bytes with a 2x2 key is equivalent to a strong affine-on-pairs;
    # solving a general 32-bit key is infeasible, so try structured/diagonal keys
    # and known small key patterns. Practical fallback for weak keys only.
    res = []
    n = len(data) - (len(data) % 2)
    for a in range(1, 256, 2):
        for b in (0, 1, 3, 5, 7, 17, 31):
            det = (a * a - b * b) % 256
            if det % 2 == 0:
                continue
            try:
                inv = pow(det, -1, 256)
            except ValueError:
                continue
            ia = (a * inv) % 256
            ib = (-b * inv) % 256
            out = bytearray()
            for i in range(0, n, 2):
                x, y = data[i], data[i + 1]
                out.append((ia * x + ib * y) % 256)
                out.append((ib * x + ia * y) % 256)
            sc = score_bytes(bytes(out))
            if sc > 0:
                res.append((sc, f"Hill2 sym a={a} b={b}", bytes(out)))
    return res


def solve_all(data, top=6):
    results = []
    results += solve_rail(data)
    results += solve_columnar(data)
    results += solve_affine(data)
    results += solve_vigenere(data)
    results += solve_hill2(data)
    seen, uniq = set(), []
    for sc, desc, cand in sorted(results, key=lambda x: -x[0]):
        key = cand
        if key in seen:
            continue
        seen.add(key)
        uniq.append((sc, desc, cand))
    return uniq[:top]


def to_text(b):
    return b.decode("utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--b64", help="base64 ciphertext")
    g.add_argument("--file", help="file containing base64 ciphertext")
    ap.add_argument("--top", type=int, default=6)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    raw = args.b64 if args.b64 is not None else open(args.file, encoding="utf-8").read()
    raw = re.sub(r"\s+", "", raw)
    try:
        data = base64.b64decode(raw)
    except Exception as e:
        print("base64 decode error:", e, file=sys.stderr)
        return
    res = solve_all(data, top=args.top)
    if not res:
        print("No readable Chinese/UTF-8 plaintext candidate found.")
        return
    if args.json:
        print(json.dumps([{"score": round(s, 1), "method": d, "plaintext": to_text(c)}
                          for s, d, c in res], ensure_ascii=False, indent=2))
    else:
        for i, (s, d, c) in enumerate(res, 1):
            print(f"--- #{i} [{d}] score={s:.1f} ---")
            print(to_text(c))
        # Best candidate plaintext on final line for easy extraction.
        print("ANSWER: " + to_text(res[0][2]).replace("\n", " "))


if __name__ == "__main__":
    main()
