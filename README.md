# Maniatramco identity

**Current version: `0.1.0`.** One sign-in and one access record for every Maniatramco app. Lapi is the first app; the
next one is an entry in `apps.yaml`, not a rebuild.

It keeps the contract of the NexNura platform's identity-service (as Aegis uses it), so app code written for that
contract works here. It is an independent implementation owned by Maniatramco and does not use or change anything in
the nexnura-ai organisation.

## What it does

| Part | What |
| --- | --- |
| Keycloak realm `maniatramco` (`keycloak/realm-maniatramco.json`) | People, groups, roles, Google and Microsoft buttons, authenticator codes for administrators |
| User API, port 8080 (`identity_service/main.py`) | `GET /v1/principal`: checks the caller's Keycloak access token and answers who they are and what permissions they hold. Also `/v1/me`, `/v1/entitlements`, `/v1/me/preferences`, `/v1/directory/users` |
| Caller API, port 8081, internal network only | Resource grants at levels viewer < editor < owner, for people and groups, under each app's own prefix (`lapi.dataset.<id>`). Called by app backends with their caller secret |
| Tables (`identity_service/store.py`) | `idn_account_tbl`, `idn_group_member_tbl`, `idn_grant_tbl`, `idn_grant_change_tbl`, `idn_preference_tbl` in the service's own schema |

Apps never decode tokens, store passwords or talk to Keycloak; they ask this service. See `docs/contract.md` for the
endpoints, `docs/adding-an-app.md` for a new app and `docs/deploy.md` for hosting.

## Run the tests

```
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Tests use a generated signing key and SQLite; no Keycloak, network or paid service is needed.

## Run locally

`docker compose -f deploy/compose.yaml up --build` starts Keycloak (with the realm), the user API on 8080 and the
caller API on 127.0.0.1:8081.

## Not in this version

- Admin screens for people, teams, roles and sign-in providers (next: built with the shared UI kit).
- My sessions and sign-out-everywhere through Keycloak's admin API.
- An OpenFGA mirror of the grants. Checks are answered from the grant tables, which is what Lapi's in-memory OpenFGA
  did; OpenFGA is added only if a model needs more than levels and groups.
- The sign-in proxy (oauth2-proxy) and production wiring on `lapi-vm`: part of Lapi's switch-over step.
