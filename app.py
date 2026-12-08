from datetime import date
from pathlib import Path
import json,uuid
import pandas as pd
import streamlit as st
from facility.config import Settings
from facility.warehouse import init,query,add_site,connect
from facility.pipeline import preview,approve,restart
from facility.extract import KINDS
from facility.reports import safe_frame,excel_bytes
from facility.dashboard import display_role,role_filter_values,overview,exception_groups,group_summary,business_rows

st.set_page_config(page_title='Workforce workforce records',layout='wide')
s=Settings.load()
st.title('Workforce & payroll reconciliation')
if s.mode=='demo':st.info('SYNTHETIC DEMONSTRATION — all employees, pay and client results are fictional.')
else:st.caption('Private local environment • source records retain their original reporting periods')
try:
    sites=query('SELECT * FROM ops.sites ORDER BY site',settings=s)
except Exception:
    st.error('The database is not ready. Start the local services and run database setup from the installation guide.')
    if st.button('Initialize database'):
        try:init(s);st.rerun()
        except Exception as exc:st.error(str(exc))
    st.stop()
page=st.sidebar.radio('Open',['Overview','Attendance','Payroll','Reconciliation','Client operations','Monthly upload','Site settings'])
if page=='Site settings':
    st.dataframe(pd.DataFrame(sites),hide_index=True)
    with st.form('site'):
        code=st.text_input('Site code');client=st.text_input('Client code');description=st.text_input('Site description')
        labels=st.text_area('Exact site phrases printed in source documents (one per line)')
        if st.form_submit_button('Add site'):
            try:add_site(code,client,description,[x.strip() for x in labels.splitlines() if x.strip()],s);st.success('Site added');st.rerun()
            except Exception as exc:st.error(str(exc))
    st.stop()
if not sites:
    st.info('Add your facility under Site settings before uploading.');st.stop()
if page=='Monthly upload':
    st.write('Select a month and site, preview the extraction, then approve the valid files. Airflow processes approved batches automatically.')
    with st.form('upload'):
        month=st.text_input('Reporting month (YYYY-MM)',value='2022-06' if s.mode=='demo' else date.today().strftime('%Y-%m'))
        site=st.selectbox('Facility site',[x['site'] for x in sites])
        kind=st.selectbox('Document type',['Automatic']+list(KINDS)+['registers'])
        documents=st.file_uploader('Monthly PDF, Excel or CSV files',type=['pdf','xlsx','csv'],accept_multiple_files=True)
        confirm_site=st.checkbox('I checked the source documents and confirm this site where the site label is absent')
        submitted=st.form_submit_button('Preview extraction')
    if submitted:
        if not documents:st.error('Choose at least one file')
        else:
            try:
                folder=s.data_dir/'uploads'/str(uuid.uuid4());folder.mkdir(parents=True,exist_ok=True)
                paths=[];types={}
                for i,f in enumerate(documents):
                    name=Path(f.name.replace('\\','/')).name
                    p=folder/name
                    if p.exists():raise ValueError('Two uploads have the same filename. Rename one before uploading.')
                    p.write_bytes(f.getvalue());paths.append(p)
                    if kind!='Automatic':types[name]=kind
                st.session_state['preview_batch']=preview(paths,month,site,s,types,confirm_site)
            except Exception as exc:st.error(str(exc))
    bid=st.session_state.get('preview_batch')
    if bid:
        b=query('SELECT * FROM ops.batches WHERE id=%s',(bid,),s)[0]
        st.write(f"Batch {bid} • {b['period']} • {b['site']} • {b['status']}")
        files=query('SELECT filename,state,error,payload FROM ops.ingestion_files WHERE batch_id=%s ORDER BY filename',(bid,),s)
        st.dataframe(safe_frame([{k:v for k,v in f.items() if k!='payload'} for f in files]),hide_index=True)
        for f in files:
            if f['payload']:
                with st.expander(f['filename']+' — extracted records'):
                    st.write('Register declarations:',f['payload']['registers'])
                    for warning in f['payload'].get('warnings',[]):st.warning(warning)
                    st.dataframe(safe_frame([{'register':r['kind'],'page':r['page'],'row':r['row'],**r['data']} for r in f['payload']['rows']]),hide_index=True)
        if b['status']=='draft':
            if b['base_snapshot']:st.warning('This is a revision. Full registers replace that register for this month/site. Individual payslips replace only the matching employees. Earlier versions remain available.')
            st.caption('Rejected files are excluded. Missing registers remain visible as incomplete submissions. Submit one representation of each register, such as PDF or CSV.')
            with st.form('approve'):
                reviewer=st.text_input('Your name or reviewer ID');note=st.text_input('Review note')
                aliases=st.text_area('Optional reviewed identity mappings (JSON)',value='{}',help='Example: {"bonus|Name as printed": "employee-code"}. Use a verified employee master; never guess or reuse Temp as an employee code. Leave {} if identity is unknown.')
                checked=st.checkbox('I reviewed the extracted values, exclusions and any corrections')
                if st.form_submit_button('Approve valid files'):
                    try:
                        if not checked:raise ValueError('Review confirmation is required')
                        mapping=json.loads(aliases)
                        if not isinstance(mapping,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in mapping.items()):raise ValueError('Identity mappings must be a JSON object of text keys and values')
                        approve(bid,reviewer,note,mapping,s);st.rerun()
                    except Exception as exc:st.error(str(exc))
    @st.fragment(run_every='5s')
    def status_panel():
        batches=query('SELECT id,period,site,status,stage,updated_at,error FROM ops.batches ORDER BY created_at DESC LIMIT 30',settings=s)
        st.subheader('Processing status');st.dataframe(safe_frame(batches),hide_index=True)
        candidates=[str(b['id']) for b in batches if b['status'] in ('failed','running')]
        if candidates:
            recovery=st.selectbox('Failed or interrupted batch',candidates)
            if st.button('Queue safe restart'):
                try:restart(recovery,s);st.success('Queued. Processing resumes from the last completed stage.')
                except Exception as exc:st.error(str(exc))
        st.caption('Approved = waiting for Airflow. Published = transformations, checks, reconciliation and report export succeeded. Open exceptions still require accounts review.')
    status_panel();st.stop()

