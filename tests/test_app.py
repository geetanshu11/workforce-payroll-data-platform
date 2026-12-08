from datetime import datetime,timezone
from decimal import Decimal
from io import BytesIO
import openpyxl
from streamlit.testing.v1 import AppTest
from facility.config import ROOT,Settings
from facility.warehouse import init,query
from facility.pipeline import preview,run_batch
from facility.reports import excel_bytes
from tests.test_pipeline import submit

def test_excel_download_values_and_formula_escaping():
    data=excel_bytes({'Report':[{'code':'=HYPERLINK("test")','net':Decimal('12.34'),'reviewed_at':datetime.now(timezone.utc)}]})
    w=openpyxl.load_workbook(BytesIO(data));r=list(w.active.values)
    assert r[1][0].startswith("'=") and r[1][1]=='12.34'
    assert w.active['A2'].data_type=='s'

def test_dashboard_pages_filters_and_approval(db_settings,monkeypatch):
    s=db_settings;init(s);b=submit(s);run_batch(b,s)
    monkeypatch.setattr(Settings,'load',classmethod(lambda cls:s))
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    assert not app.exception
    for name in ['Attendance','Payroll','Reconciliation','Client operations','Site settings','Monthly upload','Overview']:
        app.sidebar.radio[0].set_value(name).run()
        assert not app.exception,(name,app.exception)
    app.sidebar.multiselect[0].set_value([]).run();assert not app.exception
    app.sidebar.radio[0].set_value('Monthly upload').run()
    draft=preview(sorted((ROOT/'demo/monthly/2022-07/SIM-SITE-01').glob('*.csv')),'2022-07','SIM-SITE-01',s)
    app.session_state['preview_batch']=draft;app.run()
    for t in app.text_input:
        if t.label=='Your name or reviewer ID':t.set_value('Accounts test')
        if t.label=='Review note':t.set_value('Checked extracted records')
    next(c for c in app.checkbox if c.label.startswith('I reviewed')).set_value(True)
    next(b for b in app.button if b.label=='Approve valid files').click().run()
    assert not app.exception
    assert query('SELECT status FROM ops.batches WHERE id=%s',(draft,),s)[0]['status']=='approved'
    run_batch(draft,s);app.run();assert not app.exception
    assert query('SELECT status FROM ops.batches WHERE id=%s',(draft,),s)[0]['status']=='published'
