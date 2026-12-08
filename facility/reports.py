from pathlib import Path
from io import BytesIO
from decimal import Decimal
from datetime import datetime,date
from uuid import UUID
import pandas as pd
from .warehouse import query
from .config import Settings

def safe_frame(rows):
    df=pd.DataFrame(rows)
    for col in df:
        df[col]=df[col].map(lambda x: "'"+x if isinstance(x,str) and x.startswith(('=','+','-','@','\t','\r')) else str(x) if isinstance(x,(Decimal,UUID)) else x.isoformat() if isinstance(x,(datetime,date)) else x)
    return df

def excel_bytes(sheets):
    buffer=BytesIO()
    with pd.ExcelWriter(buffer,engine='openpyxl') as writer:
        for name,rows in sheets.items():safe_frame(rows).to_excel(writer,sheet_name=name[:31],index=False)
    return buffer.getvalue()

def export_snapshot(bid,settings=None):
    s=settings or Settings.load();dest=s.data_dir/'reports'/str(bid);dest.mkdir(parents=True,exist_ok=True)
    exceptions=query('SELECT check_name,employee_code,designation,difference,detail,review_status FROM ops.reconciliation_exceptions WHERE snapshot_id=%s ORDER BY check_name,employee_code',(bid,),s)
    payroll=query('SELECT period,site,employee_code,designation,basic,hra,bonus,leave_amount,arrear,deductions,net,filename,page,source_row FROM mart.fact_payroll WHERE snapshot_id=%s ORDER BY employee_code',(bid,),s)
    submission=query('SELECT period,site,kind,submission_state FROM mart.monthly_submission_status WHERE snapshot_id=%s ORDER BY kind',(bid,),s)
    safe_frame(exceptions).to_csv(dest/'exceptions.csv',index=False)
    (dest/'reconciliation.xlsx').write_bytes(excel_bytes({'Exceptions':exceptions,'Payroll':payroll,'Submission':submission}))
    return dest
