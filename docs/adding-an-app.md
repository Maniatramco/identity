# Adding an app

1. Add an entry to `apps.yaml`: its Keycloak `client_ids`, a `resource_prefix` ending in `.` that no other app's
   prefix starts with, `caller_secret_env`, and the permissions it needs (at least `use_<app>`), each mapped to
   Keycloak roles.
2. Add the app's client (and roles) to `keycloak/realm-maniatramco.json`, and create them in the running realm.
3. Put a random caller secret in the vault and in the identity service's environment under `caller_secret_env`.
4. In the app: copy a thin client like Lapi's `identity.py` (bearer token to `/v1/principal`, 15 s cache, 401 / 403 /
   503, never decoding tokens) and, if it shares records, a grants client for the caller API.
5. Route the app behind the sign-in proxy so its requests carry the person's access token.
6. Add a test case for the new app's permissions to `tests/`.
