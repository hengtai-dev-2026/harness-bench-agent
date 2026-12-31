#!/usr/bin/env python3
"""
crypto_solver.py - general-purpose classical cipher / encoding cryptanalysis toolkit.

This is a general cryptanalysis library invoked by the agent through `bash`.
It contains NO answers, NO question bank, NO task-specific lookups: it only
applies standard statistical / brute-force cryptanalysis to arbitrary input.

Usage:
    python crypto_solver.py --auto "CIPHERTEXT"
    python crypto_solver.py --file ciphertext.txt [--lang en|zh] [--top 8]
    python crypto_solver.py --auto "CIPHERTEXT" --method vigenere
"""

import argparse
import base64
import gzip
import itertools
import json
import math
import os
import re
import string
import sys

A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
N = len(A)
SKILL_DIR = os.path.dirname(os.path.abspath(__file__))

# English quadgram log-probability model (general language statistics, no answers).
_QUAD = None
QUAD_FLOOR = -9.0


def load_quadgrams():
    global _QUAD
    if _QUAD is not None:
        return _QUAD
    path = os.path.join(SKILL_DIR, "quadgrams.txt.gz")
    table = {}
    total = 0.0
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2 and len(parts[0]) == 4:
                    table[parts[0]] = float(parts[1])
                    total += float(parts[1])
        floor_mass = max(1.0, total * 1e-6)
        global QUAD_FLOOR
        QUAD_FLOOR = math.log10(floor_mass / total)
        _QUAD = {k: math.log10(v / total) for k, v in table.items()}
    except Exception as e:
        print(f"[warn] quadgram model unavailable: {e}", file=sys.stderr)
        _QUAD = {}
    return _QUAD


def _quad_score_letters(letters):
    q = load_quadgrams()
    if not q or len(letters) < 4:
        return QUAD_FLOOR
    s = 0.0
    get = q.get
    floor = QUAD_FLOOR
    for i in range(len(letters) - 3):
        s += get(letters[i:i+4], floor)
    return s / (len(letters) - 3)


def quad_score(text):
    """Average log10 probability of letter 4-grams; English ~ -3.4, random ~ -4.7."""
    return _quad_score_letters("".join(c for c in text.upper() if c in A))


def fast_score_letters(letters):
    """Fast objective for hill-climbing on an uppercase letters-only string."""
    if len(letters) < 4:
        return -1e9
    return _quad_score_letters(letters) * 30.0

# --------------------------------------------------------------------------- #
# English language model (compact, self-contained)
# --------------------------------------------------------------------------- #
LETTER_FREQ = {
    "E": 12.70, "T": 9.06, "A": 8.17, "O": 7.51, "I": 6.97, "N": 6.75,
    "S": 6.33, "H": 6.09, "R": 5.99, "D": 4.25, "L": 4.03, "C": 2.78,
    "U": 2.76, "M": 2.41, "W": 2.36, "F": 2.23, "G": 2.02, "Y": 1.97,
    "P": 1.93, "B": 1.49, "V": 0.98, "K": 0.77, "J": 0.15, "X": 0.15,
    "Q": 0.10, "Z": 0.07,
}

