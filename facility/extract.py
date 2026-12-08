"""Adapters for payroll register forms and structured workbooks."""
import calendar
import csv
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import openpyxl
import pdfplumber

KINDS = ('employees','attendance','attendance_totals','wages','payslips','bonus','leave','overtime','fines','advances','damage','billing')
REQUIRED = ('employees','attendance','attendance_totals','wages','payslips','bonus','leave','overtime','fines','advances','damage')
FORMS = {'employees':'XIII','attendance':'XVI','wages':'XVII','payslips':'XIX','bonus':'C','leave':'J','overtime':'XXIII','fines':'XXI','advances':'XXII','damage':'XX'}
MONEY = ('basic','hra','gross','leave_amount','bonus','arrear','pf','esi','pt','ud','wf','advance','deductions','net','total_earned','base_basic','base_hra','base_total','daily_rate','bonus_payable','bonus_paid','salary','rate','amount','invoice_amount','paid_amount')
NUMBERS = MONEY + ('earned_days','printed_days','leave_days','reported_total','count_p','count_a','annotation_total','bonus_percent','hours','days','balance','staffing_target','billed_headcount','units_of_work')
ATTENDANCE_STATUSES = ('P','A','L','WO','NA','P/2','')
WAGE_FIELDS = ['printed_days','daily_rate','base_basic','base_hra','base_total','earned_days','leave_days','basic','hra','gross','leave_amount','bonus','arrear','pf','esi','pt','ud','wf','advance','deductions','net']

class ExtractionError(ValueError):
    pass

def clean(value):
    return re.sub(r'\s+', ' ', str(value)).strip() if value is not None else ''

def number(value):
    value = clean(value).replace(',', '').replace('₹','')
    if value.upper() in ('','NIL','NA','N/A','-'):
        return None
    try:
        result = Decimal(value)
    except InvalidOperation as e:
        raise ExtractionError(f'Invalid number: {value!r}') from e
    if not result.is_finite() or abs(result) >= Decimal('1e12') or result.as_tuple().exponent < -6:
        raise ExtractionError(f'Number outside supported precision: {value!r}')
    return format(result, 'f')

def iso_date(value):
    v=clean(value)
    if v.upper() in ('','NA','NIL','N/A'): return None
    if isinstance(value,(date,datetime)):return value.strftime('%Y-%m-%d')
    for fmt in ('%Y-%m-%d','%d.%m.%Y','%d/%m/%Y','%d-%m-%Y'):
        try:return datetime.strptime(v,fmt).strftime('%Y-%m-%d')
        except ValueError:pass
    raise ExtractionError(f'Unrecognized date: {v}')

def validate_month(month):
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):raise ExtractionError('Month must be YYYY-MM')
    date.fromisoformat(month+'-01')
    return month

def period_from_text(text):
    found=set()
    for line in text.splitlines():
        if not re.search(r'month|wage period|period\s*:',line,re.I):continue
        found.update(re.findall(r'\b(20\d{2}-(?:0[1-9]|1[0-2]))\b',line))
        for m,y in re.findall(r'\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s*[-, /]\s*(\d{4}|\d{2})\b',line,re.I):
            yr=int(y)+(2000 if len(y)==2 else 0)
            found.add(f'{yr:04d}-{list(calendar.month_abbr).index(m[:3].title()):02d}')
    if len(found)>1:raise ExtractionError('Document contains conflicting reporting periods')
    return next(iter(found)) if found else None