heads=query('SELECT c.period,c.site,s.client FROM ops.current_snapshots c JOIN ops.sites s ON s.site=c.site ORDER BY c.period DESC,c.site',settings=s)
if not heads:st.info('No published reports yet. Upload and approve a monthly batch first.');st.stop()
months=st.sidebar.multiselect('Month',sorted({r['period'] for r in heads},reverse=True),default=[max(r['period'] for r in heads)])
clients=st.sidebar.multiselect('Client',sorted({r['client'] for r in heads}),default=sorted({r['client'] for r in heads}))
selected_sites=st.sidebar.multiselect('Site',sorted({r['site'] for r in heads if r['client'] in clients}),default=sorted({r['site'] for r in heads if r['client'] in clients}))
roles=query('SELECT DISTINCT designation FROM mart.stg_records p JOIN ops.current_snapshots c ON p.snapshot_id=c.snapshot_id ORDER BY designation',settings=s)
role_options=sorted({display_role(r['designation']) for r in roles})
selected_roles=st.sidebar.multiselect('Designation',role_options,default=role_options)
designations=role_filter_values((r['designation'] for r in roles),selected_roles)
base_where='p.period=ANY(%s) AND p.site=ANY(%s) AND p.client=ANY(%s)'
base_params=(months,selected_sites,clients)
where=base_where+" AND coalesce(p.designation,'')=ANY(%s)"
params=(*base_params,designations)
if page=='Overview':
    payroll=query('SELECT p.snapshot_id,p.period,p.site,p.client,p.employee_code,p.designation,p.basic,p.hra,p.bonus,p.deductions,p.net FROM mart.fact_payroll p JOIN ops.current_snapshots c ON c.snapshot_id=p.snapshot_id WHERE '+base_where,base_params,s)
    attendance=query('SELECT p.snapshot_id,p.period,p.site,p.client,p.employee_code,p.designation,p.reported_total,p.count_p,p.count_a FROM mart.fact_monthly_attendance p JOIN ops.current_snapshots c ON c.snapshot_id=p.snapshot_id WHERE '+base_where,base_params,s)
    totals=overview(payroll,attendance,selected_roles);rows=totals['summary']
    a,b,c=st.columns(3)
    a.metric('Identified payroll employees',totals['identified_employees'])
    b.metric('Recorded net payroll (INR)',f"{totals['net_payroll']:,.2f}")
    c.metric('Reported attendance units',f"{totals['attendance_units']:,.2f}")
    a,b,c=st.columns(3)
    a.metric('Payroll records',totals['payroll_records'])
    b.metric('Payroll records without employee ID',totals['unidentified_payroll_records'])
    c.metric('Attendance units without payroll match',f"{totals['attendance_without_payroll_match']:,.2f}")
    st.caption('Payroll and attendance totals come from their own registers. Attendance includes unmatched records. Identified employees are distinct codes; unidentified payroll rows are not assumed to be distinct people. Reported units are not necessarily calendar days.')
    st.dataframe(safe_frame(rows),hide_index=True)
    status=query('SELECT p.* FROM mart.monthly_submission_status p JOIN ops.current_snapshots c ON c.snapshot_id=p.snapshot_id WHERE p.period=ANY(%s) AND p.site=ANY(%s)',(months,selected_sites),s)
    st.subheader('Monthly submission');st.dataframe(safe_frame(business_rows(status)),hide_index=True)
    flags=query("SELECT e.*,c.period,c.site FROM ops.reconciliation_exceptions e JOIN ops.current_snapshots c ON c.snapshot_id=e.snapshot_id JOIN ops.sites si ON si.site=c.site WHERE c.period=ANY(%s) AND c.site=ANY(%s) AND si.client=ANY(%s) AND (e.designation IS NULL OR coalesce(e.designation,'')=ANY(%s))",params,s)
    st.metric('Open review groups',sum(group_summary(g)['open']>0 for g in exception_groups(flags)))
    st.caption(f"{sum(r['review_status']=='open' for r in flags)} underlying open flags; includes site-level warnings.")
