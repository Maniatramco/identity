# Deploy

One image (`Dockerfile`) runs both APIs: `uvicorn --factory identity_service.main:user_app --port 8080` and
`... :caller_app --port 8081`.

## Environment

| Variable | Meaning |
| --- | --- |
| `IDENTITY_ISSUER` | The realm's issuer URL as it appears in tokens, e.g. `https://<host>/realms/maniatramco` |
| `IDENTITY_JWKS_URL` | Optional; where to fetch the realm's keys from inside the network (defaults to the issuer's certs URL) |
| `IDENTITY_DATABASE_URL` | The service's own schema. On OCI: `oracle+oracledb://IDENTITY:<password>@<dsn>` in the existing `lapidb` |
| `IDENTITY_APPS_FILE` | Defaults to `apps.yaml` in the image |
| `IDENTITY_CALLER_SECRET_<APP>` | One per app, from OCI Vault |

## First host: `lapi-vm` (OCI Always Free)

Runs beside Lapi's containers on the Docker network, done in Lapi's switch-over step from `lapi_deploy`:

- `identity` (8080) and `identity-callers` (8081) are not published to the internet. Only the sign-in proxy is.
- oauth2-proxy (`keycloak-oidc` provider, client `lapi`) sits behind Caddy, keeps the session cookie and forwards the
  person's access token to Lapi as `Authorization: Bearer`.
- The existing Keycloak keeps running. Its realm `lapi` is renamed to `maniatramco` (people, passwords, Google and
  Microsoft links stay); the realm file here is for new installs and local development.
- A database user `IDENTITY` in `lapidb` owns the tables; they are created on start.

If Lapi moves to Kubernetes later, the same image runs as a Deployment with two Services.