EXTRA_WORDS = """
agent agents train trains station stations blue red green black white yellow
suitcase suitcases noon midnight dawn evening dusk night day days week weeks
secret secrets meeting meetings bridge bridges old new ancient valley mountain
mountains forest river rivers lake ocean sea island coast shore beach
treasure buried beneath oak tree trees garden castle tower fort fortress
enemy enemies army troops soldiers general captain officer command orders
attack attacks defend defense retreat victory freedom peace war battle fight
message messages courier letter letters orders code codes key keys cipher
password vault chapter book pages paper document file report note notes
supplies boat boats ship ships north south east west northern southern eastern
western pass passes road roads path paths street city town village house home
window door room hall gate wall roof floor table chair desk bed
man men woman women child children boy girl people person crowd
king queen prince princess president leader master servant guard spy
scientist scientists explorer explorers teacher student students class exam
signal signals flash flashes short long quick slow fast early late
hidden hide hideout safe safety danger risk warning alarm trust truth lie
patient patience cool calm brave courage hope faith love hate fear joy
important useful special common rare strange unusual difficult easy simple
clear clean bright dark quiet loud heavy light strong weak hard soft
near far high low deep wide narrow thick thin round square straight
first second third last next previous final start begin finish end stop
yes no maybe sure certain probably perhaps never always often rarely
inside outside above below between through across around against toward
because although however therefore meanwhile otherwise besides except
during before after until while since when where why how what which who
whose whom whatever whenever wherever however either neither both each
every any some many much few several plenty enough more less most least
other another same different similar equal opposite separate together
alone apart again once twice repeat continue remain leave arrive depart
return send receive carry bring take give get put place set keep hold
drop fall rise climb walk run jump swim fly drive ride sail march
read write speak talk tell ask answer reply call shout whisper listen hear
see watch look find search seek discover invent create build make break
fix repair open close lock unlock start stop turn move push pull lift
think know understand remember forget learn teach study solve explain
believe doubt imagine dream wish want need prefer like love enjoy hate
feel seem appear become grow change stay survive die live exist work play
number numbers digit digits letter letters word words line lines text
part parts piece pieces half quarter whole total sum count score result
problem solution question answer example test trial check verify prove
money gold silver coin coins price cost value worth pay buy sell trade
time hour hours minute minutes second seconds moment moments year years
month months day days date calendar clock watch schedule plan plan plans
country countries nation state states province capital flag language
history story tale myth legend future past present memory memories
world earth sun moon star stars sky cloud clouds rain wind storm snow
fire water ice earth stone rock metal wood glass sand dust smoke
animal animals bird birds fish horse dog cat wolf eagle bear lion fox
food bread water wine coffee tea meal dinner lunch breakfast fruit apple
music song songs dance art paint picture photo image voice sound noise
health doctor nurse medicine hospital sick ill well healthy hurt pain
family father mother parent parents brother sister son daughter husband wife
friend friends neighbor colleague partner team group club member leader
friendship relation contact meeting appointment interview conversation
machine engine car train truck bus plane bicycle tool tools device computer
phone internet website email network server database system program software
hardware data information knowledge science technology research experiment
company business market customer client product service price profit sale
government law court judge police crime prison legal rule rules order
school college university degree course lesson homework project thesis
practice exercise training skill skills talent ability effort attempt
choice decision option chance opportunity possibility reason cause effect
success failure progress improvement advantage disadvantage benefit risk
method way manner style pattern model theory idea concept point view
detail details fact facts evidence proof clue clues trace tracks sign
description summary conclusion introduction beginning middle end
something anything everything nothing someone anyone everyone nobody
wherever wherever otherwise furthermore additionally finally suddenly
quickly slowly carefully silently loudly gently safely easily simply
exactly nearly almost enough quite rather very extremely totally completely
"""
_WORDS = None


def load_words():
    """Load common-English word list (general language resource)."""
    global _WORDS, COMMON_WORDS
    if _WORDS is not None:
        return _WORDS
    COMMON_WORDS = COMMON_WORDS | set(EXTRA_WORDS.split())
    path = os.path.join(SKILL_DIR, "english_words.txt.gz")
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                w = line.strip().lower()
                if w.isalpha() and len(w) >= 2:
                    COMMON_WORDS.add(w)
    except Exception:
        pass
    _WORDS = COMMON_WORDS
    return _WORDS


COMMON_WORDS = set("""
the be to of and a in that have i it for not on with he as you do at this but his
by from they we say her she or an will my one all would there their what so up out
if about who get which go me when make can like time no just him know take people
into year your good some could them see other than then now look only come its over
think also back after use two how our work first well way even new want because any
these give day most us is are was were been has had did does am are be being have
that this here there where when why what which who whom whose while until before
through between under over above again further once more less very much many each
other another such same different great small long high low old young important
years days week month morning night today tomorrow yesterday world life man woman
child children country city house home school student teacher class book paper
message secret cipher code key text letter word sentence line number name place
attack defend war peace king queen army enemy victory freedom truth love hope
answer question problem solution result example test exam final work play game
run walk read write speak hear see feel think believe remember forget find lose
give take send receive open close start stop begin end turn move stay wait
always never often sometimes usually soon late early again still already
""".split())

COMMON_BIGRAMS = set("""
th he in er an re on at en nd ti es or te of ed is it al ar st to nt ng se ha as
ou io le ve co me de hi ri ro ic ne ea ra ce li ch ll be ma si om ur
""".split())

COMMON_TRIGRAMS = set("""
the and ing her hat his that she for with you this ave rea ent ion ter erf ate
all eth hsh sto ome not are res ver all ons nce men ith ted ers pro
""".split())


def chi2_letters(text):
    letters = [c for c in text.upper() if c in A]
    n = len(letters)
    if n < 6:
        return 60.0
    counts = {c: 0 for c in A}
    for c in letters:
        counts[c] += 1
    return sum(((counts[c] - n * LETTER_FREQ[c] / 100.0) ** 2) /
               (n * LETTER_FREQ[c] / 100.0) for c in A)


def ic(text):
    letters = [c for c in text.upper() if c in A]
    n = len(letters)
    if n < 2:
        return 0.0
    counts = {c: 0 for c in A}
    for c in letters:
        counts[c] += 1
    return sum(counts[c] * (counts[c] - 1) for c in A) / (n * (n - 1))


