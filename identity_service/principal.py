"""Turn verified token claims into the principal every app receives (same shape as NexNura's identity-service)."""


def roles_of(claims):
    roles = set((claims.get('realm_access') or {}).get('roles') or [])
    for access in (claims.get('resource_access') or {}).values():
        roles.update(access.get('roles') or [])
    return roles


def groups_of(claims):
    return sorted({str(g).strip('/') for g in claims.get('groups') or [] if str(g).strip('/')})


def build(claims, apps):
    roles = roles_of(claims)
    permissions = set()
    for app in apps:
        permissions |= app.permissions_for(roles)
    username = str(claims.get('preferred_username') or claims['sub'])
    return {
        'issuer': claims['iss'],
        'account': {
            'kind': 'service' if username.startswith('service-account-') else 'user',
            'id': claims['sub'],
            'username': username,
            'first_name': claims.get('given_name') or '',
            'last_name': claims.get('family_name') or '',
            'name': claims.get('name') or '',
            'email': claims.get('email') or '',
            'email_verified': bool(claims.get('email_verified')),
            'is_active': True,
            'issuer': claims['iss'],
        },
        'permissions': sorted(permissions),
        'groups': groups_of(claims),
        'second_factor': bool(set(claims.get('amr') or []) & {'otp', 'mfa', 'hwk', 'swk', 'sms', 'webauthn'}),
    }
