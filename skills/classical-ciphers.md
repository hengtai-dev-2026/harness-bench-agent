# Classical cipher & encoding field guide

Use `bash` + a general cryptanalysis engine; NO hardcoded answers, NO question lookup.

## Byte-level (mod 256) ciphers on UTF-8 / Chinese plaintext
If the ciphertext is Base64 (or an integer list of bytes) and the plaintext is
Chinese/UTF-8 text encoded byte-by-byte with Hill / Vigenere / Affine /
Columnar / Rail Fence under mod 256, use:
```
python <SKILLS>/byte_cipher_solver.py --b64 "<base64 ciphertext>" --top 6
```
(also `--file <path>`). It brute-forces Rail Fence / Columnar / Affine and
coordinate-ascends Vigenere / Hill2 keys, ranking by valid-UTF-8 and common
Chinese character frequency. Last line `ANSWER: <plaintext>` is the best guess.
Note: on Windows Git Bash, pass the skills path with forward slashes and quotes,
e.g. `python "C:/.../skills/byte_cipher_solver.py" --b64 "..."`.

## Letter-based classical ciphers
Use `bash` + `python <SKILLS>/crypto_solver.py` (below).

## Fastest path (1 bash call)
```
python <SKILLS>/crypto_solver.py --auto "CIPHERTEXT" --lang en --top 8
```
It automatically tries: Morse, Bacon, Base64/32, Hex, Binary, ASCII codes,
Polybius, Caesar/ROT, Atbash, Affine, Vigenere/Beaufort/Variant/Autokey,
monoalphabetic substitution (hill climbing), Rail Fence, Columnar Transposition,
and Playfair. Candidates are ranked by English letter chi-square, common-word
hits, bigram/trigram matches, and printability. Chinese mode: `--lang zh`.

Use `--file path/to/cipher.txt` for long ciphertext, `--method vigenere,caesar`
to restrict, `--json` for machine-readable output. The last line `ANSWER: ...`
is the top candidate.

## Reading the result
- The correct plaintext usually stands out: real English words, coherent grammar.
- If the top candidate is gibberish, do NOT trust the score blindly:
  1. Check whether spaces/punctuation were stripped from the ciphertext.
  2. Try `--lang zh` if the question implies Chinese plaintext.
  3. Restrict with `--method` to avoid an encoding detector misfiring.
  4. Inspect the raw ciphertext shape before choosing methods.

## Method selection cheat sheet
| Ciphertext shape | Likely method |
|---|---|
| dots and dashes `. - /` | Morse |
| only A/B or two symbols | Bacon (or binary) |
| trailing `=`, mixed case alphanumerics | Base64 |
| A-Z2-7 + `=` | Base32 |
| `[0-9a-f]{2}` pairs | Hex (try UTF-8 / ASCII) |
| groups of 8 bits `0101...` | Binary |
| numbers 32-126 or 65-90 | ASCII codes |
| digits 1-5 only | Polybius square |
| single alphabet, similar letter freq to English | Caesar / Atbash / Affine / Substitution |
| single alphabet, flattened frequency, long | Monoalphabetic substitution |
| periodic repeats, IoC ~0.04-0.05 | Vigenere / Beaufort / Autokey |
| pairs of letters (digraphs), even length | Playfair / Bifid |
| odd letter order, same letters as plaintext | Rail Fence / Columnar transposition |

## Manual verification / advanced work
If the automatic solver fails, use Python via `bash` to:
- Compute Index of Coincidence to find Vigenere key length: for L=1..20,
  split ciphertext into L cosets and average their IoC; peak near 0.0667.
- Kasiski: find repeated trigrams, take gcd of distances between occurrences.
- Frequency analysis: compare ciphertext letter counts to `LETTER_FREQ`.
- Vigenere coset attack: for each coset, choose the Caesar shift minimizing
  chi-square against English letter frequencies -> key letter.
- Transposition: brute force rail counts / column permutations and score.
- Substitution: hill-climb a 26-letter key swapping two letters at a time,
  maximizing English word/bigram score (already implemented in crypto_solver.py).
- Autokey: try known-plaintext cribs (`the`, `flag`, `secret`, `attack`) with
  the recovered priming key.

## Answer formatting
Return the decrypted plaintext (or the asked key / method) exactly as the
question requests in `<final>{"answer": "...", "outputs": []}</final>`.
If the question asks to write the plaintext to a file, use `write_file` and
list the file in `outputs` with a short description.
