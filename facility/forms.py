"""Synthetic copies of the observed field layout; no original images or signatures."""
import calendar
from pathlib import Path
import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
pdfmetrics.registerFont(TTFont('FormSans', str(Path(reportlab.__file__).parent/'fonts/Vera.ttf')))
pdfmetrics.registerFont(TTFont('FormBold', str(Path(reportlab.__file__).parent/'fonts/VeraBd.ttf')))
from reportlab.lib.pagesizes import A3,A4,landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate,Table,TableStyle,Paragraph,Spacer,PageBreak
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment
from .extract import FORMS,WAGE_FIELDS

TITLES={'employees':'Register of Workman employed by Contractor','attendance':'Muster Roll','wages':'Register of Wages','payslips':'Wage Slip','bonus':'Bonus Register','leave':'Register of Leave','overtime':'Register of Overtime','fines':'Register of Fines','advances':'Register of Advances','damage':'Register of Deductions for Damage or Loss'}

def val(d,k):return '' if d.get(k) is None else str(d.get(k,''))
def named(d):return f"{d['name']} [{d['employee_code']}]"

def form_tables(kind,rows,month):
    if kind=='wages':
        headers=[['Sl.No.','Emp. ID','Name of Workman','Serial No. in the register of workman','Designation/ nature of work done','Category','No of days worked','Daily rate of wages/ piece rate','SALARY BREAKUP','','','DAYS','leave','BASIC','HRS+Allow +Leave','Gross','Additional Benefits','','','Deductions','','','','','','NET. DED','Net','Signature/Thumb impression of workman'],['']*8+['BASIC','HRA','TOTAL']+['']*5+['Leave Amt','Bonus','Washing /Arrear','P.F.','E.S.I.','PT','UD','WF','Advance']+['']*3,[str(i) for i in range(1,29)]]
        body=[[str(i),d['employee_code'],d['name'],str(i),d['designation'],'Demo']+[val(d,k) for k in WAGE_FIELDS]+[''] for i,d in enumerate(rows,1)]
        return [(headers+body,3)]
    if kind=='employees':
        h=['Serial No.','Emp Code','Name and surname of workman','','Age','Sex',"Father's / Husband's Name",'Nature of employment / Designation','Permanent Home address of workman','Present Address','','Date of commencement of employment','Date of termination of employment','Signature or Thumb impression of workman','Reasons for','Remarks']
        body=[[str(i),d['employee_code'],d['name'],'','','','',d['designation'],'','','',val(d,'joined'),val(d,'left'),'','','Simulated'] for i,d in enumerate(rows,1)]
        return [([h,[str(i) for i in range(1,17)]]+body,2)]
    if kind=='attendance':
        n=calendar.monthrange(*map(int,month.split('-')))[1]
        h1=['Date','','','','Designation']+list(map(str,range(1,n+1)))+['Total present']
        h2=['S.No.','Name','Father Name','Emp Id','']+['']*(n+1)
        body=[]
        for i,d in enumerate(rows,1):
            body.append([str(i),d['name'],'',d['employee_code'],d['designation']]+d['statuses']+[d['reported_total']])
            body.append(['']*5+d['annotations']+[''])
        return [([h1,h2]+body,2)]
    if kind=='payslips':
        tables=[]
        for d in rows:
            t=[['Employee Name:',d['name'],'','Employee Code',d['employee_code']],['Designation :',d['designation'],'','Earned Days (Including -Sunday)',d['earned_days']],['UAN No.','OMITTED','','',''],['Location :','Synthetic facility','','',''],['Particulars','Amount','Deduction','','Amount']]
            for a,b,c,e in [('Basic Salary','basic','PF-12 %','pf'),('HRA','hra','ESIC / Insurance','esi'),('Incentive/Bonus','bonus','PT','pt'),('Arrear','arrear','LWF','wf'),('Leave','leave_amount','Advance','advance'),('','','Uniform','ud'),('Total Earned','total_earned','Total Deduction','deductions')]:t.append([a,val(d,b),c,'',val(d,e)])
            t.append(['','Net Payment :','','',d['net']]);tables.append((t,0))
        return tables
    if kind=='bonus':
        h=['Sr. No.','Employee Name',"Father's / Husband's Name",'Designation','Days Worked','Total Salary/Wages (INR)','Bonus %','Bonus Payable (INR)','Bonus Paid (INR)']
        return [([h]+[[str(i),named(d),'',d['designation'],d['earned_days'],d['salary'],d['bonus_percent'],d['bonus_payable'],d['bonus_paid']] for i,d in enumerate(rows,1)],1)]
    if kind=='leave':
        h=['Sr. No.','Employee Name','Designation','Date of Joining','Leave Type (CL/EL/SL/Others)','Period of Leave (From)','Period of Leave (To)','No. of Days','Date of Application','Date of Sanction','Balance Leave','Signature/Thumb Impression of Employee','Remarks']
        body=[[str(i),named(d),d['designation'],d['joined'],d['leave_type'],val(d,'from_date'),val(d,'to_date'),val(d,'days'),val(d,'from_date'),val(d,'from_date'),'','','Simulated'] for i,d in enumerate(rows,1)]
        return [([h]+body,1)]
    heads={
      'overtime':['S.NO','Name of Workman / Employee','Father / Husband Name','Sex / Gender','Designation / Nature of Employment','State','Location','Date on which overtime worked','Total overtime worked','Normal rate of wages','Overtime Rate of Wages','Overtime Earnings','Date overtime wages made','Remarks'],
      'fines':['Sl. No.','Name of workman',"Father / Husband Name",'Designation / Nature of employment','Act/Omission','Date of offence','Whether showed cause','Person hearing explanation','Wage period and wages','Amount of fine imposed','Date realised','Remarks'],
      'advances':['Sl. No.','Name',"Father / Husband Name",'Designation','Wage period and wages','Date and amount of advance given','Purpose','No. of installments','Installment repaid','Last repayment','Remarks'],
      'damage':['Sl. No.','Name of workman',"Father / Husband Name",'Designation','Damage / loss','Date of damage','Whether showed cause','Person hearing explanation','Amount of deduction imposed','No. of installments','First installment','Recovery date','Remarks','Signature of contractor']}
    h=heads[kind];body=[]
    for i,d in enumerate(rows,1):
        r=['']*len(h);r[0]=str(i);r[1]=named(d)
        if kind=='overtime':r[4]=d['designation'];r[7]=d['date'];r[8]=d['hours'];r[10]=d['rate'];r[11]=d['amount'];r[13]='Simulated'
        elif kind=='advances':r[3]=d['designation'];r[5]=d['date']+' '+d['amount']
        else:r[3]=d['designation'];r[5]=d['date'];r[9 if kind=='fines' else 8]=d['amount']
        body.append(r)
    if not body:body=[['']+['NIL']*(len(h)-1)]
    return [([h,[str(i) for i in range(1,len(h)+1)]]+body,2)]


