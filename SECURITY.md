# Security Policy

## Credentials and data handling

- `flywire-agent` never commits CAVE API tokens, Google credentials, or `.env` files.
- Live CAVE authentication reads only from the standard `CAVEclient` token locations (`~/.cloudvolume/secrets/cave-secret.json`) or the environment variables `CAVE_TOKEN` and `FLYWIRE_API_TOKEN`. Tokens are never logged or sent to an LLM provider.
- Optional LLM orchestration emits typed query schemas and nothing else. It cannot run arbitrary Python, run shell commands, or make unbounded network calls.

## Reporting vulnerabilities

Please report security issues privately to the maintainers. Don't open a public issue containing exploit payloads or credential material.