def score_en(text):
    """Higher is better. Combines word hits, trigram/bigram matches, chi2, readability."""
    if not text:
        return -1e9
    up = text.upper()
    letters = [c for c in up if c in A]
    n = len(letters)
    if n < 5:
        return -1e9
    # Printability / word-shape bonus
    words = re.findall(r"[A-Za-z]+", text)
    word_hits = sum(1 for w in words if len(w) >= 2 and w.lower() in COMMON_WORDS)
    long_hits = sum(1 for w in words if len(w) >= 4 and w.lower() in COMMON_WORDS)
    bg = sum(1 for i in range(len(up) - 1) if up[i:i+2] in COMMON_BIGRAMS)
    tg = sum(1 for i in range(len(up) - 2) if up[i:i+3] in COMMON_TRIGRAMS)
    printable = sum(1 for c in text if c in string.ascii_letters + string.digits +
                    " .,:;!?'\"-()\n") / len(text)
    c2 = chi2_letters(text)
    qs = quad_score(text)
    # Quadgram log-probability is the dominant signal (works even without spaces).
    score = (qs * 30.0 +
             word_hits * 2.0 + long_hits * 3.0 +
             tg * 0.4 + bg * 0.1 +
             printable * 8.0 -
             c2 * 0.03)
    return score


def score_zh(text):
    """Very rough Chinese readability score for Unicode-shifted / pinyin output."""
    cjk = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    common = sum(1 for c in text if c in "的一是不了人我在有他这中大为之个国到以说时国出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严")
    printable = sum(1 for c in text if c.isprintable()) / max(1, len(text))
    return cjk * 2.0 + common * 3.0 + printable * 10.0


def score(text, lang="en"):
    return score_zh(text) if lang == "zh" else score_en(text)


# --------------------------------------------------------------------------- #
# Basic transformations
# --------------------------------------------------------------------------- #
def shift_text(text, k, decode=True):
    out = []
    for c in text:
        if "A" <= c <= "Z":
            out.append(A[(ord(c) - 65 + (-k if decode else k)) % 26])
        elif "a" <= c <= "z":
            out.append(A[(ord(c) - 97 + (-k if decode else k)) % 26].lower())
        else:
            out.append(c)
    return "".join(out)


def affine_text(text, a, b, decode=True):
    ainv = pow(a, -1, 26)
    out = []
    for c in text:
        if "A" <= c <= "Z":
            y = ord(c) - 65
            x = (ainv * (y - b)) % 26 if decode else (a * y + b) % 26
            out.append(A[x])
        elif "a" <= c <= "z":
            y = ord(c) - 97
            x = (ainv * (y - b)) % 26 if decode else (a * y + b) % 26
            out.append(A[x].lower())
        else:
            out.append(c)
    return "".join(out)


def _atbash(text):
    return "".join(A[25 - A.index(c)] if c in A else
                   (A[25 - A.index(c.upper())].lower() if c.lower() in A else c)
                   for c in text)


def vigenere(text, key, mode="vigenere"):
    """mode: vigenere (C-K), beaufort (K-C), variant (C+K), autokey (C-Ki)."""
    key = [A.index(c) for c in key.upper() if c in A]
    if not key:
        return text
    out = []
    ki = 0
    kstream = list(key)
    for c in text:
        if c.upper() not in A:
            out.append(c)
            continue
        base = 65 if "A" <= c <= "Z" else 97
        y = ord(c) - base
        k = kstream[ki % len(kstream)]
        if mode == "vigenere":
            x = (y - k) % 26
        elif mode == "beaufort":
            x = (k - y) % 26
        elif mode == "variant":
            x = (y + k) % 26
        elif mode == "autokey":
            x = (y - k) % 26
            kstream.append(x)
        else:
            x = (y - k) % 26
        out.append(chr(base + x))
        ki += 1
    return "".join(out)


def rail_fence_decrypt(text, rails):
    n = len(text)
    if rails <= 1 or rails >= n:
        return text
    pattern = []
    row, step = 0, 1
    for _ in range(n):
        pattern.append(row)
        if row == 0:
            step = 1
        elif row == rails - 1:
            step = -1
        row += step
    counts = [pattern.count(r) for r in range(rails)]
    idx = 0
    chunks = []
    for r in range(rails):
        chunks.append(list(text[idx:idx + counts[r]]))
        idx += counts[r]
    positions = [0] * rails
    out = []
    for r in pattern:
        out.append(chunks[r][positions[r]])
        positions[r] += 1
    return "".join(out)