@dataclass
class Extracted:
    rows: list = field(default_factory=list)
    registers: dict = field(default_factory=dict)
    periods: set = field(default_factory=set)
    sites: set = field(default_factory=set)
    evidence: str = ''
    provenance: str = ''
    warnings: list = field(default_factory=list)

    def add(self,kind,data,page=1,row=1):
        data={k:(clean(v) if v is not None else None) for k,v in data.items()}
        if self.provenance=='SYNTHETIC' and not data.get('employee_code'):
            match=re.fullmatch(r'(.*?) \[(SIM\d+)\]',data.get('name',''))
            if match:data['name'],data['employee_code']=match.groups()
        for k in NUMBERS:
            if k in data:data[k]=number(data[k])
        for k in ('joined','left','date','from_date','to_date'):
            if k in data:
                raw=data[k]
                try:data[k]=iso_date(raw)
                except ExtractionError:
                    if kind!='employees':raise
                    data[k+'_raw']=raw;data[k]=None
                    data['date_parse_warning']='Overlapping source text; review employment date'
                    self.warnings.append(f'Page {page}, row {row}: ambiguous employment date retained in raw field')
        self.rows.append({'kind':kind,'data':data,'page':page,'row':row})
        self.registers[kind]='PRESENT'


def detect(text):
    m=re.search(r'\bFORM\s*[\"\']?\s*(XXIII|XXII|XXI|XVIII|XVII|XVI|XIII|XIX|XX|C|J)\b',text,re.I)
    if not m:raise ExtractionError('Unsupported form. Use the supplied templates; scanned PDFs require OCR outside this application.')
    reverse={v:k for k,v in FORMS.items()}
    if m.group(1).upper() not in reverse:raise ExtractionError('Unrecognized form')
    return reverse[m.group(1).upper()]


def complete_payslip(out,value,page):
    if not out.rows or out.rows[-1]['kind']!='payslips' or out.rows[-1]['data'].get('net') is not None:
        raise ExtractionError('Orphan payslip continuation')
    out.rows[-1]['data']['net']=number(value)
    out.rows[-1]['data']['continuation_page']=str(page)


