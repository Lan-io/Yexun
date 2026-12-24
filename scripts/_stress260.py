"""Temporary (LAN-260): why Chromium gives up on a style sheet with ERR_TOO_MANY_RETRIES."""
import json, os, sys, tempfile, time, collections, shutil
from pathlib import Path
R=Path(__file__).resolve().parents[1]; sys.path[:0]=[str(R/'src'),str(R/'tests')]
os.environ.setdefault('AION_BROWSER','chromium')
import test_lan260_browsers as t
from test_lan218_web_stack import web_stack
from aion.cockpit import api as cockpit
from aion.demo.sample import build_sample_dataset
T=Path(tempfile.mkdtemp()); root=T/'root'
build_sample_dataset(root,days=3,today=t.TODAY,fictional_configs=True); (root/'DEMO_MANIFEST.json').unlink(); shutil.copytree(R/'frontend/dist',root/'frontend/dist')
srv=cockpit.serve(root,port=0,program_root=root); web=T/'web'; web.mkdir()
SECS=float(os.environ.get('SECS','70'))
with web_stack(web,srv,rate='900r/s') as start, t.sync_api.sync_playwright() as p:
    site=f"https://127.0.0.1:{start('accounts')}"
    login=[None]
    for flags in ([],['--ignore-certificate-errors']):
        log=T/f'net{len(flags)}.json'
        b=p.chromium.launch(channel='msedge' if t.BROWSER=='msedge' else None,args=[*flags,f'--log-net-log={log}'])
        if not login[0]:
            c=b.new_context(ignore_https_errors=True);g=c.new_page();g.goto(site+'/_gate/');g.get_by_label('用户名').fill('boss');g.get_by_label('密码').fill(t.PW);g.get_by_role('button',name='登录').click();g.wait_for_url('**/deck');login[0]=c.storage_state();c.close()
        n=bad=0;end=time.time()+SECS
        while time.time()<end and bad<3:
            c=b.new_context(ignore_https_errors=True,storage_state=login[0]);g=c.new_page();f=[]
            g.on('requestfailed',lambda r:f.append((r.failure,r.url)))
            g.goto(site+'/next/backups');g.wait_for_load_state('networkidle');n+=1
            f=[x for x in f if 'ABORTED' not in x[0]]
            if f: bad+=1;print('FAILED',n,f)
            c.close()
        b.close();print('flags',flags,'pages',n,'bad',bad)
        d=json.loads(log.read_text()); C=d['constants']; ET={v:k for k,v in C['logEventTypes'].items()}; NE={v:k for k,v in C['netError'].items()}; ST={v:k for k,v in C['logSourceType'].items()}
        ev=collections.defaultdict(list)
        for e in d['events']: ev[e['source']['id']].append(e)
        hit=[i for i,x in ev.items() if any((e.get('params')or{}).get('net_error')==-375 for e in x)]
        for i in hit[:2]:
            print('SOURCE',i,ST[ev[i][0]['source']['type']],len(ev[i]))
            seen=collections.Counter()
            for k,e in enumerate(ev[i]):
                name=ET[e['type']]; par=e.get('params') or {}; seen[(name,NE.get(par.get('net_error')))]+=1
                if k<70: print('  ',e['time'],e['phase'],name,json.dumps(par)[:230])
            print('  COUNTS',seen.most_common(25))
        print('sockets by error',collections.Counter((ST[e['source']['type']],ET[e['type']],NE.get(e['params']['net_error'])) for x in ev.values() for e in x if (e.get('params')or{}).get('net_error')).most_common(15))
