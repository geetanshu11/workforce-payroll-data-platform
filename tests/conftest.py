import os,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from facility.config import Settings,ROOT

@pytest.fixture
def db_settings(tmp_path,monkeypatch):
    """Use an explicitly disposable database; never reset a normal app database."""
    single=os.getenv('TEST_PG_SINGLE_DATA')
    dsn=os.getenv('TEST_DATABASE_URL')
    if not single and not dsn:pytest.skip('Set TEST_DATABASE_URL for PostgreSQL integration tests')
    s=Settings('demo',dsn or 'postgresql://unused/workforce_test',tmp_path/'runtime')
    if single:
        from tests.pg_single import Backend,Connection,render_models
        backend=Backend(os.environ['TEST_PG_SINGLE_BINARY'],single)
        backend.run('DROP SCHEMA IF EXISTS mart CASCADE; DROP SCHEMA IF EXISTS raw CASCADE; DROP SCHEMA IF EXISTS ops CASCADE;')
        from facility import warehouse,pipeline,reports
        monkeypatch.setattr(warehouse,'connect',lambda settings=None:Connection(backend))
        monkeypatch.setattr(pipeline,'connect',lambda settings=None:Connection(backend))
        monkeypatch.setattr(pipeline,'run_dbt',lambda command,bid,settings:render_models(backend,ROOT,command,bid))
        yield s
        backend.close()
    else:
        from psycopg.conninfo import conninfo_to_dict
        import psycopg
        if not conninfo_to_dict(dsn).get('dbname','').endswith('_test'):pytest.fail('Test database name must end with _test')
        with psycopg.connect(dsn) as c:c.execute('DROP SCHEMA IF EXISTS mart CASCADE; DROP SCHEMA IF EXISTS raw CASCADE; DROP SCHEMA IF EXISTS ops CASCADE;')
        yield s
