import csv,os,json
from decimal import Decimal
from pathlib import Path
import pytest
from facility.config import ROOT,Settings
from facility.warehouse import init,query
from facility import warehouse
from facility.pipeline import preview,approve,run_batch,restart,stage,STAGES

def submit(s,month='2022-06',site='SIM-SITE-01',files=None,types=None):
    files=files or sorted((ROOT/'demo/monthly'/month/site).glob('*.csv'))
    b=preview(files,month,site,s,types)
    bad=query("SELECT filename,error FROM ops.ingestion_files WHERE batch_id=%s AND state='rejected'",(b,),s)
    assert not bad,bad
    approve(b,'test-reviewer','Checked synthetic fixture',settings=s)
    return b

def test_initial_incremental_duplicate_revision_and_rollback(db_settings,monkeypatch):
    s=db_settings;init(s);june=submit(s);run_batch(june,s)
    assert query('SELECT count(*) AS n FROM mart.reconciliation WHERE snapshot_id=%s',(june,),s)[0]['n']==0
    original=query('SELECT sum(net) AS total FROM mart.fact_payroll WHERE snapshot_id=%s',(june,),s)[0]['total']
    july=submit(s,'2022-07');run_batch(july,s)
    assert query('SELECT count(*) AS n FROM ops.current_snapshots',settings=s)[0]['n']==2
    again=submit(s,'2022-07');assert query('SELECT status FROM ops.batches WHERE id=%s',(again,),s)[0]['status']=='noop'
    correction=ROOT/'demo/scenarios/corrected_june_wages.csv'
    corrected=submit(s,files=[correction],types={correction.name:'wages'})
    monkeypatch.setenv('TEST_FAIL_AFTER_LOAD','1')
    with pytest.raises(RuntimeError,match='Injected'):run_batch(corrected,s)
    assert str(query('SELECT snapshot_id FROM ops.current_snapshots WHERE period=%s',('2022-06',),s)[0]['snapshot_id'])==june
    assert not query('SELECT id FROM ops.snapshots WHERE id=%s',(corrected,),s)
    monkeypatch.delenv('TEST_FAIL_AFTER_LOAD');restart(corrected,s);run_batch(corrected,s)
    assert query('SELECT sum(net) AS total FROM mart.fact_payroll WHERE snapshot_id=%s',(corrected,),s)[0]['total']==original+50
    assert query('SELECT sum(net) AS total FROM mart.fact_payroll WHERE snapshot_id=%s',(june,),s)[0]['total']==original
    checks={r['check_name'] for r in query('SELECT check_name FROM ops.reconciliation_exceptions WHERE snapshot_id=%s',(corrected,),s)}
    assert {'bonus_difference','payslip_net','payslip_bonus'}<=checks
    assert (s.data_dir/'reports'/corrected/'reconciliation.xlsx').exists()

def test_missing_register_and_valid_nil(db_settings):
    s=db_settings;init(s)
    f=ROOT/'demo/monthly/2022-06/SIM-SITE-01/Wages.csv'
    b=submit(s,files=[f]);run_batch(b,s)
    names={r['check_name'] for r in query('SELECT check_name FROM ops.reconciliation_exceptions WHERE snapshot_id=%s',(b,),s)}
    assert {'missing_register','missing_master','missing_payslip'}<=names
    nil=ROOT/'demo/monthly/2022-06/SIM-SITE-01/Register_Status.csv';b=submit(s,files=[nil]);run_batch(b,s)
    assert query("SELECT state FROM ops.snapshot_registers WHERE snapshot_id=%s AND kind='fines'",(b,),s)[0]['state']=='NIL'

def test_wrong_period_site_provenance_and_bad_file(db_settings,tmp_path):
    s=db_settings;init(s);f=ROOT/'demo/monthly/2022-06/SIM-SITE-01/Wages.csv'
    for month,site in [('2022-07','SIM-SITE-01'),('2022-06','SIM-SITE-02')]:
        b=preview([f],month,site,s);assert query('SELECT state FROM ops.ingestion_files WHERE batch_id=%s',(b,),s)[0]['state']=='rejected'
    bad=tmp_path/'Wages.csv';bad.write_text(f.read_text().replace('SYNTHETIC','PDF_EXTRACT'))
    b=preview([bad],'2022-06','SIM-SITE-01',s);assert query('SELECT state FROM ops.ingestion_files WHERE batch_id=%s',(b,),s)[0]['state']=='rejected'
    with pytest.raises(ValueError,match='No valid'):approve(b,'test','Review',settings=s)
    with pytest.raises(ValueError,match='another environment'):init(Settings('internal',s.dsn,tmp_path/'private'))

