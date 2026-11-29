# API contract

Shapes follow the NexNura identity-service contract that Aegis's `identity.py` and `dataset_grants.py` call, with
Maniatramco names. Anything an app depends on here is covered by a test in `tests/`.

## User API (port 8080): `Authorization: Bearer <the person's Keycloak access token>`

| Call | Answer |
| --- | --- |
| `GET /v1/principal`, `GET /v1/me` | `{issuer, account: {kind, id, username, first_name, last_name, name, email, email_verified, is_active, issuer}, permissions: [...], groups: [...], second_factor}` |
| `GET /v1/entitlements` | `{products: ["lapi", ...]}`: apps whose `use_<app>` permission the person holds |
| `GET /v1/me/preferences`, `PUT /v1/me/preferences` | The person's own JSON object (at most 32 KB) |
| `GET /v1/directory/users` | `{users: [{id, username, name, email, kind, last_seen_at}]}`; needs a `manage_*` or `audit_*` permission |
| `GET /health`, `GET /ready` | No token. `ready` also checks the database |

Answers: 401 no, bad or expired token, wrong issuer, or a token issued to an unregistered client; 403 missing permission;
503 Keycloak's signing keys cannot be fetched or the database is unavailable (never a guess; the caller API answers 503 the same way). Answers are cached for 15 seconds per token hash, never past
the token's expiry.

Token rules: signature from the realm's keys (RS256 or ES256), `iss` equal to `IDENTITY_ISSUER`, `typ` Bearer, `azp`
one of the registered `client_ids`. Roles are read from `realm_access.roles` and every `resource_access.*.roles`.

## Caller API (port 8081): `Authorization: Bearer <the app's caller secret>`

An app may only name resources under its own `resource_prefix` (403 otherwise). `X-Maniatramco-Actor` names the person
who made a change, for the change log. Subjects are `user/<Keycloak account id>` or `group/<group path without the
leading slash>`, nested paths such as `group/Finance/Audit` included; a user must have signed in at least once (404 otherwise).

| Call | Answer |
| --- | --- |
| `GET /v1/subjects/user/{id}/resources?prefix=&relation=viewer&effective=true` | `{resources: [...], levels: {resource: relation}}`: what the person holds at `relation` or above, directly or through groups; the highest level wins |
| `GET /v1/subjects/{kind}/{id}/resources?prefix=` | `{grants: [{resource, relation}]}`: the subject's own grants |
| `PUT /v1/subjects/{kind}/{id}/resources?prefix=&relation=` | Body `{resources: [...]}` (all at `relation`) and/or `{grants: [{resource, relation}]}`. Makes the subject's grants under `prefix` exactly these |
| `PUT /v1/resources/{resource}/grants/{relation}/{kind}/{id}` | Set one grant (`{changed}`) |
| `DELETE /v1/resources/{resource}/grants/{kind}/{id}` | Remove one grant (`{changed}`) |
| `GET /v1/resources/{resource}/subjects` | `{subjects: [{kind, id, relation}]}` |
| `GET /v1/check?resource=&relation=&user=` | `{allowed, relation}` |
| `GET /v1/changes?prefix=&limit=` | The change log, newest first |

Differences from NexNura's contract: levels (editor, owner) besides viewer, the `levels` map, `/v1/check`,
`/v1/changes`, and the actor header name `X-Maniatramco-Actor`.
