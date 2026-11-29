"""Two HTTP apps from one image.

* the user API (port 8080), reached by apps and, through the sign-in proxy, by browsers: who is calling, entitlements,
  preferences and a read-only directory. Every call carries the person's own Keycloak access token;
* the caller API (port 8081), reached only by app backends on the internal network: resource grants. Every call carries
  the app's caller secret, and an app can only read or change resources under its own prefix.

Run: uvicorn --factory identity_service.main:user_app --port 8080
     uvicorn --factory identity_service.main:caller_app --port 8081
"""
import hashlib
import hmac
import logging
import threading
import time
from dataclasses import dataclass, field

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from . import VERSION, apps as app_registry, config, principal as principal_mod, store as store_mod, tokens

log = logging.getLogger('identity')
CACHE_LIMIT = 5000


@dataclass
class Runtime:
    settings: config.Settings
    apps: list
    verifier: tokens.Verifier
    store: store_mod.Store
    _cache: dict = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @classmethod
    def from_environment(cls):
        settings = config.load()
        apps = app_registry.load(settings.apps_file)
        verifier = tokens.Verifier(settings.issuer, tokens.jwks_resolver(settings.jwks_url),
                                   {c for a in apps for c in a.client_ids}, settings.clock_leeway_seconds)
        store = store_mod.Store(settings.database_url)
        store.create_tables()
        return cls(settings, apps, verifier, store)

    def principal(self, token):
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(digest)
            if hit and hit[0] > now:
                return hit[1]
        claims = self.verifier.verify(token)
        found = principal_mod.build(claims, self.apps)
        self.store.record(found)
        # Never cache past the token's own expiry.
        ttl = min(self.settings.principal_cache_seconds, max(0.0, claims['exp'] - time.time()))
        with self._lock:
            if len(self._cache) >= CACHE_LIMIT:
                for k in [k for k, v in self._cache.items() if v[0] <= now] or list(self._cache)[:CACHE_LIMIT // 2]:
                    self._cache.pop(k, None)
            self._cache[digest] = (now + ttl, found)
        return found

    def app_for_secret(self, secret):
        for app in self.apps:
            expected = app.caller_secret()
            if expected and hmac.compare_digest(expected.encode(), secret.encode()):
                return app
        return None


def bearer(request):
    header = request.headers.get('authorization', '')
    if not header.lower().startswith('bearer ') or not header[7:].strip():
        raise HTTPException(401, 'Sign in required', headers={'WWW-Authenticate': 'Bearer'})
    return header[7:].strip()


def add_health(api, runtime):
    @api.exception_handler(SQLAlchemyError)
    def database_unavailable(request, exc):
        # Refuse rather than guess: without the database there is no answer about who may do what.
        log.error('database error on %s %s: %s', request.method, request.url.path, type(exc).__name__)
        return JSONResponse({'detail': 'Identity service storage is temporarily unavailable'}, status_code=503,
                            headers={'Retry-After': '1'})

    @api.get('/health')
    def health():
        return {'status': 'ok', 'version': VERSION}

    @api.get('/ready')
    def ready():
        try:
            runtime.store.ping()
        except Exception:
            log.exception('database not reachable')
            raise HTTPException(503, 'database not reachable')
        return {'status': 'ready'}


# ===================================================================== user API
def create_user_app(runtime):
    api = FastAPI(title='Maniatramco identity: user API', version=VERSION)
    add_health(api, runtime)

    def caller(request: Request):
        token = bearer(request)
        try:
            return runtime.principal(token)
        except tokens.KeysUnavailable:
            log.exception('Keycloak signing keys unavailable')
            raise HTTPException(503, 'Sign-in is temporarily unavailable', headers={'Retry-After': '1'}) from None
        except tokens.TokenInvalid as exc:
            log.info('token refused: %s', exc)
            raise HTTPException(401, 'Could not validate credentials', headers={'WWW-Authenticate': 'Bearer'}) from None

    @api.get('/v1/principal')
    def get_principal(p=Depends(caller)):
        return p

    @api.get('/v1/me')
    def me(p=Depends(caller)):
        return p

    @api.get('/v1/entitlements')
    def entitlements(p=Depends(caller)):
        held = set(p['permissions'])
        return {'products': [a.name for a in runtime.apps if 'use_' + a.name in held]}

    @api.get('/v1/me/preferences')
    def preferences(p=Depends(caller)):
        return runtime.store.preferences(p['account']['id'])

    @api.put('/v1/me/preferences')
    def put_preferences(body: dict = Body(...), p=Depends(caller)):
        if len(repr(body)) > 32_000:
            raise HTTPException(413, 'Preferences are limited to 32 KB')
        runtime.store.set_preferences(p['account']['id'], body)
        return runtime.store.preferences(p['account']['id'])

    @api.get('/v1/directory/users')
    def directory(p=Depends(caller)):
        held = set(p['permissions'])
        if not any(perm.startswith(('manage_', 'audit_')) for perm in held):
            raise HTTPException(403, 'Only administrators and auditors can list people')
        return {'users': runtime.store.accounts()}

    return api


# ===================================================================== caller API
def create_caller_app(runtime):
    api = FastAPI(title='Maniatramco identity: caller API', version=VERSION)
    add_health(api, runtime)

    def calling_app(request: Request):
        app = runtime.app_for_secret(bearer(request))
        if app is None:
            raise HTTPException(401, 'Unknown caller', headers={'WWW-Authenticate': 'Bearer'})
        return app

    def own(app, value):
        if not value.startswith(app.resource_prefix):
            raise HTTPException(403, f'{app.name} may only use resources under {app.resource_prefix}')
        return value

    def actor(request):
        return request.headers.get('x-maniatramco-actor', '')[:255]

    @api.get('/v1/subjects/{kind}/{subject_id:path}/resources')
    def subject_resources(kind: str, subject_id: str, prefix: str = Query(...), relation: str = 'viewer',
                          effective: bool = False, app=Depends(calling_app)):
        own(app, prefix)
        if relation not in store_mod.LEVELS:
            raise HTTPException(400, 'relation must be viewer, editor or owner')
        if not effective:
            return {'grants': runtime.store.direct(kind, subject_id, prefix)}
        if kind != 'user':
            raise HTTPException(400, 'effective lookups are for users')
        levels = {r: lv for r, lv in runtime.store.effective(subject_id, prefix).items()
                  if store_mod.LEVELS[lv] >= store_mod.LEVELS[relation]}
        return {'resources': sorted(levels), 'levels': levels}

    @api.put('/v1/subjects/{kind}/{subject_id:path}/resources')
    def replace_resources(kind: str, subject_id: str, request: Request, prefix: str = Query(...), relation: str = 'viewer',
                          body: dict = Body(...), app=Depends(calling_app)):
        own(app, prefix)
        wanted = {}
        for r in body.get('resources') or []:
            wanted[own(app, str(r))] = relation
        for g in body.get('grants') or []:
            wanted[own(app, str(g['resource']))] = str(g['relation'])
        if any(not r.startswith(prefix) for r in wanted):
            raise HTTPException(400, 'every resource must start with the prefix')
        try:
            runtime.store.replace(kind, subject_id, prefix, wanted, app.name, actor(request))
        except store_mod.UnknownSubject:
            raise HTTPException(404, 'Unknown account') from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {'grants': runtime.store.direct(kind, subject_id, prefix)}

    @api.put('/v1/resources/{resource}/grants/{relation}/{kind}/{subject_id:path}')
    def put_grant(resource: str, relation: str, kind: str, subject_id: str, request: Request, app=Depends(calling_app)):
        own(app, resource)
        try:
            changed = runtime.store.set_grant(resource, relation, kind, subject_id, app.name, actor(request))
        except store_mod.UnknownSubject:
            raise HTTPException(404, 'Unknown account') from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {'changed': changed}

    @api.delete('/v1/resources/{resource}/grants/{kind}/{subject_id:path}')
    def delete_grant(resource: str, kind: str, subject_id: str, request: Request, app=Depends(calling_app)):
        own(app, resource)
        return {'changed': runtime.store.remove_grant(resource, kind, subject_id, app.name, actor(request))}

    @api.get('/v1/resources/{resource}/subjects')
    def resource_subjects(resource: str, app=Depends(calling_app)):
        own(app, resource)
        return {'subjects': runtime.store.subjects(resource)}

    @api.get('/v1/check')
    def check(resource: str, relation: str, user: str, app=Depends(calling_app)):
        own(app, resource)
        if relation not in store_mod.LEVELS:
            raise HTTPException(400, 'relation must be viewer, editor or owner')
        held = runtime.store.effective(user, resource).get(resource)
        return {'allowed': bool(held) and store_mod.LEVELS[held] >= store_mod.LEVELS[relation], 'relation': held}

    @api.get('/v1/changes')
    def changes(prefix: str = Query(...), limit: int = Query(200, ge=1, le=1000), app=Depends(calling_app)):
        own(app, prefix)
        return {'changes': runtime.store.changes(prefix, limit)}

    return api


_runtime = None


def _shared_runtime():
    global _runtime
    if _runtime is None:
        _runtime = Runtime.from_environment()
    return _runtime


def user_app():
    return create_user_app(_shared_runtime())


def caller_app():
    return create_caller_app(_shared_runtime())
