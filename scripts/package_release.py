"""Build a public package from an explicit allowlist, excluding private runtime data."""
import argparse,hashlib,json,zipfile
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from facility.extract import extract

DIRS={'facility','sql','dbt','dags','tests','docs','config','scripts','demo'}
FILES={'app.py','README.md','requirements.txt','requirements.lock','compose.yml','Dockerfile','Dockerfile.airflow','.gitignore','.dockerignore','.env.example','pytest.ini'}

def package(destination):
    manifest=json.loads((ROOT/'demo/manifest.json').read_text())
    if manifest['provenance']!='SYNTHETIC':raise ValueError('Demo manifest is not synthetic')
    allowed=[]
    for p in sorted(ROOT.rglob('*')):
        if not p.is_file():continue
        rel=p.relative_to(ROOT)
        if any(part in ('__pycache__','.pytest_cache','target','logs') for part in rel.parts):continue
        if rel.parts[0] not in DIRS and str(rel) not in FILES:continue
        if p.is_symlink():raise ValueError('Symlinks are not allowed in the release')
        if p.suffix in ('.pyc','.log','.zip') or p.name=='.user.yml':continue
        if rel.parts[0]=='demo' and p.suffix in ('.pdf','.xlsx','.csv') and p.name not in ('malformed.csv',):
            kind='wages' if p.name=='corrected_june_wages.csv' else None
            out=extract(p,kind)
            if out.provenance!='SYNTHETIC':raise ValueError(f'Non-synthetic data: {rel}')
        allowed.append((p,rel))
    required={'app.py','facility/cli.py','facility/extract.py','requirements.lock','compose.yml','Dockerfile','Dockerfile.airflow','dags/monthly_workforce.py','sql/schema.sql','dbt/dbt_project.yml','dbt/profiles.yml','config/internal.env.example'}
    missing=required-{str(rel) for _,rel in allowed}
    if missing:raise ValueError('Required release files missing: '+', '.join(sorted(missing)))
    destination=Path(destination).resolve();destination.parent.mkdir(parents=True,exist_ok=True)
    hashes={str(rel):hashlib.sha256(p.read_bytes()).hexdigest() for p,rel in allowed}
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as z:
        for p,rel in allowed:z.write(p,'workforce-payroll-data-platform/'+str(rel))
        z.writestr('workforce-payroll-data-platform/RELEASE_MANIFEST.json',json.dumps(hashes,indent=2))
    print(f'{len(allowed)} files packaged; {destination.stat().st_size} bytes')
    return destination
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('destination');args=p.parse_args();package(args.destination)
