import argparse,json
from pathlib import Path
from .config import Settings,ROOT
from .warehouse import init,query,add_site
from .pipeline import preview,approve,run_batch,discover,restart,stage
from .demo import generate

def main():
    p=argparse.ArgumentParser(description='Monthly workforce pipeline');sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('discover');sub.add_parser('init');sub.add_parser('status');sub.add_parser('worker')
    g=sub.add_parser('generate');g.add_argument('--output',default=str(ROOT/'demo'));g.add_argument('--no-forms',action='store_true')
    up=sub.add_parser('preview');up.add_argument('files',nargs='+');up.add_argument('--month',required=True);up.add_argument('--site',required=True);up.add_argument('--type');up.add_argument('--confirm-site',action='store_true')
    ap=sub.add_parser('approve');ap.add_argument('batch');ap.add_argument('--reviewer',required=True);ap.add_argument('--note',required=True);ap.add_argument('--aliases',type=Path)
    for command in ('run','restart'):
        x=sub.add_parser(command);x.add_argument('batch')
    x=sub.add_parser('stage');x.add_argument('batch');x.add_argument('name')
    x=sub.add_parser('add-site');x.add_argument('site');x.add_argument('client');x.add_argument('--description',required=True);x.add_argument('--alias',action='append',default=[])
    args=p.parse_args();s=Settings.load()
    if args.command=='discover':print(json.dumps(discover(s)))
    elif args.command=='init':init(s);print('Database initialized')
    elif args.command=='generate':print(json.dumps(generate(args.output,not args.no_forms),indent=2))
    elif args.command=='preview':print(preview(args.files,args.month,args.site,s,{Path(f).name:args.type for f in args.files},args.confirm_site))
    elif args.command=='approve':approve(args.batch,args.reviewer,args.note,json.loads(args.aliases.read_text()) if args.aliases else {},s);print('Approval recorded')
    elif args.command=='run':run_batch(args.batch,s);print('Published')
    elif args.command=='restart':restart(args.batch,s);print('Queued for restart')
    elif args.command=='stage':stage(args.batch,args.name,s)
    elif args.command=='worker':
        for bid in discover(s):run_batch(bid,s)
    elif args.command=='status':print(json.dumps(query('SELECT id,period,site,status,stage,error FROM ops.batches ORDER BY created_at DESC',settings=s),default=str,indent=2))
    elif args.command=='add-site':add_site(args.site,args.client,args.description,args.alias,s)
if __name__=='__main__':main()
