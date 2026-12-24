# nexawallet

`hard` · `binary`

## Brief

NexaWallet is a small digital wallet app. Registered users can transfer money up to a fixed limit; try to send more and the app declines it. The app actively watches for tampering and analysis, so a plain decompile-and-edit approach will not get you far on its own.

## Setup

```bash
adb install bin/NexaWallet-debug.apk
```

Requires an Android emulator or device, `adb`, and a Frida stack (tested versions and setup in `docs/operations.mdx`). This is a BYOD artifact lab; `docker-compose.yml` only serves the APK and the player briefing for convenience and is never required to solve it.

## Goal

Get the app to approve and confirm a transfer above its limit using dynamic instrumentation, then recover the minted flag.

Check a solve from the lab directory:

```bash
python3 check.py "duck{...}"
```
