# Maniatramco identity: rules for agents

- This repo is owned by the Maniatramco GitHub account. Never read from, push to or depend on anything in the
  nexnura-ai organisation; the NexNura contract is followed from documentation only.
- This is the only place that decodes Keycloak tokens or talks to Keycloak. Apps call it; they never get Keycloak
  libraries, realm secrets or password tables.
- Keep the contract in `docs/contract.md` stable. A change to a response shape needs a test and a CHANGELOG line, and
  apps must be checked before it merges.
- Refuse rather than guess: Keycloak or database unavailable is 503, never an allowed answer.
- Never log tokens, caller secrets, client secrets or passwords.
- Tests: `python -m pytest -q`. They use no network and no paid service.
- For each release, bump `identity_service/__init__.py` `VERSION`, the README version and `CHANGELOG.md`.