def parse_tables(kind,tables,out,page,month):
    for table in tables:
        table=[[clean(c) for c in r] for r in table]
        if not table:continue
        if kind=='attendance':
            # Some PDFs split the designation header across adjacent cells.
            split_header=next((i for i,r in enumerate(table) if len(r)>5 and r[:1]==['Date'] and r[3:6]==['Designatio','','n1']),None)
            if split_header is not None:
                table[split_header][3:6]=['','Designation','1']
            head=next((i for i,r in enumerate(table) if r[0]=='Date' and 'Designation' in r),None)
            if head is None:raise ExtractionError('Muster day headers changed')
            header=table[head];start=header.index('1');days=[]
            for c in header[start:]:
                if c.isdigit():days.append(int(c))
                else:break
            expected=calendar.monthrange(*map(int,month.split('-')))[1]
            if days!=list(range(1,expected+1)):raise ExtractionError('Muster day columns do not match reporting month')
            if start not in (3,5):raise ExtractionError('Unrecognized muster identity columns')
            for i,r in enumerate(table[head+2:],head+2):
                if not r[0].isdigit():continue
                if len(r)!=start+expected+1:raise ExtractionError('Muster column count changed')
                code=r[3] if start==5 else ''
                designation=r[start-1]
                # Recover an exact, observed three-cell overflow; reject unfamiliar markings below.
                if split_header is not None and start==5:
                    overflow=re.fullmatch(r'(\d+) H',code)
                    if overflow and designation=='k Superviso' and r[5] in ('rP','rA'):
                        code=overflow[1];designation='Hk Supervisor';r[5]=r[5][1:]
                        out.warnings.append(f'Page {page}, row {i+1}: recovered designation text across cell boundaries')
                d={'employee_code':code, 'name':r[1], 'designation':designation}
                if not code:
                    out.warnings.append(f'Page {page}, row {i+1}: attendance employee code missing; review identity')
                annotation=['']*expected
                if i+1<len(table) and not table[i+1][0] and not table[i+1][1]:annotation=table[i+1][start:start+expected]
                pc=ac=0;total=Decimal(0)
                for day,cell,extra in zip(days,r[start:start+expected],annotation):
                    tokens=cell.split();status=next((t for t in tokens if t in ATTENDANCE_STATUSES and t), '')
                    extra=clean(' '.join([t for t in tokens if t!=status]+([extra] if extra else [])))
                    if not status and cell:raise ExtractionError('Unknown attendance marking')
                    if status not in ATTENDANCE_STATUSES:raise ExtractionError('Unknown attendance marking')
                    if status=='P/2':
                        out.warnings.append(f'Page {page}, row {i+1}, day {day}: P/2 retained as printed; confirm attendance policy')
                    pc+=status=='P';ac+=status=='A'
                    for token in extra.split():
                        if re.fullmatch(r'\d+(?:\.\d+)?',token):total+=Decimal(token)
                    out.add('attendance',{**d,'date':f'{month}-{day:02d}','status':status,'annotation':extra},page,i+1)
                out.add('attendance_totals',{**d,'reported_total':r[-1],'count_p':pc,'count_a':ac,'annotation_total':str(total)},page,i+1)
        elif kind=='payslips':
            # May combines multiple slips in one table, with an empty trailing column.
            if all(not c for r in table for c in r):continue
            if all(len(r)==6 and not r[5] for r in table):
                table=[r[:5] for r in table]
            starts=[i for i,r in enumerate(table) if r[0]=='Employee Name:']
            if not starts:
                if len(table)==1 and 'Net Payment' in ' '.join(table[0]):
                    complete_payslip(out,table[0][-1],page)
                    continue
                raise ExtractionError('Unrecognized payslip table')
            if any(c for r in table[:starts[0]] for c in r):raise ExtractionError('Unrecognized payslip prefix')
            labels={'Basic Salary':'basic','HRA':'hra','Incentive/Bonus':'bonus','Arrear':'arrear','Leave':'leave_amount','Total Earned':'total_earned'}
            ded={'PF-12 %':'pf','ESIC / Insurance':'esi','PT':'pt','LWF':'wf','Advance':'advance','Uniform':'ud','Total Deduction':'deductions'}
            for first,last in zip(starts,starts[1:]+[len(table)]):
                if out.rows and out.rows[-1]['kind']=='payslips' and out.rows[-1]['data'].get('net') is None:raise ExtractionError('Previous payslip missing net payment')
                slip=[r for r in table[first:last] if any(r)]
                if len(slip)<12 or any(len(r)!=5 for r in slip) or slip[0][3]!='Employee Code' or not slip[1][3].startswith('Earned Days') or slip[4][0]!='Particulars':raise ExtractionError('Payslip layout changed')
                d={'name':slip[0][1],'employee_code':slip[0][4],'designation':slip[1][1],'earned_days':slip[1][4]}
                for r in slip[5:]:
                    if 'Net Payment' in ' '.join(r):
                        if 'net' in d:raise ExtractionError('Duplicate payslip net payment')
                        d['net']=r[-1];continue
                    if r[0] and r[0] not in labels:raise ExtractionError('Unrecognized payslip earning label')
                    if r[2] and r[2] not in ded:raise ExtractionError('Unrecognized payslip deduction label')
                    for key,value in ((labels.get(r[0]),r[1]),(ded.get(r[2]),r[4])):
                        if key:
                            if key in d:raise ExtractionError('Duplicate payslip component')
                            d[key]=value
                if not {'basic','hra','total_earned','deductions'}.issubset(d):raise ExtractionError('Payslip component labels changed')
                out.add(kind,d,page,first+1)
        elif kind=='wages':
            header=next((i for i,r in enumerate(table) if r[0]=='Sl.No.' and r[1]=='Emp. ID'),None)
            if header is None:raise ExtractionError('Wage header layout changed')
            # May prints an extra Units of work done column; retain it independently.
            extra_units=len(table[header])==29 and table[header][7]=='Units of work done'
            units_by_row={}
            if extra_units:
                if any(len(r)!=29 for r in table[header:]):raise ExtractionError('Wage row column count changed')
                units_by_row={i:r[7] for i,r in enumerate(table)}
                table=[r[:7]+r[8:] for r in table]
            if len(table[header])!=28:raise ExtractionError('Wage header layout changed')
            signature=lambda value:re.sub(r'[^a-z0-9]','',value.lower())
            expected={0:'Sl.No.',1:'Emp. ID',2:'Name of Workman',3:'Serial No. in the register of workman',4:'Designation/nature of work done',5:'Category',6:'No of days worked',7:'Daily rate of wages/piece rate',12:'leave',27:'Signature/Thumb impression of workman',8:'SALARY BREAKUP',11:'DAYS',13:'BASIC',14:'HRS+Allow+Leave',15:'Gross',16:'Additional Benefits',19:'Deductions',25:'NET. DED',26:'Net'}
            subheader={8:'BASIC',9:'HRA',10:'TOTAL',16:'Leave Amt',17:'Bonus',18:'Washing/Arrear',19:'P.F.',20:'E.S.I.',21:'PT',22:'UD',23:'WF',24:'Advance'}
            if any(signature(table[header][i])!=signature(label) for i,label in expected.items()) or any(signature(table[header+1][i])!=signature(label) for i,label in subheader.items()):raise ExtractionError('Wage columns changed order or meaning')
            for i,r in enumerate(table[header+3:],header+4):
                if not r[0].isdigit():continue
                if len(r)!=28:raise ExtractionError('Wage row column count changed')
                d={'employee_code':r[1],'name':r[2],'designation':r[4],'category':r[5],**dict(zip(WAGE_FIELDS,r[6:27]))}
                if extra_units:d['units_of_work']=units_by_row[i-1]
                if r[1].casefold() in ('temp','nil','na','n/a',''):
                    d['employee_code_raw']=r[1];d['employee_code']=''
                    out.warnings.append(f'Page {page}, row {i}: employee code is a placeholder; review identity')
                out.add(kind,d,page,i)
        elif kind=='employees':
            header=next((i for i,r in enumerate(table) if r[0]=='Serial No.' and r[1]=='Emp Code'),None)
            if header is None or len(table[header])!=16:raise ExtractionError('Employee master layout changed')
            expected={2:'Name and surname of workman',7:'Nature of employment / Designation',11:'Date of commencement of employment',12:'Date of termination of employment'}
            if any(re.sub(r'[^a-z]','',table[header][i].lower())!=re.sub(r'[^a-z]','',label.lower()) for i,label in expected.items()):raise ExtractionError('Employee master columns changed order or meaning')
            for i,r in enumerate(table[header+2:],header+3):
                if r[0].isdigit():out.add(kind,{'employee_code':r[1],'name':r[2],'designation':r[7],'joined':r[11],'left':r[12],'remarks':r[15]},page,i)
        elif kind=='bonus':
            header=next((i for i,r in enumerate(table) if r[0]=='Sr. No.' and r[1]=='Employee Name'),None)
            if header is None or len(table[header])!=9:raise ExtractionError('Bonus header layout changed')
            for i,r in enumerate(table[header+1:],header+2):
                if r[0].isdigit():out.add(kind,{'name':r[1],'designation':r[3],'earned_days':r[4],'salary':r[5],'bonus_percent':r[6],'bonus_payable':r[7],'bonus_paid':r[8]},page,i)
        elif kind=='leave':
            header=next((i for i,r in enumerate(table) if r[0]=='Sr. No.' and r[1]=='Employee Name'),None)
            if len(table[0])==16 and re.sub(r'[^a-z]','',table[0][0].lower())=='empcode':
                raise ExtractionError('Leave balance ledger is not a Form J transaction register; submit the Form J leave register instead')
            if header is None or len(table[header])!=13:raise ExtractionError('Leave layout changed')
            for i,r in enumerate(table[header+1:],header+2):
                if r[0].isdigit():out.add(kind,{'name':r[1],'designation':r[2],'joined':r[3],'leave_type':r[4],'from_date':r[5],'to_date':r[6],'days':r[7],'balance':r[10],'remarks':r[12]},page,i)
            if out.rows and all(r['data'].get('leave_type')=='NIL' for r in out.rows if r['kind']=='leave'):out.registers['leave']='NIL'
        else:
            widths={'overtime':14,'damage':14,'fines':12,'advances':11}
            if len(table[0])!=widths[kind]:raise ExtractionError(f'{kind} column count changed')
            meaningful=[r for r in table if any(c for c in r)]
            empty=[r for r in meaningful if all(c.upper() in ('','NIL','NA','N/A') for c in r)]
            if empty:
                if any(r[0].isdigit() and r[1] and not r[1].isdigit() for r in meaningful):raise ExtractionError('Mixed NIL and transaction rows')
                out.registers[kind]='NIL' if any(c.upper()=='NIL' for r in empty for c in r) else 'NA'
            else:
                rows=[(i,r) for i,r in enumerate(table,1) if r[0].isdigit() and r[1] and not r[1].isdigit()]
                if not rows:raise ExtractionError(f'{kind} has neither transactions nor a NIL/NA declaration')
                for i,r in rows:
                    if kind=='overtime':d={'name':r[1],'designation':r[4],'date':r[7],'hours':r[8],'rate':r[10],'amount':r[11]}
                    elif kind=='fines':d={'name':r[1],'designation':r[3],'date':r[5],'amount':r[9]}
                    elif kind=='damage':d={'name':r[1],'designation':r[3],'date':r[5],'amount':r[8]}
                    else:
                        match=re.fullmatch(r'(\d{4}-\d\d-\d\d)\s+([\d,.]+)',r[5])
                        if not match:raise ExtractionError('Advance date/amount is ambiguous; use the structured CSV template')
                        d={'name':r[1],'designation':r[3],'date':match[1],'amount':match[2]}
                    out.add(kind,d,page,i)

