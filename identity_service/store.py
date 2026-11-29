"""The service's own tables: accounts seen, group membership, resource grants, preferences and the grant change log.

Grants are the record. Levels rank viewer < editor < owner; a subject holds at most one level per resource, and a
higher level includes the lower ones. Group grants reach the group's members (membership comes from the Keycloak
groups claim each time a person's token is checked).
"""
import json
import time

from sqlalchemy import (Column, Float, Integer, String, Text, create_engine, delete, select, text)
from sqlalchemy.orm import DeclarativeBase, sessionmaker

LEVELS = {'viewer': 1, 'editor': 2, 'owner': 3}
SUBJECT_KINDS = ('user', 'group')


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = 'idn_account_tbl'
    id = Column(String(64), primary_key=True)           # Keycloak subject
    issuer = Column(String(300), nullable=False)
    username = Column(String(120), nullable=False)
    display_name = Column(String(240), nullable=False, default='')
    email = Column(String(320), nullable=False, default='')
    kind = Column(String(16), nullable=False, default='user')
    created_at = Column(Float, nullable=False)
    last_seen_at = Column(Float, nullable=False)


class GroupMember(Base):
    __tablename__ = 'idn_group_member_tbl'
    group_id = Column(String(255), primary_key=True)    # Keycloak group path without the leading slash
    account_id = Column(String(64), primary_key=True)


class Grant(Base):
    __tablename__ = 'idn_grant_tbl'
    resource = Column(String(255), primary_key=True)    # e.g. lapi.dataset.<id>
    subject_kind = Column(String(16), primary_key=True)
    subject_id = Column(String(255), primary_key=True)
    relation = Column(String(16), nullable=False)
    created_at = Column(Float, nullable=False)
    created_by = Column(String(255), nullable=False, default='')


class GrantChange(Base):
    __tablename__ = 'idn_grant_change_tbl'
    id = Column(Integer, primary_key=True, autoincrement=True)
    at = Column(Float, nullable=False)
    app = Column(String(64), nullable=False)
    actor = Column(String(255), nullable=False, default='')
    action = Column(String(16), nullable=False)         # set, remove
    resource = Column(String(255), nullable=False)
    relation = Column(String(16), nullable=False, default='')
    subject_kind = Column(String(16), nullable=False)
    subject_id = Column(String(255), nullable=False)


class Preference(Base):
    __tablename__ = 'idn_preference_tbl'
    account_id = Column(String(64), primary_key=True)
    data = Column(Text, nullable=False, default='{}')
    updated_at = Column(Float, nullable=False)


class UnknownSubject(LookupError):
    pass