elif page=='Attendance':
    st.caption('Present and absent counts include only explicit P and A marks. Other marks (including P/2) are retained in daily records and are not converted to days.')
    rows=query('SELECT p.period,p.site,p.employee_code,p.designation,p.count_p,p.count_a,round(100*p.count_a/nullif(p.count_p+p.count_a,0),2) AS absence_percent,p.reported_total,p.annotation_total,w.earned_days,w.earned_days-p.reported_total AS difference,p.filename,p.page,p.source_row FROM mart.fact_monthly_attendance p JOIN ops.current_snapshots c ON c.snapshot_id=p.snapshot_id LEFT JOIN mart.fact_payroll w ON w.snapshot_id=p.snapshot_id AND w.employee_code=p.employee_code WHERE '+where,params,s)
    st.dataframe(safe_frame(business_rows(rows)),hide_index=True)
    st.caption('P and A counts are shown separately. Numeric annotations retain their source meaning. Absence share uses only P and A days. Blank employee codes require identity review; use the source file, page and row to identify the original record.')
    if rows:
        df=pd.DataFrame(rows);df['absent_days']=pd.to_numeric(df.count_a)
        person=st.selectbox('Attendance trend',['All employees']+sorted(df.employee_code.dropna().unique()))
        if person!='All employees':df=df[df.employee_code==person]
        st.bar_chart(df.groupby('period').absent_days.sum())
elif page=='Payroll':
    rows=query('SELECT p.period,p.site,p.employee_code,p.designation,p.basic,p.hra,p.bonus,p.leave_amount,p.arrear,p.deductions,p.net,p.filename,p.page,p.source_row FROM mart.fact_payroll p JOIN ops.current_snapshots c ON c.snapshot_id=p.snapshot_id WHERE '+where+' ORDER BY p.period,p.employee_code',params,s)
    st.dataframe(safe_frame(business_rows(rows)),hide_index=True)
    st.caption('Blank employee codes are unresolved records, not extra confirmed employees. Source references are included for review.')
    if rows:
        df=pd.DataFrame(rows);df['net_amount']=pd.to_numeric(df.net);st.line_chart(df.groupby('period').net_amount.sum())
    history=query('SELECT p.* FROM mart.payroll_revision_history p JOIN ops.sites si ON si.site=p.site WHERE p.period=ANY(%s) AND p.site=ANY(%s) ORDER BY p.employee_code,p.revision',(months,selected_sites),s)
    with st.expander('Published payroll revision history'):st.dataframe(safe_frame(business_rows(history)),hide_index=True)
