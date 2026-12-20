---
name: ctf-solver
description: Use when solving a CTF challenge or a security training lab you are allowed to attack: gives the method per category (web, crypto, forensics, reversing, pwn, misc, OSINT) and what to try first.
---

# CTF method

Only for competitions, labs and systems the user owns or may test. Start with
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ctf_triage.py" <files>`, then follow the category.

## Forensics / stego / misc
- Trust the real type from magic bytes, not the extension. Data after the end of an image or archive is common.
- Embedded files at an offset: carve with `dd` or `binwalk -e`; `exiftool` for metadata; `zsteg` for PNG/BMP bits,
  `steghide`/`stegseek` for JPEG with a password list; spectrogram for audio.
- pcap: `tshark -r f.pcap -q -z follow,tcp,ascii,0`, export objects, look at DNS names and odd protocols.
- Memory or disk images: `volatility3` plugins (pslist, filescan, cmdline), `strings`, `foremost`.

## Crypto
- Identify first: encoding (base64/32/58, hex), classic cipher (frequency, index of coincidence), or modern.
- RSA: small `e`, shared primes (gcd of moduli), factor with `factordb` or `sage`/`sympy`, Wiener for large `e`.
- XOR: single-byte key by scoring English text; repeating key by Hamming distance. AES: ECB shows repeated blocks;
  CBC bit-flip and padding oracle need the matching oracle. Never brute force a modern key without a weakness.

## Web
- Read everything first: page source, JS, `robots.txt`, comments, cookies, headers, API calls in the network tab.
- Test one input class at a time: SQL injection, SSTI, command injection, path traversal, SSRF, auth/JWT mistakes
  (`alg: none`, weak secret), IDOR, deserialisation. Use the target only as the competition allows. Keep requests small.

## Reversing / pwn
- `file`, `strings`, `checksec`, then a decompiler (Ghidra) or `objdump -d`; trace with `ltrace`/`strace`. Run unknown
  binaries only inside a throwaway container or VM.
- Pwn: find the bug class (stack overflow, format string, heap, logic), note the protections, build the exploit step
  by step with `pwntools`, test locally before the remote service.

## Habits
- Keep a log of hypotheses and results. Note the flag format and check candidates against it.
- Do not attack infrastructure outside the stated scope, and do not share flags before the event allows it.
