"""Immutable sources, candidate snapshots and atomic report publication."""
import hashlib,json,os,subprocess,uuid
from dataclasses import asdict
from pathlib import Path
from decimal import Decimal
from datetime import datetime,timezone
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.conninfo import conninfo_to_dict
from .config import ROOT,Settings
from .extract import extract,ExtractionError,REQUIRED,NUMBERS,validate_month
from .warehouse import connect,guard,query

STAGES=('extract','validate','standardize','load','transform','quality','reconcile','publish')

def _json(v):return json.dumps(v,default=str)

def preview(files,period,site,settings=None,manual_types=None,site_confirmed=False):
    s=settings or Settings.load();validate_month(period);bid=str(uuid.uuid4());manual_types=manual_types or {}
    with connect(s) as c:
        guard(c,s)
        sites=c.execute('SELECT * FROM ops.sites').fetchall();selected=next((x for x in sites if x['site']==site),None)
        if not selected:raise ValueError('Create or select a known site first')
        head=c.execute('SELECT snapshot_id FROM ops.current_snapshots WHERE period=%s AND site=%s',(period,site)).fetchone()
        c.execute('INSERT INTO ops.batches(id,period,site,status,base_snapshot) VALUES(%s,%s,%s,\'draft\',%s)',(bid,period,site,head['snapshot_id'] if head else None))
        seen=set()
        for path in files:
            path=Path(path);fid=str(uuid.uuid4());raw=path.read_bytes();sha=hashlib.sha256(raw).hexdigest()
            if sha in seen:continue
            seen.add(sha);suffix=path.suffix.lower();target=s.data_dir/'raw'/bid/(fid+suffix);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
            error=None;payload=None;state='valid'
            try:
                out=extract(target,manual_types.get(path.name) or _csv_kind(path))
                if out.periods!={period}:raise ExtractionError('Document period does not match the selected month')
                if s.mode=='demo' and out.provenance!='SYNTHETIC':raise ExtractionError('Demo accepts only explicitly synthetic records')
                if s.mode=='internal' and out.provenance=='SYNTHETIC':raise ExtractionError('Synthetic records belong in the demo environment')
                if any(r['data'].get('client') and r['data']['client']!=selected['client'] for r in out.rows):raise ExtractionError('Document client does not match the selected site client')
                if out.sites and out.sites!={site}:raise ExtractionError('Document site does not match the selected site; split multi-site files first')
                identified={x['site'] for x in sites if any(a.casefold() in out.evidence.casefold() for a in x['aliases'] if a)}
                if identified and identified!={site}:raise ExtractionError('Document site labels conflict with selected site')
                if not out.sites and not identified and not site_confirmed:raise ExtractionError('Site is not printed or not recognized. Review the document and explicitly confirm the site.')
                payload=asdict(out);payload['periods']=sorted(out.periods);payload['sites']=sorted(out.sites);payload.pop('evidence',None)
                payload['site_confirmation']=bool(site_confirmed and not out.sites and not identified)
                if head:
                    old=c.execute('SELECT 1 FROM ops.ingestion_files f WHERE f.sha256=%s AND (f.id IN (SELECT r.file_id FROM ops.snapshot_records sr JOIN raw.records r ON r.id=sr.record_id WHERE sr.snapshot_id=%s) OR f.id IN (SELECT file_id FROM ops.snapshot_registers WHERE snapshot_id=%s)) LIMIT 1',(sha,head['snapshot_id'],head['snapshot_id'])).fetchone()
                    if old:state='duplicate'
            except Exception as exc:
                state='rejected';error=f'{type(exc).__name__}: {str(exc)[:400]}'
            c.execute('INSERT INTO ops.ingestion_files VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(fid,bid,sha,path.name,str(target),state,_json(payload) if payload else None,error))
            if error:c.execute('INSERT INTO ops.validation_errors(batch_id,severity,code,detail) VALUES(%s,\'error\',\'REJECTED_FILE\',%s)',(bid,path.name+': '+error))
        if head:c.execute('INSERT INTO ops.validation_errors(batch_id,severity,code,detail) VALUES(%s,\'review\',\'REVISION\',\'Existing monthly snapshot will remain available; changed registers require explicit review.\')',(bid,))
    return bid

def _csv_kind(path):
    from .extract import SHEET_MAP
    return SHEET_MAP.get(path.stem) or ('registers' if path.stem=='Register_Status' else None)

def approve(bid,reviewer,note,aliases=None,settings=None):
    s=settings or Settings.load()
    if not reviewer.strip() or not note.strip():raise ValueError('Reviewer and review note are required')
    with connect(s) as c:
        guard(c,s);b=c.execute('SELECT * FROM ops.batches WHERE id=%s FOR UPDATE',(bid,)).fetchone()
        if not b or b['status']!='draft':raise ValueError('Only draft batches can be approved')
        c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(b['period']+'|'+b['site'],))
        if c.execute("SELECT id FROM ops.batches WHERE period=%s AND site=%s AND status IN ('approved','running') AND id<>%s",(b['period'],b['site'],bid)).fetchone():raise ValueError('Another approved batch for this month and site is active. Finish or recover it first.')
        if aliases:c.execute("UPDATE ops.ingestion_files SET state='valid' WHERE batch_id=%s AND state='duplicate'",(bid,))
        valid=c.execute('SELECT count(*) AS n FROM ops.ingestion_files WHERE batch_id=%s AND state=\'valid\'',(bid,)).fetchone()['n']
        if not valid:
            duplicate=c.execute('SELECT count(*) AS n FROM ops.ingestion_files WHERE batch_id=%s AND state=\'duplicate\'',(bid,)).fetchone()['n']
            if not duplicate:raise ValueError('No valid files to process')
            c.execute('UPDATE ops.batches SET status=\'noop\',stage=\'duplicate\',reviewer=%s,review_note=%s WHERE id=%s',(reviewer,note,bid));return
        c.execute('UPDATE ops.batches SET status=\'approved\',stage=\'approved\',reviewer=%s,review_note=%s,aliases=%s,approved_at=now(),updated_at=now() WHERE id=%s',(reviewer,note,_json(aliases or {}),bid))

