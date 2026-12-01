"""Install only this read-only market worker into the user's launchd domain."""
import gzip,json,os,plistlib,shutil,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
HOME=Path.home()/'Library/Application Support/KD-Mobile-Alerts'
RUNTIME=HOME/'runtime'
LABEL='cc.kd.mobile-alerts'

def install():
    os.umask(0o077)
    HOME.mkdir(parents=True,exist_ok=True,mode=0o700)
    modules={
        'a_share_cockpit':['__init__','market','market_time','market_worker','breadth','intraday'],
        'data_sources':['dated_industry','eastmoney_breadth_client'],
        'apps/kd-mobile-alerts':['public_market','market','engine','monitor','positions','patterns','message_detail','close_review','focus','world','global_tape','news_feed','watch_updates'],
    }
    for rel,names in modules.items():
        target=RUNTIME/rel;target.mkdir(parents=True,exist_ok=True)
        for name in names:
            file=ROOT/rel/(name+'.py')
            shutil.copy2(file,target/file.name)
    shutil.copy2(HERE/'seed.json',RUNTIME/'apps/kd-mobile-alerts/seed.json')
    (HOME/'research-workspace.json').write_text(json.dumps(str(ROOT)))
    # Bootstrap verified dated board pools; the service adds future close snapshots.
    folder=RUNTIME/'board-history';folder.mkdir(exist_ok=True)
    source=ROOT/'data/research/kd-mode-year-20261128/raw/limit_list_d'
    for archive in sorted(source.glob('*.json.gz'))[-15:]:
        day=archive.name.split('.')[0]
        with gzip.open(archive,'rt') as inp:rows=json.load(inp)
        if all(r['trade_date']==day for r in rows):
            (folder/(day+'.json')).write_text(json.dumps(rows,ensure_ascii=False))
    # Runtime only consumes public TLS endpoints.
    private=RUNTIME/'.env.local'
    if private.exists():private.unlink()
    module=RUNTIME/'apps/kd-mobile-alerts'
    jobs=[
        (LABEL,[sys.executable,str(module/'monitor.py'),'poll'],60),
        (LABEL+'.focus',[sys.executable,str(module/'focus.py')],15),
        (LABEL+'.tape',[sys.executable,str(module/'world.py'),'tape'],60),
        (LABEL+'.news',[sys.executable,str(module/'world.py'),'news'],20),
        (LABEL+'.awake',['/usr/bin/caffeinate','-s'],None),
    ]
    gui='gui/'+str(os.getuid())
    for label,args,interval in jobs:
        agent=Path.home()/'Library/LaunchAgents'/(label+'.plist')
        agent.parent.mkdir(exist_ok=True)
        settings=dict(Label=label,ProgramArguments=args,WorkingDirectory=str(RUNTIME),
                      RunAtLoad=True,ProcessType='Background',StandardErrorPath=str(HOME/(label+'.log')))
        if interval:settings['StartInterval']=interval
        else:settings['KeepAlive']=True
        agent.write_bytes(plistlib.dumps(settings))
        if subprocess.run(['launchctl','print',gui+'/'+label],capture_output=True).returncode==0:
            subprocess.run(['launchctl','bootout',gui+'/'+label],check=True)
        subprocess.run(['launchctl','bootstrap',gui,str(agent)],check=True)
if __name__=='__main__':install()
