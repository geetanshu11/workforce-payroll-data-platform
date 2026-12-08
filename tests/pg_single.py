"""Optional no-socket PostgreSQL harness. Does not test psycopg networking or concurrency."""
import json,os,re,select,subprocess,time,uuid
from decimal import Decimal
from pathlib import Path
from jinja2 import Environment
from psycopg import sql

class Backend:
    def __init__(self,binary,data):
        self.proc=subprocess.Popen([str(binary),'--single','-D',str(data),'postgres'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    def run(self,statement):
        token='END_'+uuid.uuid4().hex
        self.proc.stdin.write((statement.replace('\n',' ')+'\n'+f"SELECT '{token}';\n").encode());self.proc.stdin.flush();data=b'';end=time.monotonic()+30
        while ('= "'+token+'"').encode() not in data:
            if time.monotonic()>end:raise TimeoutError('Single-user PostgreSQL timed out')
            if select.select([self.proc.stdout],[],[],1)[0]:
                chunk=os.read(self.proc.stdout.fileno(),1<<20)
                if not chunk:raise RuntimeError(data.decode())
                data+=chunk
        text=data.decode()
        if re.search(r'\b(ERROR|FATAL):',text):raise RuntimeError(text)
        m=re.search(r'result = "(.*?)"\s+\(typeid',text,re.S)
        return json.loads(m[1],parse_float=Decimal) if m else []
    def close(self):
        self.proc.stdin.close();self.proc.wait(timeout=10)

class Connection:
    def __init__(self,backend):self.backend=backend;self.autocommit=False;self.started=False;self.rows=[]
    def execute(self,statement,params=()):
        if not self.autocommit and not self.started:self.backend.run('BEGIN;');self.started=True
        parts=str(statement).split('%s')
        if len(parts)!=len(params)+1:raise ValueError('Placeholder count')
        text=parts[0]
        for v,rest in zip(params,parts[1:]):text+=sql.Literal(v).as_string()+rest
        if text.lstrip().lower().startswith(('select','with')):
            self.rows=self.backend.run("SELECT coalesce(json_agg(q),'[]')::text as result FROM ("+text.rstrip(';')+") q;")
        else:self.backend.run(text);self.rows=[]
        return self
    def fetchone(self):return self.rows[0] if self.rows else None
    def fetchall(self):return self.rows
    def __iter__(self):return iter(self.rows)
    def __enter__(self):return self
    def __exit__(self,typ,value,tb):
        if self.started:self.backend.run('ROLLBACK;' if typ else 'COMMIT;');self.started=False
        return False
    def close(self):
        if self.started:self.backend.run('ROLLBACK;');self.started=False


def render_models(backend,root,command,bid):
    env=Environment();env.globals.update(ref=lambda n:'mart.'+n,config=lambda **kw:'',var=lambda n,default='':bid if n=='snapshot_id' else default)
    if command=='test':
        for p in sorted((root/'dbt/tests').glob('*.sql')):
            text=env.from_string(p.read_text()).render()
            rows=backend.run("SELECT coalesce(json_agg(q),'[]')::text as result FROM ("+text.strip().rstrip(';')+") q;")
            if rows:raise AssertionError(p.name+': '+str(rows))
        return
    order=['stg_records','dim_employee','fact_daily_attendance','fact_monthly_attendance','fact_payroll','fact_payslip','fact_bonus','fact_leave','fact_overtime','fact_advances','fact_fines','fact_damage_deductions','fact_client_billing','monthly_submission_status','payroll_revision_history','executive_summary','reconciliation']
    for name in order:
        source=(root/f'dbt/models/{name}.sql').read_text();rendered=env.from_string(source).render().strip().rstrip(';')
        if "materialized='incremental'" in source:
            backend.run(f'CREATE TABLE IF NOT EXISTS mart.{name} AS '+rendered+' LIMIT 0;')
            backend.run(f"DELETE FROM mart.{name} WHERE snapshot_id='{bid}'::uuid;")
            backend.run(f'INSERT INTO mart.{name} '+rendered+';')
            macro=(root/'dbt/macros/fact_constraints.sql').read_text()+'{{ fact_constraints() }}'
            backend.run(env.from_string(macro).render(this='mart.'+name))
                    
        else:backend.run(f'CREATE OR REPLACE VIEW mart.{name} AS '+rendered+';')
