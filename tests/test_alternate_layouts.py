"""Synthetic regression fixtures for alternate register layouts; no employee data."""
from copy import deepcopy
import pytest
from facility.extract import Extracted, ExtractionError, parse_tables, complete_payslip, WAGE_FIELDS
from facility.forms import form_tables


def test_split_attendance_header_and_partial_mark():
    worker={'name':'Example Worker','employee_code':'1001','designation':'Hk Supervisor',
            'statuses':['P']*31,'annotations':['']*31,'reported_total':'30.5'}
    table=form_tables('attendance',[worker],'2026-05')[0][0]
    table[0][3:6]=['Designatio','','n1']
    table[2][3:6]=['1001 H','k Superviso','rP']
    table[2][6]='P/2'
    out=Extracted();parse_tables('attendance',[table],out,1,'2026-05')
    daily=[r['data'] for r in out.rows if r['kind']=='attendance']
    assert len(daily)==31
    assert daily[0]['employee_code']=='1001' and daily[0]['designation']=='Hk Supervisor'
    assert daily[0]['status']=='P' and daily[1]['status']=='P/2'
    assert out.rows[-1]['data']['count_p']=='30'
    assert out.rows[-1]['data']['reported_total']=='30.5'
    assert len(out.warnings)==2
    table[2][7]='UNKNOWN'
    with pytest.raises(ExtractionError,match='Unknown attendance'):parse_tables('attendance',[table],Extracted(),1,'2026-05')


def test_extra_wage_column_preserved_without_shifting_money():
    worker={'employee_code':'1001','name':'Example Worker','designation':'Supervisor',**{k:str(i+1) for i,k in enumerate(WAGE_FIELDS)}}
    rows=form_tables('wages',[worker,{**worker,'employee_code':'Temp','name':'Second Worker'}],'2026-05')[0][0]
    for i,r in enumerate(rows):r.insert(7,'Units of work done' if i==0 else '9' if i>=3 else '')
    out=Extracted();parse_tables('wages',[rows],out,1,'2026-05')
    assert len(out.rows)==2
    assert all(out.rows[0]['data'][k]==worker[k] for k in WAGE_FIELDS)
    assert out.rows[0]['data']['units_of_work']=='9'
    assert out.rows[1]['data']['employee_code']=='' and out.rows[1]['data']['employee_code_raw']=='Temp'
    bad=deepcopy(rows);bad[0][7]='Unknown column'
    with pytest.raises(ExtractionError,match='Wage header'):parse_tables('wages',[bad],Extracted(),1,'2026-05')


def test_merged_payslips_and_page_continuation():
    workers=[{'employee_code':code,'name':'Example Worker','designation':'Supervisor','earned_days':'26','basic':'100','hra':'10','total_earned':'110','deductions':'5','net':'105'} for code in ('1001','1002')]
    slips=[t for t,_ in form_tables('payslips',workers,'2026-05')]
    table=[['']*6]+[r+[''] for r in slips[0]]+[['']*6]+[r+[''] for r in slips[1][:-1]]
    out=Extracted();parse_tables('payslips',[table],out,1,'2026-05')
    assert len(out.rows)==2 and out.rows[0]['data']['net']=='105'
    assert 'net' not in out.rows[1]['data']
    complete_payslip(out,'105',2)
    assert out.rows[1]['data']['net']=='105' and out.rows[1]['data']['continuation_page']=='2'
    with pytest.raises(ExtractionError,match='Orphan'):complete_payslip(out,'105',3)
    table[1][-1]='unexpected'
    with pytest.raises(ExtractionError,match='layout'):parse_tables('payslips',[table],Extracted(),1,'2026-05')