def test_review_required_duplicate_rows_and_source_mutation(db_settings,tmp_path):
    s=db_settings;init(s);p=tmp_path/'Wages.csv';p.write_text((ROOT/'demo/monthly/2022-06/SIM-SITE-01/Wages.csv').read_text())
    b=preview([p],'2022-06','SIM-SITE-01',s)
    with pytest.raises(ValueError,match='approved'):run_batch(b,s)
    with pytest.raises(ValueError,match='Reviewer'):approve(b,'','',settings=s)
    approve(b,'test','Review',settings=s)
    f=query('SELECT archive_path FROM ops.ingestion_files WHERE batch_id=%s',(b,),s)[0]
    Path(f['archive_path']).write_text('changed')
    with pytest.raises(ValueError,match='checksum'):run_batch(b,s)
    with warehouse.connect(s) as c:c.execute("UPDATE ops.batches SET status='cancelled' WHERE id=%s",(b,))
    lines=p.read_text().splitlines();p.write_text('\n'.join(lines+[lines[1]])+'\n')
    b=submit(s,files=[p])
    with pytest.raises(ValueError,match='Duplicate wages'):run_batch(b,s)

def test_independent_python_payroll_and_nine_months(db_settings):
    s=db_settings;init(s)
    for month in sorted({p.name for p in (ROOT/'demo/monthly').iterdir()}):
        for site in ('SIM-SITE-01','SIM-SITE-02'):
            b=submit(s,month,site);run_batch(b,s)
            rows=query('SELECT * FROM mart.fact_payroll WHERE snapshot_id=%s',(b,),s)
            for r in rows:
                zero=Decimal(0)
                deductions=sum((r[k] or zero for k in ('pf','esi','pt','ud','wf','advance')),zero)
                earnings=sum((r[k] or zero for k in ('basic','hra','bonus','leave_amount','arrear')),zero)
                assert r['deductions']==deductions
                assert r['net']==earnings-deductions
            assert query('SELECT count(*) AS n FROM ops.reconciliation_exceptions WHERE snapshot_id=%s',(b,),s)[0]['n']==0
    assert query('SELECT count(*) AS n FROM ops.current_snapshots',settings=s)[0]['n']==18
    movements=query("SELECT period,site FROM mart.dim_employee WHERE employee_code='SIM003' ORDER BY period",settings=s)
    assert movements[0]['site']=='SIM-SITE-01' and movements[-1]['site']=='SIM-SITE-02'
    assert query("SELECT min(period) AS joined FROM mart.dim_employee WHERE employee_code='SIM019'",settings=s)[0]['joined']=='2022-07'
    assert query("SELECT max(period) AS left_month FROM mart.dim_employee WHERE employee_code='SIM004'",settings=s)[0]['left_month']=='2022-11'

def test_reviewed_identity_mapping_preserves_unmatched_source(db_settings,tmp_path):
    s=db_settings;init(s);first=submit(s);run_batch(first,s)
    src=ROOT/'demo/monthly/2022-06/SIM-SITE-01/Bonus.csv'
    with src.open() as f:rows=list(csv.DictReader(f))
    employee=rows[0]['employee_code'];name=rows[0]['name'];rows[0]['employee_code']=''
    path=tmp_path/'Bonus.csv'
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    b=submit(s,files=[path]);run_batch(b,s)
    assert query("SELECT count(*) AS n FROM ops.reconciliation_exceptions WHERE snapshot_id=%s AND check_name='unmatched_identifier'",(b,),s)[0]['n']==1
    reviewed=preview([path],'2022-06','SIM-SITE-01',s)
    approve(reviewed,'Accounts review','Confirmed against employee master',{'bonus|'+name:employee},s)
    run_batch(reviewed,s)
    fixed=query('SELECT employee_code,match_method,data FROM mart.fact_bonus WHERE snapshot_id=%s AND employee_code=%s',(reviewed,employee),s)[0]
    assert fixed['match_method']=='reviewed alias' and not fixed['data']['employee_code']
    assert not query('SELECT * FROM ops.reconciliation_exceptions WHERE snapshot_id=%s',(reviewed,),s)

def test_conflicting_client_is_rejected(db_settings,tmp_path):
    s=db_settings;init(s)
    p=tmp_path/'Client_Billing.csv';p.write_text((ROOT/'demo/monthly/2022-06/SIM-SITE-01/Client_Billing.csv').read_text().replace('SIM-CLIENT-01','SIM-CLIENT-02'))
    b=preview([p],'2022-06','SIM-SITE-01',s)
    assert query('SELECT state FROM ops.ingestion_files WHERE batch_id=%s',(b,),s)[0]['state']=='rejected'