def discover(settings=None):
    s=settings or Settings.load()
    with connect(s) as c:
        guard(c,s)
        b=c.execute("SELECT id FROM ops.batches WHERE status='approved' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not b:return []
        c.execute("UPDATE ops.batches SET status='running',updated_at=now() WHERE id=%s",(b['id'],))
        return [str(b['id'])]

def restart(bid,settings=None):
    s=settings or Settings.load()
    with connect(s) as c:
        guard(c,s);b=c.execute('SELECT * FROM ops.batches WHERE id=%s FOR UPDATE',(bid,)).fetchone()
        if b['status'] not in ('failed','running'):raise ValueError('Only failed or interrupted batches can restart')
        if not c.execute('SELECT pg_try_advisory_xact_lock(hashtextextended(%s,1))',(str(bid),)).fetchone()['pg_try_advisory_xact_lock']:raise ValueError('A processing task is still running')
        c.execute("UPDATE ops.batches SET status='approved',error=NULL,updated_at=now() WHERE id=%s",(bid,))

def _prepared(c,b):
    files=c.execute("SELECT * FROM ops.ingestion_files WHERE batch_id=%s AND state='valid' ORDER BY filename,id",(b['id'],)).fetchall()
    rows=[];registers={};counts={}
    for f in files:
        for k,state in f['payload']['registers'].items():
            if k in registers and k!='payslips':raise ValueError(f'More than one replacement document for {k}. Choose PDF, Excel or CSV for each register, not all copies.')
            registers[k]=state
        for i,r in enumerate(f['payload']['rows']):
            d=dict(r['data']);code=d.get('employee_code') or None;method='employee code' if code else 'unmatched'
            alias=b['aliases'].get(r['kind']+'|'+(d.get('name') or ''))
            if not code and alias:code=alias;method='reviewed alias'
            key=code or 'UNMATCHED:'+hashlib.sha256((r['kind']+'|'+(d.get('name') or '')+'|'+str(r['page'])+'|'+str(r['row'])).encode()).hexdigest()[:16]
            if r['kind'] in ('attendance','overtime','fines','advances','damage'):key+='|'+str(d.get('date') or '')
            if r['kind']=='leave':key+='|'+str(d.get('from_date') or '')+'|'+str(d.get('leave_type') or '')
            if r['kind']=='billing':key=d['invoice_id']
            pair=(r['kind'],key)
            if pair in counts:raise ValueError(f'Duplicate {r["kind"]} record: {key}. Resolve before loading.')
            counts[pair]=1
            rid=str(uuid.uuid5(uuid.UUID(str(f['id'])),str(i)))
            rows.append({'id':rid,'file_id':str(f['id']),'kind':r['kind'],'record_key':key,'employee_code':code,'name':d.get('name'),'designation':d.get('designation'),'data':d,'page':r['page'],'source_row':r['row'],'match_method':method})
    return rows,registers

def stage(bid,name,settings=None):
    if name not in STAGES:raise ValueError('Unknown stage')
    s=settings or Settings.load()
    lock=connect(s);lock.autocommit=True
    try:
        guard(lock,s)
        if not lock.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,1))',(str(bid),)).fetchone()['pg_try_advisory_lock']:raise ValueError('Batch is being processed elsewhere')
        b=lock.execute('SELECT * FROM ops.batches WHERE id=%s',(bid,)).fetchone()
        if not b or b['status'] not in ('approved','running','failed'): 
            if b and b['status'] in ('published','noop'):return str(bid)
            raise ValueError('Batch has not been approved')
        completed=lock.execute("SELECT stage FROM ops.pipeline_runs WHERE batch_id=%s AND state='success'",(bid,)).fetchall()
        done={r['stage'] for r in completed}
        if name in done:return str(bid)
        if set(STAGES[:STAGES.index(name)])-done:raise ValueError('Earlier pipeline stages have not completed')
        lock.execute("UPDATE ops.batches SET status='running',stage=%s,error=NULL,updated_at=now() WHERE id=%s",(name,bid))
        lock.execute("INSERT INTO ops.pipeline_runs(batch_id,stage,state) VALUES(%s,%s,'started')",(bid,name))
        _perform(name,b,s)
        with connect(s) as c:
            c.execute("INSERT INTO ops.pipeline_runs(batch_id,stage,state) VALUES(%s,%s,'success')",(bid,name))
            c.execute('UPDATE ops.batches SET updated_at=now() WHERE id=%s',(bid,))
        return str(bid)
    except Exception as exc:
        if 'b' in locals() and b and b['status'] in ('approved','running','failed'):
            lock.execute("UPDATE ops.batches SET status='failed',error=%s,updated_at=now() WHERE id=%s",(str(exc)[:500],bid))
            lock.execute("INSERT INTO ops.pipeline_runs(batch_id,stage,state,detail) VALUES(%s,%s,'failed',%s)",(bid,name,str(exc)[:500]))
        raise
    finally:
        lock.close()