class Store:
    def __init__(self, database_url):
        kwargs = {'connect_args': {'check_same_thread': False}} if database_url.startswith('sqlite') else {'pool_pre_ping': True}
        self.engine = create_engine(database_url, **kwargs)
        self.Session = sessionmaker(self.engine, expire_on_commit=False)

    def create_tables(self):
        Base.metadata.create_all(self.engine)

    def ping(self):
        with self.engine.connect() as c:
            c.execute(text('select 1') if self.engine.dialect.name != 'oracle' else text('select 1 from dual'))

    # ----------------------------------------------------------------- accounts
    def record(self, principal, now=None):
        """Upsert the account and make its group membership match the token."""
        now = now or time.time()
        a = principal['account']
        name = (a['first_name'] + ' ' + a['last_name']).strip() or a.get('name') or a['username']
        with self.Session.begin() as s:
            row = s.get(Account, a['id'])
            if row is None:
                s.add(Account(id=a['id'], issuer=principal['issuer'], username=a['username'][:120], display_name=name[:240],
                              email=a['email'][:320], kind=a['kind'], created_at=now, last_seen_at=now))
            else:
                row.username, row.display_name, row.email, row.kind = a['username'][:120], name[:240], a['email'][:320], a['kind']
                row.last_seen_at = now
            held = set(s.scalars(select(GroupMember.group_id).where(GroupMember.account_id == a['id'])))
            wanted = set(principal.get('groups') or [])
            for g in held - wanted:
                s.execute(delete(GroupMember).where(GroupMember.account_id == a['id'], GroupMember.group_id == g))
            for g in wanted - held:
                s.add(GroupMember(group_id=g, account_id=a['id']))

    def accounts(self):
        with self.Session() as s:
            return [{'id': r.id, 'username': r.username, 'name': r.display_name, 'email': r.email, 'kind': r.kind,
                     'last_seen_at': r.last_seen_at} for r in s.scalars(select(Account).order_by(Account.username))]

    def _require_subject(self, s, kind, subject_id):
        if kind not in SUBJECT_KINDS:
            raise ValueError('subject kind must be user or group')
        if kind == 'user' and s.get(Account, subject_id) is None:
            raise UnknownSubject(subject_id)

    # ----------------------------------------------------------------- grants
    def direct(self, kind, subject_id, prefix):
        with self.Session() as s:
            rows = s.scalars(select(Grant).where(Grant.subject_kind == kind, Grant.subject_id == subject_id,
                                                 Grant.resource.startswith(prefix, autoescape=True)).order_by(Grant.resource))
            return [{'resource': g.resource, 'relation': g.relation} for g in rows]

    def effective(self, user_id, prefix):
        """resource -> the highest level the user holds directly or through any of their groups."""
        with self.Session() as s:
            groups = list(s.scalars(select(GroupMember.group_id).where(GroupMember.account_id == user_id)))
            rows = list(s.scalars(select(Grant).where(Grant.resource.startswith(prefix, autoescape=True), (
                (Grant.subject_kind == 'user') & (Grant.subject_id == user_id)) | (
                (Grant.subject_kind == 'group') & Grant.subject_id.in_(groups or ['\x00'])))))
        best = {}
        for g in rows:
            if LEVELS[g.relation] > LEVELS.get(best.get(g.resource), 0):
                best[g.resource] = g.relation
        return best

    def subjects(self, resource):
        with self.Session() as s:
            rows = s.scalars(select(Grant).where(Grant.resource == resource).order_by(Grant.subject_kind, Grant.subject_id))
            return [{'kind': g.subject_kind, 'id': g.subject_id, 'relation': g.relation} for g in rows]

    def _log(self, s, app, actor, action, resource, relation, kind, subject_id):
        s.add(GrantChange(at=time.time(), app=app, actor=actor or '', action=action, resource=resource,
                          relation=relation or '', subject_kind=kind, subject_id=subject_id))

    def set_grant(self, resource, relation, kind, subject_id, app, actor=''):
        if relation not in LEVELS:
            raise ValueError('relation must be viewer, editor or owner')
        with self.Session.begin() as s:
            self._require_subject(s, kind, subject_id)
            row = s.get(Grant, (resource, kind, subject_id))
            if row is None:
                s.add(Grant(resource=resource, subject_kind=kind, subject_id=subject_id, relation=relation,
                            created_at=time.time(), created_by=actor or ''))
            elif row.relation == relation:
                return False
            else:
                row.relation = relation
            self._log(s, app, actor, 'set', resource, relation, kind, subject_id)
            return True

    def remove_grant(self, resource, kind, subject_id, app, actor=''):
        with self.Session.begin() as s:
            row = s.get(Grant, (resource, kind, subject_id))
            if row is None:
                return False
            s.delete(row)
            self._log(s, app, actor, 'remove', resource, '', kind, subject_id)
            return True

    def replace(self, kind, subject_id, prefix, wanted, app, actor=''):
        """Make the subject's grants under prefix exactly `wanted` (resource -> relation)."""
        for relation in wanted.values():
            if relation not in LEVELS:
                raise ValueError('relation must be viewer, editor or owner')
        with self.Session.begin() as s:
            self._require_subject(s, kind, subject_id)
            held = {g.resource: g for g in s.scalars(select(Grant).where(
                Grant.subject_kind == kind, Grant.subject_id == subject_id, Grant.resource.startswith(prefix, autoescape=True)))}
            for resource, g in held.items():
                if resource not in wanted:
                    s.delete(g)
                    self._log(s, app, actor, 'remove', resource, '', kind, subject_id)
                elif g.relation != wanted[resource]:
                    g.relation = wanted[resource]
                    self._log(s, app, actor, 'set', resource, g.relation, kind, subject_id)
            for resource, relation in wanted.items():
                if resource not in held:
                    s.add(Grant(resource=resource, subject_kind=kind, subject_id=subject_id, relation=relation,
                                created_at=time.time(), created_by=actor or ''))
                    self._log(s, app, actor, 'set', resource, relation, kind, subject_id)

    def changes(self, prefix, limit=200):
        with self.Session() as s:
            rows = s.scalars(select(GrantChange).where(GrantChange.resource.startswith(prefix, autoescape=True))
                             .order_by(GrantChange.id.desc()).limit(limit))
            return [{'at': c.at, 'app': c.app, 'actor': c.actor, 'action': c.action, 'resource': c.resource,
                     'relation': c.relation, 'subject_kind': c.subject_kind, 'subject_id': c.subject_id} for c in rows]

    # ----------------------------------------------------------------- preferences
    def preferences(self, account_id):
        with self.Session() as s:
            row = s.get(Preference, account_id)
            return json.loads(row.data) if row else {}

    def set_preferences(self, account_id, data):
        with self.Session.begin() as s:
            row = s.get(Preference, account_id)
            body = json.dumps(data, separators=(',', ':'))
            if row is None:
                s.add(Preference(account_id=account_id, data=body, updated_at=time.time()))
            else:
                row.data, row.updated_at = body, time.time()
