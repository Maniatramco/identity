"""The caller API: dataset levels for users and groups, kept per app."""


def seen(env, sub, groups=()):
    env.user.get('/v1/principal', headers=env.as_user(env.keys.token(sub, roles=['lapi-user'], groups=groups)))


def test_unknown_or_missing_caller_secret_is_401(env):
    assert env.caller.get('/v1/subjects/user/u1/resources', params={'prefix': 'lapi.'}).status_code == 401
    assert env.caller.get('/v1/subjects/user/u1/resources', params={'prefix': 'lapi.'},
                          headers={'Authorization': 'Bearer wrong'}).status_code == 401


def test_an_app_only_reaches_its_own_resources(env):
    seen(env, 'u1')
    assert env.caller.put('/v1/resources/notes.page.1/grants/viewer/user/u1', headers=env.lapi).status_code == 403
    assert env.caller.get('/v1/subjects/user/u1/resources', params={'prefix': 'notes.'}, headers=env.lapi).status_code == 403
    assert env.caller.put('/v1/resources/notes.page.1/grants/viewer/user/u1', headers=env.notes).status_code == 200
    assert env.caller.get('/v1/subjects/user/u1/resources', params={'prefix': 'lapi.'}, headers=env.lapi).json() == {'grants': []}


def test_levels_include_the_lower_ones_and_the_highest_wins(env):
    seen(env, 'u1', groups=['/Finance'])
    env.caller.put('/v1/resources/lapi.dataset.a/grants/viewer/user/u1', headers=env.lapi)
    env.caller.put('/v1/resources/lapi.dataset.a/grants/owner/group/Finance', headers=env.lapi)
    env.caller.put('/v1/resources/lapi.dataset.b/grants/editor/user/u1', headers=env.lapi)
    q = {'prefix': 'lapi.dataset.', 'effective': 'true'}
    viewer = env.caller.get('/v1/subjects/user/u1/resources', params={**q, 'relation': 'viewer'}, headers=env.lapi).json()
    assert viewer == {'resources': ['lapi.dataset.a', 'lapi.dataset.b'], 'levels': {'lapi.dataset.a': 'owner', 'lapi.dataset.b': 'editor'}}
    owner = env.caller.get('/v1/subjects/user/u1/resources', params={**q, 'relation': 'owner'}, headers=env.lapi).json()
    assert owner['resources'] == ['lapi.dataset.a']
    check = env.caller.get('/v1/check', params={'resource': 'lapi.dataset.b', 'relation': 'owner', 'user': 'u1'}, headers=env.lapi).json()
    assert check == {'allowed': False, 'relation': 'editor'}


def test_group_grants_follow_the_groups_in_the_latest_token(env):
    seen(env, 'u1', groups=['/Finance'])
    env.caller.put('/v1/resources/lapi.dataset.a/grants/viewer/group/Finance', headers=env.lapi)
    q = {'prefix': 'lapi.', 'effective': 'true'}
    assert env.caller.get('/v1/subjects/user/u1/resources', params=q, headers=env.lapi).json()['resources'] == ['lapi.dataset.a']
    env.runtime._cache.clear()
    seen(env, 'u1', groups=[])
    assert env.caller.get('/v1/subjects/user/u1/resources', params=q, headers=env.lapi).json()['resources'] == []


def test_replace_sets_exactly_the_given_grants_and_logs_the_actor(env):
    seen(env, 'u1')
    env.caller.put('/v1/resources/lapi.dataset.old/grants/viewer/user/u1', headers=env.lapi)
    body = env.caller.put('/v1/subjects/user/u1/resources', params={'prefix': 'lapi.dataset.'},
                          headers={**env.lapi, 'X-Maniatramco-Actor': 'admin1'},
                          json={'grants': [{'resource': 'lapi.dataset.x', 'relation': 'editor'}], 'resources': ['lapi.dataset.y']}).json()
    assert body == {'grants': [{'resource': 'lapi.dataset.x', 'relation': 'editor'}, {'resource': 'lapi.dataset.y', 'relation': 'viewer'}]}
    changes = env.caller.get('/v1/changes', params={'prefix': 'lapi.'}, headers=env.lapi).json()['changes']
    assert {(c['action'], c['resource'], c['actor']) for c in changes} >= {('remove', 'lapi.dataset.old', 'admin1'), ('set', 'lapi.dataset.x', 'admin1')}


