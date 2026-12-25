# dual-check

`medium` · `binary`

## Brief

Two independent Windows PE binaries, game.exe and checker.exe, are bound by a shared secret. Recover an obfuscated password from game.exe, then read checker.exe's decompiled code to reimplement a chained byte transform and derive the AES-128 key that decrypts the embedded flag.

## Setup

No install step. Run the binaries directly:

```bash
wine bin/game.exe      # or run natively on Windows
wine bin/checker.exe
```

This is a BYOD, artifact-only lab. `docker-compose.yml` only serves the binaries and the player briefing for convenience and is never required to solve it.

## Goal

Recover both passwords and the derived AES key through static analysis, then run checker.exe to decrypt and print the flag.

Check a solve from the lab directory:

```bash
python3 check.py "duck{...}"
```
