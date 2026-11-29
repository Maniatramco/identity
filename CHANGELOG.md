# Changelog

## 0.1.0 (unreleased)

- First version: user API (`/v1/principal`, `/v1/me`, `/v1/entitlements`, `/v1/me/preferences`,
  `/v1/directory/users`) and caller API (resource grants at viewer, editor and owner for people and groups, per-app
  prefixes, change log), with tests.
- App registry `apps.yaml` with Lapi as the first app.
- Keycloak realm `maniatramco` for new installs and local development, a Dockerfile and a local compose file.