elif page=='Client operations':
    rows=query('SELECT p.period,p.site,p.client,p.invoice_amount,p.paid_amount,p.invoice_amount-p.paid_amount AS outstanding,p.staffing_target,p.billed_headcount FROM mart.fact_client_billing p JOIN ops.current_snapshots c ON c.snapshot_id=p.snapshot_id WHERE p.period=ANY(%s) AND p.site=ANY(%s) AND p.client=ANY(%s)',(months,selected_sites,clients),s)
    if s.mode=='demo':st.caption('Simulated staffing and billing. Designation does not apply to site invoices.')
    if not rows:st.info('No billing or staffing requirements have been supplied.')
    st.dataframe(safe_frame(rows),hide_index=True)
else:
    rows=query("SELECT e.*,c.period,c.site FROM ops.reconciliation_exceptions e JOIN ops.current_snapshots c ON c.snapshot_id=e.snapshot_id JOIN ops.sites si ON si.site=c.site WHERE c.period=ANY(%s) AND c.site=ANY(%s) AND si.client=ANY(%s) AND (coalesce(e.designation,'')=ANY(%s) OR e.designation IS NULL) ORDER BY e.check_name,e.employee_code",params,s)
    groups=exception_groups(rows); summaries=[group_summary(g) for g in groups]
    a,b,c=st.columns(3)
    a.metric('Review groups',len(groups));b.metric('Open groups',sum(g['open']>0 for g in summaries));c.metric('Underlying flags',len(rows))
    st.caption('Grouped warnings are a display convenience, not resolved exceptions. Numerical differences are retained separately; they do not establish fraud or overpayment.')
    options=['All','Numerical differences','Missing information / data quality','Policy clarification']
    chosen=st.selectbox('Exception category',options)
    visible=[g for g in groups if chosen=='All' or g['category']==chosen]
    st.dataframe(safe_frame([group_summary(g) for g in visible]),hide_index=True)
    if visible:
        labels=[f"{i+1}. {g['period']} | {g['site']} | {g['issue']} ({len(g['rows'])} flags)" for i,g in enumerate(visible)]
        selected_group=st.selectbox('Review group',labels)
        details=visible[labels.index(selected_group)]['rows']
        st.dataframe(safe_frame(business_rows(details)),hide_index=True)
        labels=[f"{i+1}. {r['check_name']} | {r['employee_code'] or 'unmatched/submission'}" for i,r in enumerate(details)]
        with st.form('review_exception'):
            selected=st.selectbox('Exception to review',labels);who=st.text_input('Reviewer');note=st.text_input('Decision and supporting explanation');decision=st.selectbox('Status',['reviewed','open'])
            if st.form_submit_button('Save review'):
                if not who.strip() or not note.strip():st.error('Reviewer and explanation are required')
                else:
                    r=details[labels.index(selected)]
                    with connect(s) as db:db.execute('UPDATE ops.reconciliation_exceptions SET review_status=%s,review_note=%s,reviewed_by=%s,reviewed_at=now() WHERE snapshot_id=%s AND exception_key=%s',(decision,note,who,r['snapshot_id'],r['exception_key']))
                    st.rerun()
    st.caption('Downloads contain all detailed flags for the sidebar filters, including technical audit identifiers, regardless of the category selected above.')
if 'rows' in locals():
    a,b=st.columns(2)
    a.download_button('Download CSV',safe_frame(rows).to_csv(index=False).encode(),'report.csv','text/csv')
    b.download_button('Download Excel',excel_bytes({'Report':rows,**({'Grouped summary':summaries} if page=='Reconciliation' else {})}),'report.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
