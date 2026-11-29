"""The app registry: which Maniatramco apps use this service, and how Keycloak roles become their permissions.

Adding an app is a new entry in apps.yaml plus its Keycloak client and caller secret; no code changes.
"""
import os
from dataclasses import dataclass, field

import yaml


@dataclass(frozen=True)
class App:
    name: str
    client_ids: frozenset                 # Keycloak clients whose tokens may be presented (the token's azp)
    permissions: dict                     # permission -> Keycloak roles (realm or client) that give it
    resource_prefix: str                  # every resource this app grants starts with this, e.g. 'lapi.'
    caller_secret_env: str                # env var holding the secret the app's backend sends to the caller API
    admin_permission: str = ''            # the app's administrator permission
    admin_excludes: frozenset = field(default_factory=frozenset)  # permissions an administrator never also holds

    def permissions_for(self, roles):
        held = {perm for perm, needed in self.permissions.items() if roles & needed}
        if self.admin_permission in held:
            held -= self.admin_excludes
        return held

    def caller_secret(self):
        return os.getenv(self.caller_secret_env, '')


def parse(document):
    apps = []
    for name, spec in (document.get('apps') or {}).items():
        prefix = str(spec['resource_prefix'])
        if not prefix.endswith('.'):
            raise ValueError(f'{name}: resource_prefix must end with "."')
        apps.append(App(
            name=name,
            client_ids=frozenset(spec['client_ids']),
            permissions={p: frozenset(r) for p, r in spec['permissions'].items()},
            resource_prefix=prefix,
            caller_secret_env=spec['caller_secret_env'],
            admin_permission=spec.get('admin_permission', ''),
            admin_excludes=frozenset(spec.get('admin_excludes', [])),
        ))
    prefixes = [a.resource_prefix for a in apps]
    for a in prefixes:
        for b in prefixes:
            if a != b and b.startswith(a):
                raise ValueError(f'resource prefixes overlap: {a} and {b}')
    return apps


def load(path):
    with open(path, encoding='utf-8') as f:
        return parse(yaml.safe_load(f))