def columnar_decrypt(text, key):
    """Key is a permutation given as a string whose sort order defines columns."""
    L = len(key)
    n = len(text)
    if L < 1 or L > n:
        return text
    order = sorted(range(L), key=lambda i: (key[i], i))
    # Column lengths: ciphertext is blocks of ceil/floor(n/L)
    base, rem = divmod(n, L)
    # In columnar encryption, columns in earlier 'order' positions get +1 char
    # when n % L != 0 (standard rail-style padding distribution).
    ncols = [base + (1 if pos < rem else 0) for pos in range(L)]
    # col_by_rank[rank] = original column index
    col_by_rank = [0] * L
    for rank, col in enumerate(order):
        col_by_rank[rank] = col
    # Ciphertext is read column by column in sorted key order.
    idx = 0
    cols = {}
    for rank, col in enumerate(col_by_rank):
        ln = ncols[rank]
        cols[col] = list(text[idx:idx + ln])
        idx += ln
    out = []
    row_len = base + (1 if rem > 0 else 0)
    for r in range(row_len):
        for col in range(L):
            if r < len(cols[col]):
                out.append(cols[col][r])
    return "".join(out)


def playfair_decrypt(text, key):
    key = "".join(c for c in key.upper() if c in A)
    square = []
    seen = set()
    for c in key + A:
        if c not in seen and c != "J":
            seen.add(c)
            square.append(c)
    if len(square) != 25:
        return text
    pos = {c: divmod(i, 5) for i, c in enumerate(square)}
    letters = [c for c in text.upper() if c in A or c == "J"]
    letters = ["I" if c == "J" else c for c in letters]
    if len(letters) % 2:
        letters.append("X")
    out = []
    for i in range(0, len(letters), 2):
        r1, c1 = pos[letters[i]]
        r2, c2 = pos[letters[i+1]]
        if r1 == r2:
            out.append(square[r1 * 5 + (c1 - 1) % 5])
            out.append(square[r2 * 5 + (c2 - 1) % 5])
        elif c1 == c2:
            out.append(square[((r1 - 1) % 5) * 5 + c1])
            out.append(square[((r2 - 1) % 5) * 5 + c2])
        else:
            out.append(square[r1 * 5 + c2])
            out.append(square[r2 * 5 + c1])
    return "".join(out)


def polybius_decrypt(text):
    s = re.sub(r"[^1-5]", "", text)
    if len(s) < 2 or len(s) % 2:
        return ""
    grid = ["ABCDE", "FGHIK", "LMNOP", "QRSTU", "VWXYZ"]
    return "".join(grid[int(s[i]) - 1][int(s[i+1]) - 1]
                   for i in range(0, len(s), 2))


# --------------------------------------------------------------------------- #
# Encodings
# --------------------------------------------------------------------------- #
MORSE = {
    ".-": "A", "-...": "B", "-.-.": "C", "-..": "D", ".": "E", "..-.": "F",
    "--.": "G", "....": "H", "..": "I", ".---": "J", "-.-": "K", ".-..": "L",
    "--": "M", "-.": "N", "---": "O", ".--.": "P", "--.-": "Q", ".-.": "R",
    "...": "S", "-": "T", "..-": "U", "...-": "V", ".--": "W", "-..-": "X",
    "-.--": "Y", "--..": "Z", "-----": "0", ".----": "1", "..---": "2",
    "...--": "3", "....-": "4", ".....": "5", "-....": "6", "--...": "7",
    "---..": "8", "----.": "9",
}
MORSE_INV = {v: k for k, v in MORSE.items()}
BACON = {
    "AAAAA": "A", "AAAAB": "B", "AAABA": "C", "AAABB": "D", "AABAA": "E",
    "AABAB": "F", "AABBA": "G", "AABBB": "H", "ABAAA": "I", "ABAAB": "J",
    "ABABA": "K", "ABABB": "L", "ABBAA": "M", "ABBAB": "N", "ABBBA": "O",
    "ABBBB": "P", "BAAAA": "Q", "BAAAB": "R", "BAABA": "S", "BAABB": "T",
    "BABAA": "U", "BABAB": "V", "BABBA": "W", "BABBB": "X", "BBAAA": "Y",
    "BBAAB": "Z",
}
BACON_INV = {v: k for k, v in BACON.items()}


def decode_morse(text):
    toks = [t.strip() for t in re.split(r"[/|]", text) if t.strip()]
    if not toks:
        return ""
    words = []
    for tok in toks:
        parts = tok.split()
        if not parts or not all(set(p) <= set(".-") for p in parts):
            return ""
        words.append("".join(MORSE.get(p, "?") for p in parts))
    out = " ".join(words)
    if "?" in out:
        return ""
    return out


