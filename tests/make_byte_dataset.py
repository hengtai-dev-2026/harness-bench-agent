#!/usr/bin/env python3
"""Synthetic UTF-8 + mod-256 cipher dataset for local self-test."""
import base64, json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills"))
import byte_cipher_solver as bcs

RNG = random.Random(2025)
TEXTS = [
    "队长，龙舟训练视频里我们前后桨总差半拍。船尾几个人说逆风时听不到口令，鼓手愿意试试把鼓架抬高，好让后排看见他的手势。",
    "各位同学请注意，期末考试将于下周一上午九点在第三教学楼举行，请提前十五分钟到场并携带学生证和黑色签字笔。",
    "会议纪要：本次讨论确定了新产品的发布时间表和市场营销方案，技术组负责完成压力测试，运营组准备宣传材料。",
    "最近天气转凉，请大家注意添衣保暖。图书馆开放时间调整为早八点至晚十点，自习座位需要提前通过系统预约。",
    " rew: 数据安全法要求对重要数据实行分级分类保护，任何单位和个人不得非法收集、使用、加工、传输他人个人信息。",
]

def enc_rail(p, rails):
    b = p.encode("utf-8")
    n = len(b); pat, row, step = [], 0, 1
    for _ in range(n):
        pat.append(row)
        if row == 0: step = 1
        elif row == rails - 1: step = -1
        row += step
    rows = [[] for _ in range(rails)]
    for c, r in zip(b, pat): rows[r].append(c)
    return bytes(c for r in rows for c in r)

def enc_col(p, order):
    """Row-major fill, read columns in `order` (no padding)."""
    b = p.encode("utf-8"); L = len(order)
    n = len(b); base, rem = divmod(n, L)
    base_rows = [b[i*L:(i+1)*L] for i in range(base)]
    if rem:
        base_rows.append(b[base*L:])
    col_len = {c: base + (1 if c < rem else 0) for c in range(L)}
    out = bytearray()
    for c in order:
        for row in base_rows:
            if c < len(row):
                out.append(row[c])
    return bytes(out)

def enc_affine(p, a, bb):
    return bytes((a * c + bb) % 256 for c in p.encode("utf-8"))

def enc_vig(p, key):
    b = p.encode("utf-8")
    return bytes((b[i] + key[i % len(key)]) % 256 for i in range(len(b)))

rows = []
for i, t in enumerate(TEXTS):
    rows.append(("RailFence", t, base64.b64encode(enc_rail(t, [5,7,3,9,6][i])).decode()))
    key = list(range(5)); RNG.shuffle(key)
    rows.append(("Columnar", t, base64.b64encode(enc_col(t, key)).decode()))
    rows.append(("Affine", t, base64.b64encode(enc_affine(t, RNG.choice([3,5,7,9,15,17,21]), RNG.randint(1,255))).decode()))
    rows.append(("Vigenere", t, base64.b64encode(enc_vig(t, bytes(RNG.randint(1,255) for _ in range(4)))).decode()))

out = Path(__file__).parent / "synthetic_byte_ciphers.json"
out.write_text(json.dumps([{"method": m, "answer": t, "b64": c} for m,t,c in rows],
                          ensure_ascii=False, indent=2), encoding="utf-8")
print("wrote", len(rows), "samples")
