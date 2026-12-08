"""Local household profiles. Profile selection is not authentication."""
from contextvars import ContextVar
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import uuid
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

CURRENT = ContextVar('closet_profile', default=None)
PLANS = {
    'personal': {'name': 'Personal', 'price_usd': 2.99, 'profiles': 1},
    'plus': {'name': 'Plus', 'price_usd': 4.99, 'profiles': 1},
    'family': {'name': 'Family', 'price_usd': 6.99, 'profiles': 3},
}
class ProfileInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=40)
    style: str = Field(default='', max_length=120)
    clothing: Literal['any', 'menswear', 'womenswear'] = 'any'
    sizes: str = Field(default='', max_length=80)
    budget_usd: int | None = Field(default=None, ge=1, le=10000)

class PlanInput(BaseModel):
    plan: Literal['personal', 'plus', 'family']

def profile_id():
    return (CURRENT.get() or {}).get('id', 'default')

def wardrobe_db(fallback):
    return Path((CURRENT.get() or {}).get('db', fallback))

def preferences():
    return (CURRENT.get() or {}).get('preferences', {})

class ProfileStore:
    def __init__(self, default_db):
        self.default_db = Path(default_db)
        self.path = self.default_db.parent / 'account.sqlite3'
    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute('CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY CHECK(id=1), plan TEXT NOT NULL)')
                db.execute('CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, name TEXT NOT NULL, preferences TEXT NOT NULL)')
                db.execute("INSERT OR IGNORE INTO account VALUES(1,'family')")
                # Preserve existing demo accounts when retiring the Free tier.
                db.execute("UPDATE account SET plan='personal' WHERE plan='free'")
                db.execute("INSERT OR IGNORE INTO profiles VALUES('default','My profile','{}')")
                db.commit()
                yield db
        finally:
            db.close()
    def path_for(self, pid):
        return self.default_db if pid == 'default' else self.default_db.parent / 'profiles' / pid / 'wardrobe.sqlite3'
    def get(self, pid):
        with self.connect() as db:
            row = db.execute('SELECT * FROM profiles WHERE id=?', (pid,)).fetchone()
        if not row:
            raise HTTPException(404, 'This profile was not found. Refresh and choose a profile.')
        return dict(id=row['id'], name=row['name'], preferences=json.loads(row['preferences']), db=str(self.path_for(pid)))
    def account(self):
        with self.connect() as db:
            plan = db.execute('SELECT plan FROM account WHERE id=1').fetchone()[0]
            rows = db.execute("SELECT * FROM profiles ORDER BY CASE WHEN id='default' THEN 0 ELSE 1 END, rowid").fetchall()
        return dict(plan=plan, plans=PLANS, demo=True, profiles=[dict(id=r['id'],name=r['name'],preferences=json.loads(r['preferences'])) for r in rows])
    def create(self, body):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            plan = db.execute('SELECT plan FROM account WHERE id=1').fetchone()[0]
            if db.execute('SELECT count(*) FROM profiles').fetchone()[0] >= PLANS[plan]['profiles']:
                raise HTTPException(409, 'This plan has reached its profile limit.')
            pid = uuid.uuid4().hex
            db.execute('INSERT INTO profiles VALUES(?,?,?)', (pid,body.name,json.dumps(body.model_dump(exclude={'name'}))))
        return self.get(pid)
    def edit(self, pid, body):
        with self.connect() as db:
            result = db.execute('UPDATE profiles SET name=?,preferences=? WHERE id=?', (body.name,json.dumps(body.model_dump(exclude={'name'})),pid))
            if not result.rowcount: raise HTTPException(404, 'Profile not found.')
        return self.get(pid)
    def set_plan(self, plan):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM profiles').fetchone()[0] > PLANS[plan]['profiles']:
                raise HTTPException(409, 'This plan cannot hold your existing profiles. Keep Family to preserve them.')
            db.execute('UPDATE account SET plan=? WHERE id=1', (plan,))
        return self.account()
