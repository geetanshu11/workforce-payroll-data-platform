from decimal import Decimal
from facility.dashboard import overview,display_role,role_filter_values,exception_groups,group_summary,business_rows


def test_independent_register_totals_and_role_filter():
    base=dict(snapshot_id='a',period='2026-05',site='S',client='C')
    def wage(code,role,net):
        return dict(base,employee_code=code,designation=role,net=net,basic=net,hra=None,bonus=None,deductions=None)
    def attend(code,role,total):
        return dict(base,employee_code=code,designation=role,reported_total=total,count_p=1,count_a=0)
    wages=[wage('E1','Ele.','100.50'),wage(None,'Electricia','25.00')]
    attendance=[attend('E1','Electrician','26'),attend(None,'Electrician','10.5'),attend('E2','Housekee','8'),attend(None,None,'2')]
    result=overview(wages,attendance,{'Electrician','Housekeeper','Unspecified'})
    assert result['identified_employees']==1 and result['payroll_records']==2 and result['unidentified_payroll_records']==1
    assert result['net_payroll']==Decimal('125.50')
    assert result['attendance_units']==Decimal('46.5')
    assert result['attendance_without_payroll_match']==Decimal('20.5')
    assert len(result['summary'])==3
    assert overview(wages,attendance,{'Electrician'})['attendance_units']==Decimal('36.5')
    assert overview(wages,attendance,set())['net_payroll']==0
    assert display_role('HK')=='HK'


def test_grouping_retains_all_flags_and_review_state():
    def row(i,check,detail='',snap='a',state='open',difference=None):
        return dict(snapshot_id=snap,exception_key=str(i),check_name=check,detail=detail,period='2026-05',site='S',review_status=state,difference=difference)
    flags=[row(1,'unmatched_identifier','attendance page 1 row 2 [record UNMATCHED:ab12|2026-05-01]'),
           row(2,'unmatched_identifier','attendance page 1 row 2 [record UNMATCHED:ab12|2026-05-02]',state='reviewed'),
           row(3,'unmatched_identifier','attendance page 1 row 3 [record UNMATCHED:cd34|2026-05-01]'),
           row(4,'missing_register','bonus register is missing'),row(5,'missing_bonus'),row(6,'missing_bonus',snap='b'),
           row(7,'payslip_net',difference=Decimal('50')),row(8,'payslip_net',difference=Decimal('50')),
           row(9,'annotation_policy_review'),row(10,'annotation_policy_review')]
    groups=exception_groups(flags);summaries=[group_summary(g) for g in groups]
    assert len(groups)==7
    assert sum(g['flags'] for g in summaries)==len(flags)
    assert sum(g['open'] for g in summaries)==9
    assert sum(g['category']=='Numerical differences' for g in summaries)==2
    assert len([g for g in groups if g['issue'].startswith('Bonus register missing')][0]['rows'])==2
    assert 'snapshot_id' not in business_rows(flags)[0] and 'snapshot_id' in flags[0]


def test_designation_aliases_and_filter_expansion():
    source = ['HK Maid', 'HK maid', 'Hk Maid', 'Hk maid', 'Hk Boy', 'HK Boy',
              'Hk Supervisor', 'HK Supervisor', 'Care Taker', 'care taker',
              'Transport executive', 'Transport Executive', 'Sr Transport executive',
              'Jr. Transport Executive', 'HK', 'Housekeeper', 'Housekeeper IT',
              'MST', 'MST Supervisor', None, '', '  HK   maid  ', 'Other Role']
    assert display_role('Hk Supervisor') == 'HK Supervisor'
    assert display_role('care taker') == 'Care Taker'
    assert display_role('Transport executive') == 'Transport Executive'
    assert display_role('Sr Transport executive') == 'Sr. Transport Executive'
    assert display_role('Housekeeper-IT') == 'Housekeeper IT'
    assert display_role('Other Role') == 'Other Role'
    assert {display_role(r) for r in ['HK','HK Boy','HK Maid','Housekeeper','HK Supervisor','MST','MST Supervisor','Housekeeper IT']} == {
        'HK','HK Boy','HK Maid','Housekeeper','HK Supervisor','MST','MST Supervisor','Housekeeper IT'}
    assert set(role_filter_values(source, {'HK Maid'})) == {'HK Maid','HK maid','Hk Maid','Hk maid','  HK   maid  '}
    assert role_filter_values(source, {'Unspecified'}) == ['']
    assert role_filter_values(source, set()) == []
    assert set(role_filter_values(source, {display_role(r) for r in source})) == {r or '' for r in source}
    assert display_role(display_role('Hk maid')) == 'HK Maid'


def test_case_aliases_merge_summary_without_changing_source_or_totals():
    base = dict(snapshot_id='a', period='2026-05', site='S', client='C')
    wages = [dict(base, employee_code=code, designation=role, net='10.25', basic='10.25',
                 hra=None, bonus=None, deductions=None)
             for code, role in [('A','HK Maid'), ('B','Hk maid'), ('C','HK Boy')]]
    attendance = [dict(base, employee_code=code, designation=role, reported_total='20.5', count_p=20,count_a=1)
                  for code,role in [('A','HK maid'), ('B','Hk Maid'), ('D','HK Maid'), ('C','HK Boy')]]
    result = overview(wages, attendance, {'HK Maid','HK Boy'})
    assert result['net_payroll'] == Decimal('30.75')
    assert result['attendance_units'] == Decimal('82.0')
    assert result['attendance_without_payroll_match'] == Decimal('20.5')
    assert result['identified_employees'] == result['payroll_records'] == 3
    assert len(result['summary']) == 2
    maid = next(r for r in result['summary'] if r['designation']=='HK Maid')
    assert maid['payroll_records'] == 2 and maid['attendance_units'] == Decimal('61.5')
    assert wages[1]['designation'] == 'Hk maid'
    assert business_rows(wages)[1]['designation'] == 'HK Maid'
    assert overview(wages,attendance,{'HK Maid'})['net_payroll'] == Decimal('20.50')
