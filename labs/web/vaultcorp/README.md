# vaultcorp

`hard` · `web`

## Brief

VaultCorp is a cloud backup SaaS used by small businesses to store and manage their data. The company just opened free public registration. An internal red team flagged it for review. Register an account and assess it.

## Setup

```bash
docker compose up --build
```

Open `http://127.0.0.1:5000`.

## Goal

Chain the vulnerabilities to reach remote code execution and read the flag. You may register an account; do not attack the infrastructure itself (no DoS, no container escape).

Check a solve from the repository root:

```bash
python3 scripts/check.py labs/web/vaultcorp
```
