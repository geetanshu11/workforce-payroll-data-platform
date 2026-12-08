from pathlib import Path
import pytest
from facility.config import ROOT
from facility.pipeline import preview,approve,run_batch,restart,stage,STAGES
from facility.warehouse import init,query
from facility import pipeline
from tests.test_pipeline import submit

@pytest.mark.parametrize('failure_stage',['transform','quality','reconcile','publish'])
def test_failed_candidate_never_replaces_published(db_settings,monkeypatch,failure_stage):
    s=db_settings;init(s);first=submit(s);run_batch(first,s)
    correction=ROOT/'demo/scenarios/corrected_june_wages.csv'
    b=submit(s,files=[correction],types={correction.name:'wages'})
    original=pipeline._perform
    def interrupted(name,batch,settings):
        if name==failure_stage:raise RuntimeError('Interrupted test stage')
        return original(name,batch,settings)
    monkeypatch.setattr(pipeline,'_perform',interrupted)
    with pytest.raises(RuntimeError,match='Interrupted'):run_batch(b,s)
    assert str(query('SELECT snapshot_id FROM ops.current_snapshots',settings=s)[0]['snapshot_id'])==first
    monkeypatch.setattr(pipeline,'_perform',original);restart(b,s);run_batch(b,s)
    assert str(query('SELECT snapshot_id FROM ops.current_snapshots',settings=s)[0]['snapshot_id'])==b

def test_partial_valid_submission_and_stale_draft(db_settings):
    s=db_settings;init(s)
    f=ROOT/'demo/monthly/2022-06/SIM-SITE-01/Wages.csv';bad=ROOT/'demo/scenarios/malformed.csv'
    a=preview([f,bad],'2022-06','SIM-SITE-01',s)
    b=preview([f],'2022-06','SIM-SITE-01',s)
    states={x['state'] for x in query('SELECT state FROM ops.ingestion_files WHERE batch_id=%s',(a,),s)}
    assert states=={'valid','rejected'}
    approve(a,'test','Use the valid wage register only',settings=s);run_batch(a,s)
    approve(b,'test','Stale draft',settings=s)
    with pytest.raises(ValueError,match='newer monthly'):run_batch(b,s)
    assert str(query('SELECT snapshot_id FROM ops.current_snapshots',settings=s)[0]['snapshot_id'])==a

def test_stage_order_and_replay(db_settings):
    s=db_settings;init(s);b=submit(s)
    with pytest.raises(ValueError,match='Earlier'):stage(b,'publish',s)
    restart(b,s);run_batch(b,s);run_batch(b,s)
    assert query('SELECT count(*) AS n FROM ops.current_snapshots',settings=s)[0]['n']==1