def test_unknown_accounts_and_bad_levels_are_refused(env):
    assert env.caller.put('/v1/resources/lapi.dataset.a/grants/viewer/user/nobody', headers=env.lapi).status_code == 404
    seen(env, 'u1')
    assert env.caller.put('/v1/resources/lapi.dataset.a/grants/superuser/user/u1', headers=env.lapi).status_code == 400
    assert env.caller.put('/v1/subjects/user/u1/resources', params={'prefix': 'lapi.dataset.'}, headers=env.lapi,
                          json={'resources': ['lapi.other.z']}).status_code == 400


def test_members_of_a_resource_and_removal(env):
    seen(env, 'u1')
    env.caller.put('/v1/resources/lapi.dataset.a/grants/editor/user/u1', headers=env.lapi)
    env.caller.put('/v1/resources/lapi.dataset.a/grants/viewer/group/Sales', headers=env.lapi)
    assert env.caller.get('/v1/resources/lapi.dataset.a/subjects', headers=env.lapi).json() == {'subjects': [
        {'kind': 'group', 'id': 'Sales', 'relation': 'viewer'}, {'kind': 'user', 'id': 'u1', 'relation': 'editor'}]}
    assert env.caller.delete('/v1/resources/lapi.dataset.a/grants/user/u1', headers=env.lapi).json() == {'changed': True}
    assert env.caller.delete('/v1/resources/lapi.dataset.a/grants/user/u1', headers=env.lapi).json() == {'changed': False}


def test_prefix_wildcards_are_literal(env):
    seen(env, 'u1')
    env.caller.put('/v1/resources/lapi.dataset.a/grants/viewer/user/u1', headers=env.lapi)
    assert env.caller.get('/v1/subjects/user/u1/resources', params={'prefix': 'lapi.%'}, headers=env.lapi).json() == {'grants': []}


def test_nested_group_paths_work_in_every_grant_route(env):
    seen(env, 'u1', groups=['/Finance/Audit'])
    assert env.caller.put('/v1/resources/lapi.dataset.a/grants/editor/group/Finance/Audit', headers=env.lapi).json() == {'changed': True}
    assert env.caller.get('/v1/subjects/group/Finance/Audit/resources', params={'prefix': 'lapi.'}, headers=env.lapi).json() == {
        'grants': [{'resource': 'lapi.dataset.a', 'relation': 'editor'}]}
    env.caller.put('/v1/subjects/group/Finance/Audit/resources', params={'prefix': 'lapi.'}, headers=env.lapi,
                   json={'resources': ['lapi.dataset.b']})
    q = {'prefix': 'lapi.', 'effective': 'true'}
    assert env.caller.get('/v1/subjects/user/u1/resources', params=q, headers=env.lapi).json()['resources'] == ['lapi.dataset.b']
    assert env.caller.delete('/v1/resources/lapi.dataset.b/grants/group/Finance/Audit', headers=env.lapi).json() == {'changed': True}


def test_database_outage_is_503_on_both_apis(env):
    seen(env, 'u1')
    with env.store.engine.begin() as c:
        c.exec_driver_sql('DROP TABLE idn_grant_tbl')
        c.exec_driver_sql('DROP TABLE idn_account_tbl')
    fresh = env.keys.token('u2', roles=['lapi-user'])
    assert env.user.get('/v1/principal', headers=env.as_user(fresh)).status_code == 503
    assert env.caller.get('/v1/subjects/user/u1/resources', params={'prefix': 'lapi.'}, headers=env.lapi).status_code == 503
