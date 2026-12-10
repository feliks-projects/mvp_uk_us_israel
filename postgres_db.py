"""PostgreSQL compatibility layer for the existing SQL repository."""
import re, threading, time
from collections import defaultdict
LOCK_ID = 732840219
class Row(dict):
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)

def row_factory(cursor):
    names = [c.name for c in cursor.description] if cursor.description else []
    return lambda values: Row(zip(names, values))

class Cursor:
    def __init__(self, cursor, lastrowid=None):
        self.cursor, self.lastrowid = cursor, lastrowid
    def fetchone(self): return self.cursor.fetchone()
    def __iter__(self): return iter(self.cursor)

class Connection:
    def __init__(self, raw, url=None): self.raw = raw; self.url = url; self.closed = False; self.query_ms = 0.0; self.query_count = 0
    def execute(self, query, params=()):
        # All SQL is authored in the application, never supplied by a user.
        query = re.sub(r'\bend\b', '"end"', query)
        query = query.replace('substr(body,-?)', 'right(body,?)').replace('?', '%s')
        insert = bool(re.match(r'INSERT INTO (accounts|customers|appointments)\(', query, re.I))
        if insert: query += ' RETURNING id'
        t0=time.perf_counter()
        try:
            cur = self.raw.execute(query, tuple(params))
            return Cursor(cur, cur.fetchone()['id'] if insert else None)
        finally:
            self.query_ms += (time.perf_counter()-t0)*1000
            self.query_count += 1
    def commit(self): self.raw.commit()
    def rollback(self): self.raw.rollback()
    def close(self):
        if self.closed: return
        self.closed = True
        try:
            self.raw.rollback()
            if self.raw.closed or not self.url: self.raw.close(); return
            with _pool_lock:
                if len(_pool[self.url]) < 4:
                    _pool[self.url].append((time.monotonic(), self.raw)); return
        except Exception: pass
        self.raw.close()

_pool = defaultdict(list)
_pool_lock = threading.Lock()

def connect(url):
    import psycopg
    while True:
        with _pool_lock:
            item = _pool[url].pop() if _pool[url] else None
        if item is None: break
        ts, raw = item
        if raw.closed or time.monotonic()-ts > 60:
            raw.close(); continue
        # Recently used connections avoid an extra network round trip.
        try:
            if time.monotonic()-ts > 10:
                raw.execute('SELECT 1'); raw.rollback()
            return Connection(raw, url)
        except psycopg.Error: raw.close()
    return Connection(psycopg.connect(url, row_factory=row_factory, connect_timeout=8, prepare_threshold=None), url)

def lock(c):
    # Transaction-scoped lock shared by all Vercel instances; intentionally serializes MVP writes.
    c.raw.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK_ID,))

def migrate(c, root):
    paths=sorted((root / 'migrations_pg').glob('*.sql'))
    # Normal cold starts only read migration metadata; lock only for pending migrations.
    if c.raw.execute("SELECT to_regclass('migrations') AS table_name").fetchone()['table_name'] is not None:
        applied={r['version'] for r in c.execute('SELECT version FROM migrations')}
        if all(path.name in applied for path in paths): return
    lock(c)
    c.raw.execute('CREATE TABLE IF NOT EXISTS migrations(version TEXT PRIMARY KEY)')
    for path in paths:
        if not c.execute('SELECT 1 FROM migrations WHERE version=?', (path.name,)).fetchone():
            for statement in path.read_text().split(';'):
                if statement.strip(): c.raw.execute(statement)
            c.execute('INSERT INTO migrations VALUES(?)', (path.name,))
