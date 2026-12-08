import calendar,csv,json
from collections import Counter
from decimal import Decimal
from pathlib import Path
import pytest
from facility.config import ROOT
from facility.extract import extract,number,period_from_text,ExtractionError,iso_date

@pytest.mark.parametrize('value,expected',[('1,234.50','1234.50'),('140.117','140.117'),('',''),('NIL',''),('NA',''),('48.25','48.25')])
def test_printed_precision(value,expected):assert number(value)==(expected or None)
@pytest.mark.parametrize('value',['oops','NaN','Infinity','1.2.3','1e100','0.00000001'])
def test_bad_numbers(value):
    with pytest.raises(ExtractionError):number(value)
@pytest.mark.parametrize('label',['For the month of : JUNE, 2026','Payroll Month/Year: June- 2026','Month Jun-26','Wage period - Jun-26'])
def test_period(label):assert period_from_text(label)=='2026-06'
def test_conflicting_periods():
    with pytest.raises(ExtractionError):period_from_text('Month: 2022-06\nMonth: 2022-07')

FORM_FILES=sorted((ROOT/'demo/formats').rglob('*.pdf'))+sorted((ROOT/'demo/formats').rglob('*.xlsx'))
@pytest.mark.parametrize('path',FORM_FILES,ids=lambda p:str(p.relative_to(ROOT/'demo/formats')))
def test_each_generated_form(path):
    out=extract(path)
    assert out.provenance=='SYNTHETIC'
    assert out.periods=={path.parents[1].name}
    assert out.registers
    for r in out.rows:
        if r['kind']!='billing':assert r['data'].get('employee_code'),(path,r)

@pytest.mark.parametrize('month',['2022-06','2022-07','2023-02'])
def test_pdf_excel_csv_values_agree(month):
    for site in ('SIM-SITE-01','SIM-SITE-02'):
        folder=ROOT/'demo/formats'/month/site
        xls=extract(folder/'Workforce_Formats.xlsx')
        for filename,kind in [('wages','wages'),('payslips','payslips'),('attendance','attendance_totals'),('bonus','bonus')]:
            pdf=extract(folder/(filename+'.pdf'))
            a={r['data']['employee_code']:r['data'] for r in pdf.rows if r['kind']==kind}
            b={r['data']['employee_code']:r['data'] for r in xls.rows if r['kind']==kind}
            assert a==b
            fields={'wages':['net','basic','gross','earned_days'],'payslips':['net','total_earned','deductions'],'attendance_totals':['reported_total','count_p','count_a','annotation_total'],'bonus':['bonus_paid']}[kind]
            name={'wages':'Wages','payslips':'Payslips','attendance_totals':'Attendance_Totals','bonus':'Bonus'}[kind]
            csvdata=extract(ROOT/'demo/monthly'/month/site/(name+'.csv'))
            for r in csvdata.rows:
                for f in fields:assert Decimal(a[r['data']['employee_code']][f])==Decimal(r['data'][f])

def test_actual_day_count():
    for month in ('2022-06','2022-07','2023-02'):
        out=extract(ROOT/f'demo/formats/{month}/SIM-SITE-01/attendance.pdf')
        counts=Counter(r['data']['employee_code'] for r in out.rows if r['kind']=='attendance')
        assert set(counts.values())=={calendar.monthrange(*map(int,month.split('-')))[1]}

def test_no_name_only_matching(tmp_path):
    from facility.extract import Extracted
    out=Extracted(provenance='INTERNAL');out.add('bonus',{'name':'A Similar Name','bonus_paid':'1'})
    assert not out.rows[0]['data'].get('employee_code')

def test_bad_csv_and_missing_columns(tmp_path):
    p=tmp_path/'Wages.csv';p.write_text('Provenance,Month,Site ID,employee_code\nSYNTHETIC,2022-06,SIM-SITE-01,SIM001\n')
    with pytest.raises(ExtractionError,match='columns'):extract(p)

def test_formula_rejected_in_input_sheet(tmp_path):
    from openpyxl import Workbook
    w=Workbook();w.active.title='Wages';w.active.append(['Month','basic']);w.active.append(['2022-06','=1+2']);p=tmp_path/'x.xlsx';w.save(p)
    with pytest.raises(ExtractionError,match='formulas'):extract(p)

def test_unknown_excel_sheet(tmp_path):
    from openpyxl import Workbook
    w=Workbook();p=tmp_path/'x.xlsx';w.save(p)
    with pytest.raises(ExtractionError,match='worksheet'):extract(p)

def test_leap_february_and_changed_structure(tmp_path):
    from facility.forms import write_forms,form_tables
    from facility.extract import Extracted,parse_tables
    d={'employee_code':'SIM001','name':'Worker 001','designation':'Housekeeper','statuses':['P']*29,'annotations':['']*29,'reported_total':'29'}
    write_forms(tmp_path,'2024-02','SIM-SITE-01',{'attendance':[d]})
    out=extract(tmp_path/'attendance.pdf')
    daily=[r for r in out.rows if r['kind']=='attendance'];assert len(daily)==29 and daily[-1]['data']['date']=='2024-02-29'
    table=form_tables('attendance',[d],'2024-02')[0][0]
    table[0][5:7]=['2','1']
    with pytest.raises(ExtractionError,match='day columns'):parse_tables('attendance',[table],Extracted(),1,'2024-02')

def test_half_up_demo_rounding():
    from facility.demo import q
    assert q('1.005')=='1.01' and q('-1.005')=='-1.01'