def _perform(name,b,s):
    bid=str(b['id'])
    if name=='extract':
        with connect(s) as c:
            for f in c.execute("SELECT * FROM ops.ingestion_files WHERE batch_id=%s AND state='valid'",(bid,)).fetchall():
                path=Path(f['archive_path'])
                if hashlib.sha256(path.read_bytes()).hexdigest()!=f['sha256']:raise ValueError('Archived source checksum changed')
                # Extraction already ran on these archived bytes for the approved preview.
                if not f['payload']:raise ValueError('Missing extraction preview')
    elif name=='validate':
        with connect(s) as c:
            rows,regs=_prepared(c,b)
            for r in rows:
                if r['kind'] in ('wages','payslips'):
                    for field in ('earned_days','basic','hra','deductions','net'):
                        if r['data'].get(field) is None:raise ValueError(f'{r["kind"]} requires {field}')
            known={r['employee_code'] for r in rows if r['kind']=='employees'}
            if b['base_snapshot']:
                known|={r['employee_code'] for r in c.execute("SELECT r.employee_code FROM raw.records r JOIN ops.snapshot_records m ON r.id=m.record_id WHERE m.snapshot_id=%s AND r.kind='employees'",(b['base_snapshot'],))}
            if set(b['aliases'].values())-known:raise ValueError('Alias points to an unknown employee code')
            for r in rows:
                if not r['employee_code'] and r['kind']!='billing':c.execute("INSERT INTO ops.validation_errors(batch_id,severity,code,detail) VALUES(%s,'review','UNMATCHED_ID',%s)",(bid,f'{r["kind"]}: page {r["page"]}, row {r["source_row"]} requires identity review'))
    elif name=='standardize':
        with connect(s) as c:rows,regs=_prepared(c,b)
        destination=s.data_dir/'parquet'/bid;destination.mkdir(parents=True,exist_ok=True)
        for kind in regs:
            items=[]
            for r in rows:
                if r['kind']!=kind:continue
                item={k:v for k,v in r.items() if k!='data'}
                item['source_json']=_json(r['data'])
                item.update({k:(Decimal(r['data'][k]) if r['data'].get(k) is not None else None) for k in NUMBERS})
                items.append(item)
            if items:
                schema=pa.schema([(k,pa.decimal128(18,6) if k in NUMBERS else pa.int64() if k in ('page','source_row') else pa.string()) for k in items[0]])
                pq.write_table(pa.Table.from_pylist(items,schema=schema),destination/(kind+'.parquet'))
        (destination/'registers.json').write_text(_json(regs))
    elif name=='load':
        with connect(s) as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(b['period']+'|'+b['site'],))
            head=c.execute('SELECT snapshot_id FROM ops.current_snapshots WHERE period=%s AND site=%s',(b['period'],b['site'])).fetchone()
            if (head['snapshot_id'] if head else None)!=b['base_snapshot']:raise ValueError('A newer monthly version was published. Create a new reviewed upload.')
            rows,regs=_prepared(c,b)
            c.execute('INSERT INTO ops.snapshots(id,period,site,money_tolerance,days_tolerance) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',(bid,b['period'],b['site'],s.money_tolerance,s.days_tolerance))
            c.execute('DELETE FROM ops.snapshot_records WHERE snapshot_id=%s',(bid,));c.execute('DELETE FROM ops.snapshot_registers WHERE snapshot_id=%s',(bid,))
            if b['base_snapshot']:
                replace=[k for k in regs if k!='payslips'];keys=[r['record_key'] for r in rows if r['kind']=='payslips']
                c.execute("INSERT INTO ops.snapshot_records SELECT %s,m.record_id FROM ops.snapshot_records m JOIN raw.records r ON r.id=m.record_id WHERE m.snapshot_id=%s AND NOT(r.kind=ANY(%s)) AND NOT(r.kind='payslips' AND r.record_key=ANY(%s))",(bid,b['base_snapshot'],replace,keys))
                c.execute('INSERT INTO ops.snapshot_registers SELECT %s,kind,state,file_id FROM ops.snapshot_registers WHERE snapshot_id=%s AND NOT(kind=ANY(%s))',(bid,b['base_snapshot'],list(regs)))
            for r in rows:
                c.execute('INSERT INTO raw.records VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',(r['id'],r['file_id'],r['kind'],r['record_key'],r['employee_code'],r['name'],r['designation'],_json(r['data']),r['page'],r['source_row'],r['match_method']))
                c.execute('INSERT INTO ops.snapshot_records VALUES(%s,%s) ON CONFLICT DO NOTHING',(bid,r['id']))
            for kind,state in regs.items():
                f=c.execute("SELECT id FROM ops.ingestion_files WHERE batch_id=%s AND state='valid' AND payload->'registers' ? %s ORDER BY filename LIMIT 1",(bid,kind)).fetchone()
                c.execute('INSERT INTO ops.snapshot_registers VALUES(%s,%s,%s,%s)',(bid,kind,state,f['id']))
            if os.getenv('TEST_FAIL_AFTER_LOAD')=='1':raise RuntimeError('Injected transactional load failure')
    elif name in ('transform','quality'):
        run_dbt('run' if name=='transform' else 'test',bid,s)
    elif name=='reconcile':
        with connect(s) as c:
            c.execute('DELETE FROM ops.reconciliation_exceptions WHERE snapshot_id=%s',(bid,))
            c.execute("INSERT INTO ops.reconciliation_exceptions(snapshot_id,exception_key,check_name,employee_code,designation,difference,detail) SELECT snapshot_id,md5(check_name||'|'||coalesce(employee_code,'')||'|'||detail),check_name,employee_code,designation,difference,detail FROM mart.reconciliation WHERE snapshot_id=%s",(bid,))
        from .reports import export_snapshot
        export_snapshot(bid,s)
    elif name=='publish':
        with connect(s) as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(b['period']+'|'+b['site'],))
            head=c.execute('SELECT snapshot_id FROM ops.current_snapshots WHERE period=%s AND site=%s',(b['period'],b['site'])).fetchone()
            if head and str(head['snapshot_id'])==bid:
                c.execute("UPDATE ops.batches SET status='published',stage='complete',error=NULL WHERE id=%s",(bid,));return
            if (head['snapshot_id'] if head else None)!=b['base_snapshot']:raise ValueError('Monthly version changed before publication')
            c.execute('INSERT INTO ops.current_snapshots VALUES(%s,%s,%s) ON CONFLICT(period,site) DO UPDATE SET snapshot_id=excluded.snapshot_id',(b['period'],b['site'],bid))
            c.execute('UPDATE ops.snapshots SET published_at=now() WHERE id=%s',(bid,))
            c.execute("UPDATE ops.batches SET status='published',stage='complete',error=NULL WHERE id=%s",(bid,))

def run_dbt(command,bid,s):
    parts=conninfo_to_dict(s.dsn);env=os.environ.copy()
    for k,v in {'PGHOST':parts.get('host','localhost'),'PGPORT':parts.get('port','5432'),'PGDATABASE':parts.get('dbname'),'PGUSER':parts.get('user','postgres'),'PGPASSWORD':parts.get('password','')}.items():env[k]=v or ''
    env['DBT_SEND_ANONYMOUS_USAGE_STATS']='false'
    log=s.data_dir/'logs'/bid;log.mkdir(parents=True,exist_ok=True)
    args=['dbt',command,'--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(ROOT/'dbt'),'--target-path',str(log/'target'),'--log-path',str(log/'dbt_logs'),'--vars',_json({'snapshot_id':bid})]
    result=subprocess.run(args,env=env,capture_output=True,text=True,timeout=240)
    (log/(command+'.log')).write_text(result.stdout+'\n'+result.stderr)
    if result.returncode:raise RuntimeError(f'dbt {command} failed. See the local processing log for this batch.')

def run_batch(bid,settings=None):
    for name in STAGES:stage(bid,name,settings)
    return str(bid)