SHEET_MAP={'Employees':'employees','Wages':'wages','Attendance_Daily':'attendance','Attendance_Totals':'attendance_totals','Payslips':'payslips','Bonus':'bonus','Leave':'leave','Overtime':'overtime','Client_Billing':'billing','Fines':'fines','Advances':'advances','Damage':'damage'}
COMMON={'Category':'category','Termination reason':'termination_reason','Employee ID':'employee_code','Employee Name':'name','Designation':'designation','Designation as printed':'designation','Joining date':'joined','Termination date':'left','Remarks':'remarks','Date':'date'}
COLUMNS={
'employees':{},
'wages':dict(zip(['No. of days worked (printed)','Daily rate (printed)','Salary breakup basic','Salary breakup HRA','Salary breakup total','DAYS (earned units)','Leave (printed)','Earned basic','HRS+Allow+Leave','Gross (printed)','Leave amount','Bonus','Washing / arrear','PF','ESI','PT','UD','WF','Advance','Net deductions','Net pay'],WAGE_FIELDS)),
'attendance':{'Status as printed':'status','Supplementary entry as printed':'annotation'},
'attendance_totals':{'Reported total present':'reported_total','Count P':'count_p','Count A':'count_a','Numeric supplementary total (uninterpreted)':'annotation_total'},
'payslips':dict(zip(['Earned days incl Sunday','Basic','HRA','Incentive or bonus','Arrear','Leave','PF','ESIC or insurance','PT','LWF','Advance','Uniform','Total earned','Total deductions','Net payment'],['earned_days','basic','hra','bonus','arrear','leave_amount','pf','esi','pt','wf','advance','ud','total_earned','deductions','net'])),
'bonus':{'Days worked':'earned_days','Total salary or wages':'salary','Bonus percent':'bonus_percent','Bonus payable':'bonus_payable','Bonus paid':'bonus_paid'},
'leave':{'Leave type':'leave_type','From':'from_date','To':'to_date','Days':'days','Balance':'balance'},
'overtime':{'Overtime hours':'hours','Rate INR per hour':'rate','Amount INR':'amount'},
'billing':{'Client ID':'client','Invoice ID':'invoice_id','Invoice amount INR':'invoice_amount','Paid amount INR':'paid_amount','Contract staffing target':'staffing_target','Billed headcount':'billed_headcount'},
'fines':{'Amount INR':'amount'},'advances':{'Amount INR':'amount'},'damage':{'Amount INR':'amount'}}
MIN_FIELDS={'employees':('employee_code','joined'),'wages':('employee_code','earned_days','basic','hra','gross','deductions','net'),'attendance':('employee_code','date','status'),'attendance_totals':('employee_code','reported_total'),'payslips':('employee_code','basic','total_earned','deductions','net'),'bonus':('employee_code','bonus_paid'),'leave':('employee_code','leave_type','days'),'overtime':('employee_code','date','hours','amount'),'fines':('employee_code','amount'),'advances':('employee_code','amount'),'damage':('employee_code','amount'),'billing':('invoice_id','invoice_amount','paid_amount')}


