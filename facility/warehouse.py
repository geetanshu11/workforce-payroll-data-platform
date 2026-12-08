import json
import psycopg
from psycopg.rows import dict_row
from .config import ROOT,Settings

def connect(settings=None):
    s=settings or Settings.load()
    conn=psycopg.connect(s.dsn,row_factory=dict_row)
    return conn

def init(settings=None):
    s=settings or Settings.load()
    with connect(s) as c:
        c.execute((ROOT/'sql/schema.sql').read_text())
        c.execute('INSERT INTO ops.environment(mode) VALUES(%s) ON CONFLICT DO NOTHING',(s.mode,))
        mode=c.execute('SELECT mode FROM ops.environment').fetchone()['mode']
        if mode!=s.mode:raise ValueError('Database belongs to another environment. Use a separate database.')
        if s.mode=='demo':
            for i in (1,2):
                site=f'SIM-SITE-{i:02d}'
                c.execute('INSERT INTO ops.sites VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING',(site,f'SIM-CLIENT-{i:02d}',f'Simulated facility {i}',json.dumps([site])))
    s.data_dir.mkdir(parents=True,exist_ok=True)
    marker=s.data_dir/'environment.json'
    if marker.exists() and json.loads(marker.read_text())['mode']!=s.mode:raise ValueError('Storage belongs to another environment')
    marker.write_text(json.dumps({'mode':s.mode}))

def guard(c,s):
    marker=s.data_dir/'environment.json'
    if not marker.exists() or json.loads(marker.read_text()).get('mode')!=s.mode:raise ValueError('Storage is not initialized for this environment')
    if c.execute('SELECT mode FROM ops.environment').fetchone()['mode']!=s.mode:raise ValueError('Environment mismatch')

def add_site(site,client,description,aliases,settings=None):
    s=settings or Settings.load()
    if not site.strip() or not client.strip():raise ValueError('Site and client are required')
    with connect(s) as c:
        guard(c,s)
        c.execute('INSERT INTO ops.sites VALUES(%s,%s,%s,%s)',(site,client,description,json.dumps(aliases)))

def query(sql,params=(),settings=None):
    s=settings or Settings.load()
    with connect(s) as c:
        guard(c,s)
        return c.execute(sql,params).fetchall()
