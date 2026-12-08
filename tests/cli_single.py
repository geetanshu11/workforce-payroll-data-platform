#!/usr/bin/env python3
"""Optional Airflow test subprocess using the no-socket PostgreSQL harness."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.pg_single import Backend,Connection,render_models
from facility import warehouse,pipeline
from facility.config import ROOT
from facility.cli import main

if __name__=='__main__':
    backend=Backend(os.environ['TEST_PG_SINGLE_BINARY'],os.environ['TEST_PG_SINGLE_DATA'])
    warehouse.connect=lambda settings=None:Connection(backend)
    pipeline.connect=lambda settings=None:Connection(backend)
    pipeline.run_dbt=lambda command,bid,settings:render_models(backend,ROOT,command,bid)
    if sys.argv[1:3]==['-m','facility.cli']:sys.argv=[sys.argv[0]]+sys.argv[3:]
    try:main()
    finally:backend.close()
