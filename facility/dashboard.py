"""Presentation-only summaries; source records and review decisions are unchanged."""
from collections import defaultdict
from decimal import Decimal
import re

# Known role labels and unambiguous spelling/capitalization variants.
# HK, HK Boy, HK Maid, Housekeeper and specialist roles remain distinct.
ROLE_ALIASES = {
    'ele.': 'Electrician', 'electricia': 'Electrician', 'electrician': 'Electrician',
    'housekee': 'Housekeeper', 'housekeeper': 'Housekeeper',
    'hk': 'HK', 'hk boy': 'HK Boy', 'hk maid': 'HK Maid',
    'hk supervisor': 'HK Supervisor', 'care taker': 'Care Taker',
    'pantry boy': 'Pantry Boy', 'mst': 'MST', 'mst supervisor': 'MST Supervisor',
    'maintenance supervisor': 'Maintenance Supervisor',
    'housekeeper it': 'Housekeeper IT', 'housekeeper-it': 'Housekeeper IT',
    'transport executive': 'Transport Executive',
    'jr. transport executive': 'Jr. Transport Executive',
    'jr transport executive': 'Jr. Transport Executive',
    'sr. transport executive': 'Sr. Transport Executive',
    'sr transport executive': 'Sr. Transport Executive',
    'supervisor': 'Supervisor',
    'unspecified': 'Unspecified',
}


def display_role(value):
    text = ' '.join((value or '').split())
    return ROLE_ALIASES.get(text.casefold(), text) or 'Unspecified'


def role_filter_values(source_roles, selected_roles):
    """Return exact stored labels for SQL filters, including every selected alias."""
    return sorted({role or '' for role in source_roles if display_role(role) in selected_roles})


def number(value):
    return Decimal(str(value)) if value is not None else Decimal(0)


def overview(payroll, attendance, roles):
    """Aggregate each register independently, never multiply records through a join."""
    all_payroll_keys = {(r['snapshot_id'], r['employee_code']) for r in payroll if r['employee_code']}
    payroll = [r for r in payroll if display_role(r['designation']) in roles]
    attendance = [r for r in attendance if display_role(r['designation']) in roles]
    groups = defaultdict(lambda: dict(payroll_records=0, identified_payroll_records=0,
        unidentified_payroll_records=0, basic=Decimal(0), hra=Decimal(0), bonus=Decimal(0),
        deductions=Decimal(0), net_payroll=Decimal(0), attendance_units=Decimal(0),
        attendance_without_payroll_match=Decimal(0), present_days=Decimal(0), absent_days=Decimal(0)))
    def group(r):
        return groups[(r['period'], r['site'], r['client'], display_role(r['designation']))]
    for r in payroll:
        g=group(r); g['payroll_records']+=1
        g['identified_payroll_records' if r['employee_code'] else 'unidentified_payroll_records']+=1
        for key in ('basic','hra','bonus','deductions'):g[key]+=number(r[key])
        g['net_payroll']+=number(r['net'])
    for r in attendance:
        g=group(r);g['attendance_units']+=number(r['reported_total'])
        g['present_days']+=number(r['count_p']);g['absent_days']+=number(r['count_a'])
        if not r['employee_code'] or (r['snapshot_id'],r['employee_code']) not in all_payroll_keys:
            g['attendance_without_payroll_match']+=number(r['reported_total'])
    summary=[dict(zip(('period','site','client','designation'),k),**g) for k,g in sorted(groups.items())]
    return dict(identified_employees=len({r['employee_code'] for r in payroll if r['employee_code']}),
        payroll_records=len(payroll),unidentified_payroll_records=sum(not r['employee_code'] for r in payroll),
        net_payroll=sum((number(r['net']) for r in payroll),Decimal(0)),
        attendance_units=sum((number(r['reported_total']) for r in attendance),Decimal(0)),
        attendance_without_payroll_match=sum((g['attendance_without_payroll_match'] for g in groups.values()),Decimal(0)),
        summary=summary)


def category(r):
    check=r['check_name']
    if check.endswith('_review'):return 'Policy clarification'
    if r.get('difference') is not None and check!='duplicate_employee_record':return 'Numerical differences'
    return 'Missing information / data quality'


def exception_groups(rows):
    """Group only demonstrably repeated warnings. Keep every detailed row for review/export."""
    missing_bonus={r['snapshot_id'] for r in rows if r['check_name']=='missing_register' and r['detail']=='bonus register is missing'}
    groups={}
    for r in rows:
        check=r['check_name']; detail=r.get('detail') or ''; snap=r['snapshot_id']
        key=('individual',r['exception_key']); label=check.replace('_',' ')
        if snap in missing_bonus and (check=='missing_bonus' or (check=='missing_register' and detail=='bonus register is missing')):
            key=('missing_bonus',);label='Bonus register missing — employee checks unavailable'
        elif check=='unmatched_identifier':
            m=re.search(r'\battendance page (\d+) row (\d+) \[record (UNMATCHED:[0-9a-f]+)\|\d{4}-\d{2}-\d{2}\]',detail)
            if m:
                key=('daily_identity',*m.groups());label=f'Unmatched daily attendance — page {m[1]}, row {m[2]}'
        elif check in ('annotation_policy_review','partial_attendance_policy_review','leave_payment_review','overtime_policy_review'):
            key=('policy',check);label=check.replace('_',' ')
        k=(snap,*key)
        if k not in groups:groups[k]={'category':category(r),'issue':label,'period':r['period'],'site':r['site'],'rows':[]}
        groups[k]['rows'].append(r)
    return list(groups.values())


def group_summary(group):
    rows=group['rows']; opened=sum(r['review_status']=='open' for r in rows)
    return {**{k:v for k,v in group.items() if k!='rows'},'flags':len(rows),'open':opened,
            'status':'open' if opened else 'reviewed'}


def business_rows(rows):
    """Hide internal identifiers on screen only; preserve them in full exports."""
    return [{**{k:v for k,v in r.items() if k not in ('snapshot_id','exception_key','designation')},
             **({'designation':display_role(r['designation'])} if 'designation' in r else {})} for r in rows]
