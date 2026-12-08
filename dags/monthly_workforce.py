import json,os,subprocess
from datetime import datetime,timedelta
from airflow.decorators import dag,task

PYTHON=os.getenv('PIPELINE_PYTHON','/opt/airflow/pipeline-venv/bin/python')

def command(args):
    env=os.environ.copy()
    env['PATH']=os.path.dirname(PYTHON)+os.pathsep+env['PATH']
    return subprocess.check_output([PYTHON,'-m','facility.cli',*args],env=env,text=True)

@dag(schedule='*/1 * * * *',start_date=datetime(2026,12,4),catchup=False,max_active_runs=1,
     default_args={'retries':2,'retry_delay':timedelta(seconds=30)},tags=['workforce'])
def monthly_workforce():
    @task
    def approved_batches():
        return json.loads(command(['discover']))
    @task
    def process(batch_id,stage_name):
        command(['stage',batch_id,stage_name])
        return batch_id
    batches=approved_batches()
    for name in ('extract','validate','standardize','load','transform','quality','reconcile','publish'):
        batches=process.override(task_id=name).partial(stage_name=name).expand(batch_id=batches)
monthly_workforce()
