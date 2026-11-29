"""The user API: tokens in, principal out (the contract apps code against)."""


def test_no_token_or_bad_token_is_401(env):
    assert env.user.get('/v1/principal').status_code == 401
    assert env.user.get('/v1/principal', headers={'Authorization': 'Bearer nonsense'}).status_code == 401


def test_principal_has_the_identity_service_shape(env):
    body = env.user.get('/v1/principal', headers=env.as_user(env.keys.token('u1', roles=['lapi-user'], groups=['/Finance/Audit']))).json()
    assert body['issuer'] == 'https://sso.test/realms/maniatramco'
    assert body['account']['id'] == 'u1' and body['account']['kind'] == 'user'
    assert body['account']['email'] == 'u1@example.test' and body['account']['first_name'] == 'Test'
    assert body['permissions'] == ['use_lapi']
    assert body['groups'] == ['Finance/Audit']


def test_tokens_from_other_issuers_clients_or_expired_are_refused(env):
    for token in (env.keys.token(iss='https://evil.test/realms/x'), env.keys.token(azp='someone-else'),
                  env.keys.token(exp_in=-3600), env.keys.token(typ='ID')):
        assert env.user.get('/v1/principal', headers=env.as_user(token)).status_code == 401


def test_administrator_is_never_also_auditor_or_contributor(env):
    token = env.keys.token('boss', roles=['lapi-administrator', 'lapi-auditor', 'lapi-contributor'])
    assert env.user.get('/v1/principal', headers=env.as_user(token)).json()['permissions'] == ['manage_lapi', 'use_lapi']


def test_client_roles_count_too(env):
    token = env.keys.token('c1', resource_access={'lapi': {'roles': ['lapi-auditor']}})
    assert env.user.get('/v1/principal', headers=env.as_user(token)).json()['permissions'] == ['audit_lapi', 'use_lapi']


def test_keycloak_outage_is_503_not_a_guess(env):
    env.keys.down = True
    response = env.user.get('/v1/principal', headers=env.as_user(env.keys.token()))
    assert response.status_code == 503 and response.headers['retry-after'] == '1'


def test_answers_are_cached_per_token(env):
    token = env.keys.token('u1', roles=['lapi-user'])
    assert env.user.get('/v1/principal', headers=env.as_user(token)).status_code == 200
    env.keys.down = True
    assert env.user.get('/v1/principal', headers=env.as_user(token)).status_code == 200


def test_entitlements_list_each_app_the_person_may_use(env):
    token = env.keys.token('u1', roles=['lapi-user', 'notes-user'], azp='notes')
    assert env.user.get('/v1/entitlements', headers=env.as_user(token)).json() == {'products': ['lapi', 'notes']}
    token = env.keys.token('u2', roles=[])
    assert env.user.get('/v1/entitlements', headers=env.as_user(token)).json() == {'products': []}


def test_preferences_are_per_person(env):
    a, b = env.as_user(env.keys.token('a', roles=['lapi-user'])), env.as_user(env.keys.token('b', roles=['lapi-user']))
    assert env.user.put('/v1/me/preferences', headers=a, json={'theme': 'dark'}).json() == {'theme': 'dark'}
    assert env.user.get('/v1/me/preferences', headers=b).json() == {}


def test_directory_is_for_administrators_and_auditors_only(env):
    env.user.get('/v1/principal', headers=env.as_user(env.keys.token('u1', roles=['lapi-user'])))
    assert env.user.get('/v1/directory/users', headers=env.as_user(env.keys.token('u1', roles=['lapi-user']))).status_code == 403
    users = env.user.get('/v1/directory/users', headers=env.as_user(env.keys.token('aud', roles=['lapi-auditor']))).json()['users']
    assert [u['id'] for u in users] == ['aud', 'u1']


def test_health_and_ready_need_no_token(env):
    assert env.user.get('/health').json()['status'] == 'ok'
    assert env.caller.get('/ready').json() == {'status': 'ready'}
