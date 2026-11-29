import pytest

from identity_service import apps


def test_the_shipped_registry_loads():
    loaded = apps.load('apps.yaml')
    assert [a.name for a in loaded] == ['lapi']
    assert loaded[0].permissions_for({'lapi-administrator', 'lapi-auditor'}) == {'use_lapi', 'manage_lapi'}


def test_prefixes_must_not_overlap_and_must_end_with_a_dot():
    base = {'client_ids': ['x'], 'caller_secret_env': 'X', 'permissions': {}}
    with pytest.raises(ValueError):
        apps.parse({'apps': {'a': {**base, 'resource_prefix': 'a'}}})
    with pytest.raises(ValueError):
        apps.parse({'apps': {'a': {**base, 'resource_prefix': 'a.'}, 'b': {**base, 'resource_prefix': 'a.b.'}}})
