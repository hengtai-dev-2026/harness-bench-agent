#!/usr/bin/env python3
"""
Generate a synthetic classical-cipher dataset: ciphertext + question + answer.
Used ONLY for local self-testing and tuning (no real exam data).
"""
import base64
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills"))
import crypto_solver as cs

A = cs.A
RNG = random.Random(2025)

PLAINTEXTS = [
    "THE SECRET MEETING WILL TAKE PLACE AT MIDNIGHT NEAR THE OLD BRIDGE",
    "ATTACK THE EASTERN FORTRESS AT DAWN BEFORE THE ENEMY REINFORCEMENTS ARRIVE",
    "THE HIDDEN TREASURE IS BURIED BENEATH THE ANCIENT OAK TREE IN THE VALLEY",
    "SECURE THE MESSAGE AND DESTROY THE KEY AFTER READING THIS IMPORTANT LETTER",
    "WE MUST RETREAT TO THE MOUNTAINS BEFORE THE ARMY CLOSES IN ON OUR CAMP",
    "THE COURIER WILL CARRY THE ENCRYPTED ORDERS THROUGH THE NORTHERN PASS",
    "MEET THE AGENT AT THE TRAIN STATION WITH THE BLUE SUITCASE AT NOON",
    "THE VICTORY WILL BELONG TO THOSE WHO REMAIN PATIENT AND KEEP THEIR COOL",
    "SEND THE SUPPLIES BY RIVER BOAT UNDER THE COVER OF DARKNESS TONIGHT",
    "THE PASSWORD FOR THE VAULT IS HIDDEN INSIDE THE FIRST CHAPTER OF THE BOOK",
    "KEEP THIS INFORMATION CONFIDENTIAL AND DO NOT SHARE IT WITH ANYONE ELSE",
    "THE EXPLORERS DISCOVERED A LOST CITY DEEP IN THE JUNGLE AFTER MANY DAYS",
    "THE SCIENTISTS WORKED THROUGH THE NIGHT TO SOLVE THE DIFFICULT PROBLEM",
    "A QUICK BROWN FOX JUMPS OVER THE LAZY DOG NEAR THE QUIET VILLAGE",
    "THE GENERAL ORDERED THE TROOPS TO HOLD THEIR POSITIONS UNTIL FURTHER NOTICE",
    "THE SIGNAL WILL BE THREE SHORT FLASHES FOLLOWED BY ONE LONG FLASH",
]

KEYWORDS = ["SECRET", "KEY", "CODE", "CIPHER", "STONE", "RIVER", "SUN", "MOON",
            "WIND", "GOLD", "EAGLE", "SHADOW", "TOWER", "MAPLE", "FLAME"]


def rand_key(n):
    return "".join(RNG.choice(A) for _ in range(n))


def enc_caesar(p):
    k = RNG.randint(1, 25)
    return cs.shift_text(p, -k), f"Caesar shift +{k}"


def enc_atbash(p):
    return cs._atbash(p), "Atbash"


def enc_affine(p):
    a = RNG.choice([3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25])
    b = RNG.randint(1, 25)
    # decrypt with inverse: we want plaintext p -> ciphertext c; use decode=False
    return cs.affine_text(p, a, b, decode=False), f"Affine a={a} b={b}"


def enc_vigenere(p):
    k = rand_key(RNG.choice([3, 4, 5, 6, 7]))
    # vigenere() decrypts C with key; to encrypt P, call with inverse key shifts
    inv = "".join(A[(-A.index(c)) % 26] for c in k)
    return cs.vigenere(p, inv, "vigenere"), f"Vigenere key={k}"


def enc_beaufort(p):
    k = rand_key(RNG.choice([3, 4, 5, 6]))
    return cs.vigenere(p, k, "beaufort"), f"Beaufort key={k}"


def enc_railfence(p):
    letters = "".join(c for c in p.upper() if c in A)
    rails = RNG.randint(2, 5)
    # Build fence rows then read off
    pattern, row, step = [], 0, 1
    for _ in range(len(letters)):
        pattern.append(row)
        if row == 0:
            step = 1
        elif row == rails - 1:
            step = -1
        row += step
    rows = [[] for _ in range(rails)]
    for c, r in zip(letters, pattern):
        rows[r].append(c)
    return "".join("".join(r) for r in rows), f"RailFence rails={rails}"


def enc_substitution(p):
    key = list(A)
    RNG.shuffle(key)
    table = {A[i]: key[i] for i in range(26)}
    out = "".join(table.get(c, c) if c in A else c for c in p)
    return out, "Substitution"


def enc_morse(p):
    words = [" ".join(cs.MORSE_INV[c] for c in w if c in cs.MORSE_INV)
             for w in p.upper().split() if w]
    return " / ".join(words), "Morse"


def enc_bacon(p):
    s = "".join(cs.BACON_INV[c] for c in p.upper() if c in cs.BACON_INV)
    return "".join(x + (" " if (i + 1) % 5 == 0 else "") for i, x in enumerate(s)), "Bacon"


def enc_base64(p):
    return base64.b64encode(p.encode()).decode(), "Base64"


def enc_hex(p):
    return p.encode().hex(), "Hex"


def enc_atbash_lower(p):
    return cs._atbash(p).lower(), "Atbash lowercase"


METHODS = [enc_caesar, enc_atbash, enc_affine, enc_vigenere, enc_beaufort,
           enc_railfence, enc_substitution, enc_morse, enc_bacon, enc_base64,
           enc_hex, enc_atbash_lower]


def build(n=120):
    rows = []
    for i in range(n):
        p = PLAINTEXTS[i % len(PLAINTEXTS)]
        fn = METHODS[i % len(METHODS)]
        cipher, label = fn(p)
        rows.append({
            "id": i,
            "ciphertext": cipher,
            "question": f"Decrypt the following classical cipher and give the plaintext.\n{cipher}",
            "answer": p,
            "method": label,
            "lang": "zh" if fn in (enc_morse, enc_bacon, enc_base64, enc_hex) and False else "en",
        })
    return rows


if __name__ == "__main__":
    out = Path(__file__).parent / "synthetic_ciphers.json"
    data = build(120)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {len(data)} samples to {out}")