def write_forms(folder,month,site,datasets):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    wb=Workbook();wb.remove(wb.active)
    for kind in FORMS:
        tables=form_tables(kind,datasets.get(kind,[]),month)
        title=f'FORM {FORMS[kind]} - {TITLES[kind]}'
        page_size=A4 if kind=='payslips' else landscape(A3)
        width=page_size[0]-48
        small=ParagraphStyle('small',fontName='FormSans',fontSize=6 if kind=='wages' else 7,leading=8)
        title_style=ParagraphStyle('title',fontName='FormBold',fontSize=13,leading=16)
        story=[]
        for ti,(raw,repeat) in enumerate(tables):
            if ti:story.append(PageBreak())
            story += [Paragraph(title,title_style),Paragraph(f'SYNTHETIC DEMONSTRATION | Month: {month} | Site: {site}',small),Paragraph('Fictional facility services company. Format study only. No signatures or official endorsement.',small),Spacer(1,12)]
            widths=[width/len(raw[0])]*len(raw[0])
            if kind=='wages':
                widths=[(width-195)/25]*28
                widths[2]=70;widths[4]=65;widths[27]=60
            if kind=='attendance':
                widths=[25,95,65,65,85]+[(width-390)/(len(raw[0])-6)]*(len(raw[0])-6)+[55]
            table=Table([[Paragraph(str(c),small) for c in r] for r in raw],colWidths=widths,repeatRows=repeat,hAlign='LEFT')
            table.setStyle(TableStyle([('GRID',(0,0),(-1,-1),0.35,colors.grey),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4),('LEFTPADDING',(0,0),(-1,-1),3),('RIGHTPADDING',(0,0),(-1,-1),3)]))
            story.append(table)
            ws=wb.create_sheet(f'Form_{FORMS[kind]}'+(f'_{ti+1}' if kind=='payslips' else ''))
            for r in [[title],['SYNTHETIC DEMONSTRATION'],[f'Month: {month}'],[f'Site: {site}'],['No original signatures or personal identifiers']]+raw:ws.append(r)
            ws.freeze_panes='F8';ws.sheet_view.zoomScale=70
            for row in ws:
                for c in row:
                    c.alignment=Alignment(wrap_text=True,vertical='top');c.font=Font(name='Calibri',size=10)
            for c in ws[6]:c.fill=PatternFill('solid',fgColor='DDE8ED');c.font=Font(bold=True,size=10)
            for col in ws.columns:ws.column_dimensions[col[0].column_letter].width=18
            ws.sheet_properties.pageSetUpPr.fitToPage=True
            ws.page_setup.orientation='landscape';ws.page_setup.paperSize=ws.PAPERSIZE_A3;ws.page_setup.fitToWidth=1
        def footer(canvas,doc):
            canvas.setFont('FormSans',7);canvas.drawString(24,16,f'SYNTHETIC DEMONSTRATION | Month: {month} | Site: {site} | Page {doc.page}')
        SimpleDocTemplate(str(folder/f'{kind}.pdf'),pagesize=page_size,leftMargin=24,rightMargin=24,topMargin=24,bottomMargin=28,title=title,author='').build(story,onFirstPage=footer,onLaterPages=footer)
    wb.save(folder/'Workforce_Formats.xlsx')