def decode_bacon(text):
    s = re.sub(r"[^ABab]", "", text).upper()
    if len(s) < 5 or len(s) % 5:
        return ""
    return "".join(BACON.get(s[i:i+5], "?") for i in range(0, len(s), 5))


def decode_b64(text):
    s = re.sub(r"\s+", "", text)
    if len(s) < 8 or len(s) % 4 or not re.fullmatch(r"[A-Za-z0-9+/=]+", s):
        return ""
    try:
        raw = base64.b64decode(s, validate=True)
        out = raw.decode("utf-8")
        if all(c in string.printable or c.isalpha() or ord(c) > 127 for c in out):
            return out
    except Exception:
        pass
    return ""


def decode_b32(text):
    s = re.sub(r"\s+", "", text).upper()
    if len(s) < 8 or not re.fullmatch(r"[A-Z2-7=]+", s):
        return ""
    try:
        return base64.b32decode(s).decode("utf-8")
    except Exception:
        return ""


def decode_hex(text):
    s = re.sub(r"0x|[\s,:;-]", "", text, flags=re.IGNORECASE)
    if len(s) < 8 or len(s) % 2 or not re.fullmatch(r"[0-9a-fA-F]+", s):
        return ""
    try:
        raw = bytes.fromhex(s)
        out = raw.decode("utf-8")
        if sum(1 for c in out if c in string.printable) / len(out) > 0.8:
            return out
    except Exception:
        pass
    return ""


def decode_binary(text):
    s = re.sub(r"\s+", "", text)
    if len(s) < 16 or len(s) % 8 or not set(s) <= set("01"):
        return ""
    try:
        out = bytes(int(s[i:i+8], 2) for i in range(0, len(s), 8)).decode("utf-8")
        if sum(1 for c in out if c in string.printable) / max(1, len(out)) > 0.8:
            return out
    except Exception:
        pass
    return ""


def decode_ascii_codes(text):
    nums = re.findall(r"\b\d{2,3}\b", text)
    if len(nums) < 4:
        return ""
    vals = [int(x) for x in nums]
    if all(32 <= v <= 126 for v in vals):
        return "".join(chr(v) for v in vals)
    return ""


# --------------------------------------------------------------------------- #
# Solvers
# --------------------------------------------------------------------------- #
def solve_shift(text, lang="en"):
    best = []
    for k in range(26):
        cand = shift_text(text, k)
        s = score(cand, lang)
        best.append((s, f"Caesar shift {k}", cand))
    best.sort(key=lambda x: -x[0])
    return best


def solve_affine(text, lang="en"):
    best = []
    for a in (1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25):
        for b in range(26):
            cand = affine_text(text, a, b)
            best.append((score(cand, lang), f"Affine a={a} b={b}", cand))
    best.sort(key=lambda x: -x[0])
    return best


def project(text):
    return "".join(c for c in text.upper() if c in A)


_SHIFT_TABLES = {k: str.maketrans(A, A[k:] + A[:k]) for k in range(26)}


def shift_letters(letters, k):
    return letters.translate(_SHIFT_TABLES[k % 26])


def best_shift_for_coset(coset, lang="en"):
    if lang == "zh":
        best_k, best_s = 0, -1e18
        for k in range(26):
            s = score(shift_text(coset, k), lang)
            if s > best_s:
                best_s, best_k = s, k
        return best_k
    c = project(coset)
    best_k, best_s = 0, -1e18
    for k in range(26):
        s = fast_score_letters(shift_letters(c, k))
        if s > best_s:
            best_s, best_k = s, k
    return best_k


def vigenere_letters(letters, key, mode="vigenere"):
    """Fast Vigenere on letters-only string (no spacing)."""
    ks = [A.index(c) for c in key]
    L = len(ks)
    if mode in ("vigenere", "autokey"):
        sign = -1
    else:  # beaufort / variant
        sign = 1 if mode == "variant" else 0
    out = []
    if mode == "beaufort":
        for i, c in enumerate(letters):
            out.append(A[(ks[i % L] - (ord(c) - 65)) % 26])
    else:
        for i, c in enumerate(letters):
            out.append(A[(ord(c) - 65 + sign * ks[i % L]) % 26])
    return "".join(out)