def structured_rows(kind,records,out,sheet=''):
    for i,r in enumerate(records,2):
        if not any(v is not None and v!='' for v in r.values()):continue
        if r.get('Month'):out.periods.add(clean(r['Month']))
        if r.get('Site ID'):out.sites.add(clean(r['Site ID']))
        prov=clean(r.get('Provenance'))
        if prov not in ('SYNTHETIC','PDF_EXTRACT','INTERNAL'):raise ExtractionError('Missing or unsupported Provenance')
        if out.provenance and out.provenance!=prov:raise ExtractionError('Mixed provenance')
        out.provenance=prov
        if kind=='registers':
            mapping={'Overtime':'overtime','Damage and loss':'damage','Advances':'advances','Fines':'fines',**{k:k for k in KINDS}}
            k=mapping.get(r.get('Register'))
            state=clean(r.get('Reported state')).upper()
            if not k or state not in ('NIL','NA'):raise ExtractionError('Unsupported register status')
            out.registers[k]=state;continue
        mapping={**COMMON,**COLUMNS[kind]}
        d={mapping.get(k,k):v for k,v in r.items() if k in mapping or k in MIN_FIELDS[kind] or k in NUMBERS or k in ('employee_code','name','designation','date','status','annotation','joined','left','leave_type','from_date','to_date','remarks','invoice_id','client')}
        if not set(MIN_FIELDS[kind]).issubset(d):raise ExtractionError(f'{sheet or kind}: required columns are missing')
        d['source_sheet']=sheet
        if r.get('Source file'):d['upstream_source']=r['Source file']
        if r.get('PDF page'):d['upstream_page']=r['PDF page']
        if r.get('Source table row'):d['upstream_row']=r['Source table row']
        if r.get('Match method'):d['upstream_match_method']=r['Match method']
        out.add(kind,d,1,i)
    if kind!='registers':out.registers.setdefault(kind,'PRESENT')


