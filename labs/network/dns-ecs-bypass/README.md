# DNS ECS Bypass

## Brief

An internal DNS server answers queries for a protected zone. Its operators
only want hosts on the internal network to resolve those names, so anyone
querying from outside gets turned away.

The server does not check where a query really comes from. It trusts
something the client tells it. Work out what that is and read the
protected zone.

## Setup

Start the lab:

    docker compose up -d --build

The DNS server listens on `127.0.0.1:5353` over UDP. Query it with `dig`:

    dig @127.0.0.1 -p 5353 NAME

Start with `flag.ctf.local`.

## Goal

Get past the access check and follow where the protected name leads.
The flag has the form `duck{...}`.

Verify your answer from the lab directory:

```bash
python3 ../../../scripts/check.py .
```
