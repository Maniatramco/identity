"""Token checks. This service is the only place in Maniatramco that decodes a Keycloak token."""
import jwt

ALGORITHMS = ['RS256', 'ES256']


class TokenInvalid(Exception):
    pass


class KeysUnavailable(Exception):
    pass


def jwks_resolver(jwks_url):
    client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)

    def key_for(token):
        try:
            return client.get_signing_key_from_jwt(token).key
        except jwt.PyJWKClientConnectionError as exc:
            raise KeysUnavailable(str(exc)) from exc
        except (jwt.PyJWKClientError, jwt.DecodeError) as exc:
            raise TokenInvalid(str(exc)) from exc
    return key_for


class Verifier:
    """Checks signature, issuer, expiry, token type and that the token was issued to a registered app."""

    def __init__(self, issuer, key_for, allowed_clients, leeway=30):
        self.issuer = issuer
        self.key_for = key_for
        self.allowed_clients = frozenset(allowed_clients)
        self.leeway = leeway

    def verify(self, token):
        key = self.key_for(token)
        try:
            claims = jwt.decode(token, key, algorithms=ALGORITHMS, issuer=self.issuer, leeway=self.leeway,
                                options={'verify_aud': False, 'require': ['exp', 'iat', 'iss', 'sub']})
        except jwt.PyJWTError as exc:
            raise TokenInvalid(str(exc)) from exc
        if claims.get('typ', 'Bearer') != 'Bearer':
            raise TokenInvalid('not an access token')
        if claims.get('azp') not in self.allowed_clients:
            raise TokenInvalid('token was issued to a client that is not registered')
        return claims