def extract(path,manual_kind=None):
    path=Path(path);out=Extracted();ext=path.suffix.lower()
    if path.stat().st_size>25*1024*1024:raise ExtractionError('File exceeds 25 MB limit')
    if ext=='.pdf':
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages)>150:raise ExtractionError('PDF exceeds 150 pages')
            texts=[p.extract_text() or '' for p in pdf.pages]
            text='\n'.join(texts)
            if not text.strip():raise ExtractionError('Scanned or blank PDF: searchable text is required')
            kind=detect(text)
            if manual_kind and kind!=manual_kind:raise ExtractionError('Manual document type conflicts with PDF form')
            out.evidence=text
            out.provenance='SYNTHETIC' if 'SYNTHETIC DEMONSTRATION' in text else 'INTERNAL'
            if out.provenance=='SYNTHETIC' and any(t.strip() and 'SYNTHETIC DEMONSTRATION' not in t for t in texts):raise ExtractionError('Synthetic PDF contains unlabeled pages')
            for t in texts:
                p=period_from_text(t)
                if p:out.periods.add(p)
            if len(out.periods)!=1:raise ExtractionError('A single reporting period is required')
            month=next(iter(out.periods))
            for i,page in enumerate(pdf.pages,1):
                tables=page.extract_tables()
                if kind=='payslips' and not tables:
                    lines=[line.strip() for line in texts[i-1].splitlines() if line.strip()]
                    if lines and (match:=re.fullmatch(r'Net Payment\s*:\s*([\d,.]+)',lines[0])) and all(line.startswith(('This is a computer generated payslip','The company does not take','and the loan of')) for line in lines[1:]):
                        complete_payslip(out,match[1],i);continue
                if not tables and texts[i-1].strip() and not (kind=='payslips' and all(line.startswith(('The company does not take','and the loan of')) for line in texts[i-1].splitlines())):raise ExtractionError(f'Page {i}: no supported table was found')
                parse_tables(kind,tables,out,i,month)
            if kind not in out.registers:raise ExtractionError('No supported records extracted')
            if kind=='payslips' and any(not r['data'].get('net') for r in out.rows):raise ExtractionError('Payslip net payment is missing or split across an unsupported layout')
    elif ext=='.xlsx':
        wb=openpyxl.load_workbook(path,data_only=False,read_only=True)
        for ws in wb:
            values=list(ws.values)
            if ws.title not in ('Readme','Reconciliation','Source_Index','Muster_Wide') and any(isinstance(c,str) and c.startswith('=') for row in values for c in row):raise ExtractionError('Workbook formulas are not accepted. Export values first.')
            if ws.title in SHEET_MAP or ws.title=='Register_Status':
                if not values:continue
                headers=[clean(c) for c in values[0]]
                if len(set(headers))!=len(headers):raise ExtractionError('Duplicate workbook column labels')
                structured_rows(SHEET_MAP.get(ws.title,'registers'),[dict(zip(headers,r)) for r in values[1:]],out,ws.title)
            elif ws.title.startswith('Form_'):
                text='\n'.join(' '.join(clean(c) for c in r) for r in values[:5]);out.evidence+='\n'+text
                p=period_from_text(text)
                if p:out.periods.add(p)
                prov='SYNTHETIC' if 'SYNTHETIC DEMONSTRATION' in text else 'INTERNAL'
                if out.provenance and out.provenance!=prov:raise ExtractionError('Mixed provenance')
                out.provenance=prov
                kind=detect(text)
                parse_tables(kind,[[list(r) for r in values[5:]]],out,1,p)
            elif ws.title not in ('Readme','Reconciliation','Source_Index','Muster_Wide'):
                raise ExtractionError(f'Unsupported worksheet: {ws.title}')
        wb.close()
        if not out.registers:raise ExtractionError('No supported worksheets found')
    elif ext=='.csv':
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f)
            if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames):raise ExtractionError('Missing or duplicate CSV headers')
            records=list(reader)
        if any(None in r for r in records):raise ExtractionError('CSV row has extra columns')
        kind=manual_kind or SHEET_MAP.get(path.stem)
        if not kind and path.stem=='Register_Status':kind='registers'
        if not kind:raise ExtractionError('Choose the CSV document type')
        structured_rows(kind,records,out)
    else:raise ExtractionError('Supported uploads: text PDF, XLSX and CSV')
    if len(out.periods)!=1:raise ExtractionError('A single reporting period is required in every document')
    validate_month(next(iter(out.periods)))
    for r in out.rows:
        d=r['data']
        if d.get('date') and not d['date'].startswith(next(iter(out.periods))):raise ExtractionError('Transaction date is outside the document month')
        if r['kind']=='attendance' and d.get('status') not in ATTENDANCE_STATUSES:raise ExtractionError('Unknown attendance status')
        if d.get('joined') and d.get('left') and d['left']<d['joined']:raise ExtractionError('Employment end precedes start')
    return out
