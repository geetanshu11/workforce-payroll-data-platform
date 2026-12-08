import os
import pytest
from facility.warehouse import init,query
from facility.pipeline import preview,approve
from facility.config import ROOT

@pytest.mark.skipif(bool(os.getenv('TEST_PG_SINGLE_DATA')),reason='Concurrent connections require a normal PostgreSQL server')
def test_conflicting_approvals(db_settings):
    s=db_settings;init(s)
    files=list((ROOT/'demo/monthly/2022-06/SIM-SITE-01').glob('*.csv'))
    first=preview(files,'2022-06','SIM-SITE-01',s);second=preview(files,'2022-06','SIM-SITE-01',s)
    approve(first,'test','review',settings=s)
    with pytest.raises(Exception):approve(second,'test','review',settings=s)
    assert query('SELECT status FROM ops.batches WHERE id=%s',(second,),s)[0]['status']=='draft'