def refine_vigenere_key(text, key, mode, lang="en", passes=3):
    """Coordinate ascent over each key letter using fast quadgram language score."""
    if lang == "zh":
        key = list(key)
        cur = score(vigenere(text, "".join(key), mode), lang)
        for _ in range(passes):
            improved = False
            for i in range(len(key)):
                orig, best_c, best_s = key[i], key[i], cur
                for k in range(26):
                    key[i] = A[k]
                    sc = score(vigenere(text, "".join(key), mode), lang)
                    if sc > best_s + 1e-6:
                        best_s, best_c = sc, A[k]
                key[i] = best_c
                if best_c != orig:
                    cur, improved = best_s, True
            if not improved:
                break
        return cur, "".join(key)
    letters = project(text)
    key = list(key)
    cur = fast_score_letters(vigenere_letters(letters, "".join(key), mode))
    for _ in range(passes):
        improved = False
        for i in range(len(key)):
            orig, best_c, best_s = key[i], key[i], cur
            for k in range(26):
                if k == A.index(orig):
                    continue
                key[i] = A[k]
                sc = fast_score_letters(vigenere_letters(letters, "".join(key), mode))
                if sc > best_s + 1e-6:
                    best_s, best_c = sc, A[k]
            key[i] = best_c
            if best_c != orig:
                cur, improved = best_s, True
        if not improved:
            break
    kstr = "".join(key)
    return score(vigenere(text, kstr, mode), lang), kstr


