"""Settings, all from the environment. No secret has a default."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    issuer: str                 # the Keycloak realm, e.g. https://sso.example.org/realms/maniatramco
    jwks_url: str               # where the realm's signing keys are; defaults to the realm's certs endpoint
    database_url: str           # SQLAlchemy URL of the service's own schema
    apps_file: str              # the app registry (apps.yaml)
    principal_cache_seconds: float = 15.0
    clock_leeway_seconds: int = 30


def load():
    issuer = os.getenv('IDENTITY_ISSUER', '').strip().rstrip('/')
    if not issuer:
        raise RuntimeError('IDENTITY_ISSUER is not set')
    return Settings(
        issuer=issuer,
        jwks_url=os.getenv('IDENTITY_JWKS_URL', '').strip() or issuer + '/protocol/openid-connect/certs',
        database_url=os.getenv('IDENTITY_DATABASE_URL', 'sqlite:///./identity.db'),
        apps_file=os.getenv('IDENTITY_APPS_FILE', 'apps.yaml'),
        principal_cache_seconds=float(os.getenv('IDENTITY_PRINCIPAL_CACHE_SECONDS', '15')),
    )
