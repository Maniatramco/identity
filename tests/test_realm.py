"""The realm file for new installs gives tokens the claims this service checks (sub, roles, azp, groups, amr)."""
import json
from pathlib import Path

REALM = json.loads((Path(__file__).resolve().parents[1] / 'keycloak' / 'realm-maniatramco.json').read_text(encoding='utf-8'))


def test_keycloak_creates_its_built_in_scopes():
    # A "clientScopes" list in an imported realm replaces Keycloak's built-in scopes (basic, roles, profile ...),
    # and tokens then carry no sub and no roles, so every token is refused.
    assert 'clientScopes' not in REALM


def test_every_client_gets_sub_roles_groups_and_amr():
    for client in REALM['clients']:
        assert {'basic', 'roles'} <= set(client['defaultClientScopes']), client['clientId']
        mappers = {m['protocolMapper'] for m in client.get('protocolMappers', [])}
        assert {'oidc-group-membership-mapper', 'oidc-amr-mapper'} <= mappers, client['clientId']