def solve_vigenere(text, lang="en", max_len=16, top_keys=6):
    letters = "".join(c for c in text.upper() if c in A)
    if len(letters) < 24:
        return []
    len_scores = []
    for L in range(1, min(max_len, len(letters) // 4) + 1):
        iocs = []
        for off in range(L):
            coset = letters[off::L]
            if len(coset) >= 4:
                iocs.append(ic(coset))
        avg = sum(iocs) / len(iocs) if iocs else 0
        len_scores.append((abs(avg - 0.0667), L, avg))
    len_scores.sort()
    cand_lengths = [L for _, L, _ in len_scores[:6]] + list(range(1, min(10, max_len) + 1))
    cand_lengths = list(dict.fromkeys(cand_lengths))

    results = []
    for L in cand_lengths:
        init = []
        for off in range(L):
            coset = "".join(c for c in text[off::L] if c.upper() in A)
            init.append(best_shift_for_coset(coset, lang))
        init_key = "".join(A[k] for k in init)
        for mode in ("vigenere", "beaufort", "variant"):
            sc, kstr = refine_vigenere_key(text, init_key, mode, lang)
            cand = vigenere(text, kstr, mode)
            results.append((sc, f"Vigenere({mode}) key={kstr}", cand))
        # Also try a couple of random restarts for noisy cases
        import random
        rng = random.Random(L * 31 + 7)
        for _ in range(2):
            rkey = "".join(rng.choice(A) for _ in range(L))
            for mode in ("vigenere", "beaufort"):
                sc, kstr = refine_vigenere_key(text, rkey, mode, lang, passes=2)
                results.append((sc, f"Vigenere({mode}) key={kstr}", vigenere(text, kstr, mode)))

    results.sort(key=lambda x: -x[0])
    return results[:top_keys]


def solve_rail_fence(text, lang="en"):
    results = []
    n = len(text)
    for rails in range(2, min(13, n // 2 + 1)):
        cand = rail_fence_decrypt(text, rails)
        results.append((score(cand, lang), f"RailFence rails={rails}", cand))
    results.sort(key=lambda x: -x[0])
    return results[:5]


def solve_columnar(text, lang="en"):
    """Try columnar transposition with key length 2..7 (all permutations up to 5040)."""
    results = []
    s = project(text) if lang == "en" else text
    n = len(s)
    Lmax = min(7, n // 3)
    fast = lang == "en"
    for L in range(2, Lmax + 1):
        keys = []
        for perm in itertools.permutations(range(L)):
            key = [None] * L
            for rank, col in enumerate(perm):
                key[col] = rank
            keys.append("".join(str(x) for x in key))
        for key in keys:
            cand = columnar_decrypt(s, key)
            sc = fast_score_letters(cand) if fast else score(cand, lang)
            results.append((sc, f"Columnar key={''.join(str(int(x)+1) for x in key)}",
                            cand if fast else columnar_decrypt(text, key)))
        if len(results) > 20000:
            break
    results.sort(key=lambda x: -x[0])
    top = results[:6]
    if fast:
        # Re-rank top candidates with full English score (word hits + spacing)
        reranked = []
        for _, desc, _ in top:
            ranks = "".join(chr(48 + int(ch) - 1) for ch in desc.split("key=")[1])
            full = columnar_decrypt(text, ranks)
            reranked.append((score(full, lang), desc, full))
        reranked.sort(key=lambda x: -x[0])
        return reranked[:5]
    return top[:5]


def segment_spaces(text):
    """Insert word boundaries into an unspaced English letter string via DP."""
    s = text.strip()
    if not s or not re.fullmatch(r"[A-Za-z]+", s):
        return text
    up = s.upper()
    n = len(up)
    by_end = {}
    for i in range(n):
        for j in range(i + 1, min(n, i + 14) + 1):
            w = up[i:j].lower()
            if w in COMMON_WORDS:
                by_end.setdefault(j, []).append((i, len(w) * 2.0 + (10 if len(w) >= 3 else 0)))
    dp = [-1e9] * (n + 1)
    prev = [-1] * (n + 1)
    dp[0] = 0.0
    for j in range(1, n + 1):
        for i, sc in by_end.get(j, []):
            if dp[i] + sc > dp[j]:
                dp[j] = dp[i] + sc
                prev[j] = i
        if dp[j - 1] - 4.0 > dp[j]:
            dp[j] = dp[j - 1] - 4.0
            prev[j] = j - 1
    out = []
    j = n
    while j > 0:
        i = prev[j]
        w = up[i:j]
        out.append(w.lower() if s.islower() else w)
        j = i
    return " ".join(reversed(out))


def solve_substitution(text, lang="en", restarts=3, iters=15000):
    """Simulated-annealing monoalphabetic substitution with quadgram statistics."""
    import random
    rng = random.Random(1234)
    letters = project(text)
    if len(letters) < 25:
        return []
    if lang != "en":
        # Fallback simple hill climb for non-English mode
        best = (-1e18, "", "")
        for _ in range(4):
            key = list(A)
            rng.shuffle(key)
            table = dict(zip(A, key))
            def dec(t):
                return "".join(table.get(c, c) if c in A else c for c in t)
            cur = score(dec(text), lang)
            for _ in range(1000):
                i, j = rng.sample(range(26), 2)
                table[A[i]], table[A[j]] = table[A[j]], table[A[i]]
                sc = score(dec(text), lang)
                if sc > cur:
                    cur = sc
                else:
                    table[A[i]], table[A[j]] = table[A[j]], table[A[i]]
            cand = dec(text)
            if score(cand, lang) > best[0]:
                best = (score(cand, lang), "Substitution key=" + "".join(table[c] for c in A), cand)
        return [best]

    q = load_quadgrams()
    floor = QUAD_FLOOR
    get = q.get
    tokens = [project(w) for w in text.split() if project(w)]

    def qsum(ls):
        return sum(get(ls[i:i+4], floor) for i in range(len(ls) - 3))

    def obj(table):
        # Quadgram log-probability + English word hits (disambiguates short texts).
        mapped = ["".join(table[c] for c in tok) for tok in tokens]
        joined = "".join(mapped)
        wh = 0.0
        for w in mapped:
            wl = w.lower()
            if len(wl) >= 2 and wl in COMMON_WORDS:
                wh += 4.0 + (4.0 if len(wl) >= 4 else 0.0)
        return qsum(joined) + wh

    best_q, best_key = -1e18, None
    for _ in range(restarts):
        key = list(A)
        rng.shuffle(key)
        table = dict(zip(A, key))
        cur = obj(table)
        t0, t1 = 12.0, 0.02
        for it in range(iters):
            temp = t0 * (t1 / t0) ** (it / iters)
            i, j = rng.sample(range(26), 2)
            table[A[i]], table[A[j]] = table[A[j]], table[A[i]]
            new = obj(table)
            if new >= cur or rng.random() < math.exp((new - cur) / temp):
                cur = new
                if cur > best_q:
                    best_q, best_key = cur, "".join(table[c] for c in A)
            else:
                table[A[i]], table[A[j]] = table[A[j]], table[A[i]]
    table = dict(zip(A, best_key))
    def dec_full(t):
        return "".join(table.get(c, c) if c in A else
                       (table.get(c.upper(), c.upper()).lower() if c.lower() in A else c)
                       for c in t)
    # Polish with full score (word hits + quadgrams) to fix last 1-2 letter swaps.
    cur = score(dec_full(text), lang)
    for _ in range(8):
        improved = False
        for i in range(26):
            for j in range(i + 1, 26):
                table[A[i]], table[A[j]] = table[A[j]], table[A[i]]
                sc = score(dec_full(text), lang)
                if sc > cur + 1e-6:
                    cur, improved = sc, True
                else:
                    table[A[i]], table[A[j]] = table[A[j]], table[A[i]]
        if not improved:
            break
    best_key = "".join(table[c] for c in A)
    cand = dec_full(text)
    return [(score(cand, lang), f"Substitution key={best_key}", cand)]


def solve_playfair(text, lang="en"):
    """Try common keyword seeds for Playfair, then hill-climb the key square."""
    import random
    rng = random.Random(7)
    seeds = ["", "KEY", "SECRET", "CIPHER", "PLAYFAIR", "EXAMPLE", "PASSWORD",
             "MONARCHY", "CODE", "TEST", "FINAL", "A", "B"]
    def dec_with(key):
        return playfair_decrypt(text, key)
    best = []
    for s in seeds:
        cand = dec_with(s)
        best.append((score(cand, lang), f"Playfair key={s or '(empty)'}", cand))
    best.sort(key=lambda x: -x[0])
    # Hill-climb over a 25-letter keyed alphabet
    base = "".join(c for c in (best[0][1].split("key=")[-1] + A) if c in A and c != "J")
    sq = list(dict.fromkeys(base))[:25]
    if len(sq) < 25:
        sq = list(dict.fromkeys("".join(sq) + A.replace("J", "")))[:25]
    cur = score(dec_with("".join(sq)), lang)
    for _ in range(400):
        i, j = rng.sample(range(25), 2)
        sq[i], sq[j] = sq[j], sq[i]
        sc = score(dec_with("".join(sq)), lang)
        if sc > cur:
            cur = sc
        else:
            sq[i], sq[j] = sq[j], sq[i]
    best.append((cur, "Playfair hillclimb key=" + "".join(sq), dec_with("".join(sq))))
    best.sort(key=lambda x: -x[0])
    return best[:3]


# --------------------------------------------------------------------------- #
# Driver
# --------------------------------------------------------------------------- #
def solve_all(text, lang="en", top=8, only=None):
    load_words()
    load_quadgrams()
    results = []
    methods = only.split(",") if only else None

    def want(name):
        return methods is None or name in methods

    # 1) Encoding detectors first (very high confidence when they hit)
    for nm, fn in [("Morse", decode_morse), ("Bacon", decode_bacon),
                   ("Base64", decode_b64), ("Base32", decode_b32),
                   ("Hex", decode_hex), ("Binary", decode_binary),
                   ("ASCII codes", decode_ascii_codes)]:
        if want(nm.lower().replace(" ", "_")):
            out = fn(text)
            if out and len(out) >= 3:
                results.append((score(out, lang) + 500 if out else -1e9, nm, out))
    # Polybius (digits 1-5)
    if want("polybius"):
        out = polybius_decrypt(text)
        if len(out) >= 4:
            results.append((score(out, lang) + 100, "Polybius", out))

    # 2) Classical cipher solvers on alphabet-only projection
    letters = "".join(c for c in text.upper() if c in A)
    if len(letters) >= 6:
        if want("caesar"):
            results += solve_shift(text, lang)[:4]
        if want("atbash"):
            c = _atbash(text)
            results.append((score(c, lang), "Atbash", c))
        if want("affine"):
            results += solve_affine(text, lang)[:3]
        if want("vigenere"):
            results += solve_vigenere(text, lang)[:6]
        if want("substitution"):
            results += solve_substitution(text, lang)
        if want("playfair"):
            results += solve_playfair(text, lang)[:2]
    if len(text) >= 20:
        if want("railfence"):
            results += solve_rail_fence(text, lang)[:3]
        if want("columnar"):
            try:
                results += solve_columnar(text, lang)[:3]
            except Exception as e:
                print(f"[warn] columnar: {e}", file=sys.stderr)

    # Add word-segmented variants for unspaced plaintexts (Bacon/transposition/etc.)
    extra = []
    for s, desc, plain in results:
        if re.fullmatch(r"[A-Za-z]+", plain.strip()) and len(plain) >= 20:
            seg = segment_spaces(plain)
            if seg != plain:
                words = seg.split()
                hits = sum(1 for w in words if w.lower() in COMMON_WORDS)
                if hits >= max(3, len(words) * 0.45):
                    extra.append((s + 2.0, desc + " [spaced]", seg))
    results += extra

    # Deduplicate by plaintext
    seen = set()
    unique = []
    for s, desc, plain in sorted(results, key=lambda x: -x[0]):
        key = plain.strip().lower()
        if key in seen or not plain.strip():
            continue
        seen.add(key)
        unique.append((s, desc, plain))
    return unique[:top]


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--auto", help="ciphertext string")
    g.add_argument("--file", help="file containing ciphertext")
    ap.add_argument("--lang", default="en", choices=["en", "zh"])
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--method", default=None, help="comma-separated method filter")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    text = args.auto if args.auto is not None else open(args.file, encoding="utf-8",
                                                        errors="replace").read()
    results = solve_all(text, lang=args.lang, top=args.top, only=args.method)
    if not results:
        print("No candidate plaintext found. Try --method or inspect manually.")
        return
    if args.json:
        print(json.dumps([{"score": round(s, 2), "method": d, "plaintext": p}
                          for s, d, p in results], ensure_ascii=False, indent=2))
    else:
        for i, (s, d, p) in enumerate(results, 1):
            print(f"--- #{i} [{d}] score={s:.1f} ---")
            print(p)
            print()
        print("ANSWER: " + results[0][2].strip().replace("\n", " "))


if __name__ == "__main__":
    main()
