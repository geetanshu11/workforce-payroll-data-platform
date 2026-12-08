"""Seeded, independent demo records; no real salary values are used."""
import calendar,csv,json,random
from datetime import date
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
from .forms import write_forms
from .extract import SHEET_MAP

SEED=731921
MONTHS=[f'2022-{m:02d}' for m in range(6,13)]+['2023-01','2023-02']
def q(v):return format(Decimal(v).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP),'f')
def write_csv(path,rows,fields=None):
    fields=fields or list(dict.fromkeys(k for r in rows for k in r))
    with Path(path).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

def generate(destination,with_forms=True):
    rng=random.Random(SEED);root=Path(destination);root.mkdir(parents=True,exist_ok=True)
    summary={};names={v:k for k,v in SHEET_MAP.items()}
    for mi,month in enumerate(MONTHS):
        for site_no in (1,2):
            site=f'SIM-SITE-{site_no:02d}';ds={k:[] for k in SHEET_MAP.values()};wide=[]
            days=calendar.monthrange(*map(int,month.split('-')))[1]
            for ei in range(1,21):
                joined='2022-06-01' if ei<19 else ('2022-07-10' if ei==19 else '2022-10-15')
                left='2022-11-18' if ei==4 else None
                assigned=1 if ei%2 else 2
                if ei==3 and mi>=3:assigned=2
                if assigned!=site_no or joined>month+f'-{days:02d}' or left and left<month+'-01':continue
                d={'employee_code':f'SIM{ei:03d}','name':f'Worker {ei:03d}','designation':['Housekeeper','Supervisor','Electrician'][ei%3]}
                ds['employees'].append({**d,'joined':joined,'left':left,'remarks':'Synthetic employee'})
                statuses=[];extras=[];hours=Decimal(0);p=l=0;ot=Decimal(0);basic_rate=Decimal(12000+ei*175+(500 if mi>=5 else 0));hra_rate=Decimal(1800+ei*40)
                hourly=(basic_rate+hra_rate)/Decimal(26*8)*Decimal('1.5')
                for dy in range(1,days+1):
                    dt=month+f'-{dy:02d}'
                    status='NA' if dt<joined or left and dt>left else ('L' if dy==14 and ei%3==0 else ('A' if rng.random()<.12 else 'P'))
                    h=rng.choice([0,0,0,1,2,3]) if status=='P' else 0
                    statuses.append(status);extras.append(str(h) if h else '');p+=status=='P';l+=status=='L';hours+=h
                    ds['attendance'].append({**d,'date':dt,'status':status,'annotation':str(h) if h else ''})
                    if h:
                        amt=Decimal(q(Decimal(q(hourly))*h));ot+=amt
                        ds['overtime'].append({**d,'date':dt,'hours':str(h),'rate':q(hourly),'amount':q(amt)})
                    if status=='L':ds['leave'].append({**d,'joined':joined,'leave_type':'EL','from_date':dt,'to_date':dt,'days':'1'})
                earned=q(Decimal(p+l)+hours/8);basic=Decimal(q(basic_rate/26*p));hra=Decimal(q(hra_rate/26*p));gross=basic+hra
                leave=Decimal(q((basic_rate+hra_rate)/26*l));bonus=Decimal(q(basic*Decimal('.0833')))
                pf=Decimal(q(basic*Decimal('.12')));esi=Decimal(q((gross+leave+ot)*Decimal('.0075')));advance=Decimal('200') if ei==2 and mi==2 else Decimal(0)
                ded=pf+esi+Decimal(10)+advance;total=gross+leave+bonus+ot;net=total-ded
                w={**d,'printed_days':'26','daily_rate':q((basic_rate+hra_rate)/26),'base_basic':q(basic_rate),'base_hra':q(hra_rate),'base_total':q(basic_rate+hra_rate),'earned_days':earned,'leave_days':str(l),'basic':q(basic),'hra':q(hra),'gross':q(gross),'leave_amount':q(leave),'bonus':q(bonus),'arrear':q(ot),'pf':q(pf),'esi':q(esi),'pt':'0','ud':'0','wf':'10','advance':q(advance),'deductions':q(ded),'net':q(net)}
                ds['wages'].append(w);ds['payslips'].append({**w,'total_earned':q(total)})
                ds['attendance_totals'].append({**d,'reported_total':earned,'count_p':str(p),'count_a':str(statuses.count('A')),'annotation_total':q(hours)})
                wide.append({**d,'statuses':statuses,'annotations':extras,'reported_total':earned})
                ds['bonus'].append({**d,'earned_days':earned,'salary':q(net),'bonus_percent':'8.33','bonus_payable':q(bonus),'bonus_paid':q(bonus)})
                if advance:ds['advances'].append({**d,'date':month+'-10','amount':q(advance)})
            count=len(ds['employees']);invoice=Decimal(count*26000)
            ds['billing']=[{'invoice_id':f'SIM-{month}-{site_no}','client':f'SIM-CLIENT-{site_no:02d}','invoice_amount':q(invoice),'paid_amount':q(invoice if mi%3 else invoice/2),'staffing_target':'10','billed_headcount':str(count)}]
            path=root/'monthly'/month/site;path.mkdir(parents=True,exist_ok=True)
            common={'Provenance':'SYNTHETIC','Month':month,'Site ID':site}
            registers=[]
            for kind,rows in ds.items():
                if rows:write_csv(path/(names[kind]+'.csv'),[{**common,**r} for r in rows])
                else:registers.append({**common,'Register':kind,'Reported state':'NIL'})
            write_csv(path/'Register_Status.csv',registers)
            if with_forms:
                form_ds={**ds,'attendance':wide}
                if not form_ds['leave']:
                    e=ds['employees'][0];form_ds['leave']=[{**e,'leave_type':'NIL','days':None}]
                write_forms(root/'formats'/month/site,month,site,form_ds)
            summary[f'{month}/{site}']={k:len(v) for k,v in ds.items()}
    (root/'manifest.json').write_text(json.dumps({'provenance':'SYNTHETIC','seed':SEED,'months':MONTHS,'counts':summary},indent=2))
    scenario=root/'scenarios';scenario.mkdir(exist_ok=True)
    june=root/'monthly'/'2022-06'/'SIM-SITE-01'/'Wages.csv'
    with june.open() as f:rows=list(csv.DictReader(f))
    rows[0]['bonus']=q(Decimal(rows[0]['bonus'])+50);rows[0]['net']=q(Decimal(rows[0]['net'])+50)
    write_csv(scenario/'corrected_june_wages.csv',rows)
    (scenario/'malformed.csv').write_text('not,a,supported,document\n1,2,3,4\n')
    return summary
