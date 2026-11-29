import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from identity_service import apps as app_registry, config, main, store as store_mod, tokens

ISSUER = 'https://sso.test/realms/maniatramco'
APPS_YAML = {'apps': {
    'lapi': {'client_ids': ['lapi', 'lapi-android'], 'resource_prefix': 'lapi.', 'caller_secret_env': 'TEST_SECRET_LAPI',
             'permissions': {'use_lapi': ['lapi-user', 'lapi-administrator', 'lapi-auditor', 'lapi-contributor'],
                             'manage_lapi': ['lapi-administrator'], 'audit_lapi': ['lapi-auditor'],
                             'contribute_lapi': ['lapi-contributor']},
             'admin_permission': 'manage_lapi', 'admin_excludes': ['audit_lapi', 'contribute_lapi']},
    'notes': {'client_ids': ['notes'], 'resource_prefix': 'notes.', 'caller_secret_env': 'TEST_SECRET_NOTES',
              'permissions': {'use_notes': ['notes-user']}},
}}


class Keys:
    def __init__(self):
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.down = False

    def key_for(self, token):
        if self.down:
            raise tokens.KeysUnavailable('down')
        return self.private.public_key()

    def token(self, sub='u1', roles=(), groups=(), azp='lapi', iss=ISSUER, exp_in=300, typ='Bearer', **extra):
        now = int(time.time())
        claims = {'iss': iss, 'sub': sub, 'azp': azp, 'typ': typ, 'iat': now, 'exp': now + exp_in, 'jti': str(uuid.uuid4()),
                  'preferred_username': extra.pop('username', sub), 'given_name': 'Test', 'family_name': sub.upper(),
                  'email': sub + '@example.test', 'realm_access': {'roles': list(roles)}, 'groups': list(groups)}
        claims.update(extra)
        return jwt.encode(claims, self.private, algorithm='RS256')


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('TEST_SECRET_LAPI', 'lapi-secret')
    monkeypatch.setenv('TEST_SECRET_NOTES', 'notes-secret')
    keys = Keys()
    apps = app_registry.parse(APPS_YAML)
    settings = config.Settings(issuer=ISSUER, jwks_url='unused', database_url=f'sqlite:///{tmp_path}/identity.db', apps_file='unused')
    store = store_mod.Store(settings.database_url)
    store.create_tables()
    verifier = tokens.Verifier(ISSUER, keys.key_for, {c for a in apps for c in a.client_ids})
    runtime = main.Runtime(settings, apps, verifier, store)

    class Env:
        pass
    e = Env()
    e.keys, e.runtime, e.store = keys, runtime, store
    e.user = TestClient(main.create_user_app(runtime))
    e.caller = TestClient(main.create_caller_app(runtime))
    e.lapi = {'Authorization': 'Bearer lapi-secret'}
    e.notes = {'Authorization': 'Bearer notes-secret'}
    e.as_user = lambda token: {'Authorization': 'Bearer ' + token}
    return e
