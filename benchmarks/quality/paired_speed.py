"""Single-process public check timings per tree. Alternate AB/BA in separate interpreters.
Each measured call reads a different authorized packet. Execution excludes setup and imports.
"""
from pathlib import Path
import os,sys,hashlib,json,tempfile,time,statistics,subprocess
D=Path(__file__).resolve().parent
CURRENT=D.parents[1]/'codeverify-stepcode'
LEGACY=Path(os.environ.get("CV_LEGACY_CORE","missing")).resolve()
if not __debug__: raise SystemExit("Enable assertions")
def wire(o):return json.dumps(o,sort_keys=True,separators=(',',':')).encode()
def sample(domain,t):
 if domain=='ui':
  nodes={f'control_{i}':dict(box=[i%20*40,i//20*31,34,27],font=12,color='#112233') for i in range(400)}
  nodes['control_30']['font']=15+t
  return dict(nodes=nodes,viewport=[900,720],tolerance=1),dict(nodes={k:dict(v,top=True) for k,v in nodes.items()},viewport=[900,720])
 if domain=='game':
  events=[dict(id=f'e_{t}_{i}',delta=1 if i%3!=1 else -1) for i in range(800)]
  money=25;seen=[]
  for i,one in enumerate(events):
   money+=one['delta'];seen.append(dict(**one,tick=i,balance=money))
  return dict(initial=25,events=events,cap=100000),dict(events=seen,save=money)
 if domain=='database':
  before={f'item_{k}':[dict(id=j,bucket=j%5,qty=3+k+t) for j in range(130)] for k in range(10)}
  policy={k:dict(key='id',before=rows,update=[dict(id=0,qty=10000+t)]) for k,rows in before.items()}
  after={k:[dict(rows[0],qty=10000+t),*rows[1:]] for k,rows in before.items()}
  links=[[f'item_{i}','bucket','item_0'] for i in range(1,10)]
  return dict(tables=policy,links=links,retry=True,rollback=True),dict(tables=after,retry=after,rollback=before)
 if domain=='ledger':
  amounts={str(i):i+t for i in range(800)}
  return dict(amounts=amounts),dict(rows=[dict(id=i,cents=v) for i,v in amounts.items()],total=sum(amounts.values()),formula='SUM(B2:B801)')
 raise ValueError
def one(mode,offset,repeats):
 src=CURRENT if mode=='new' else LEGACY
 assert (src/'portable.py').is_file(), 'Set CV_LEGACY_CORE to the trusted 0.13.1 codeverify-stepcode folder'
 sys.path.insert(0,str(src))
 import portable as cv
 results=[]
 for i in range(-1,repeats):
  for domain in ['ui','database','game','ledger']:
   e,x=sample(domain,offset+i)
   raw=wire(dict(baseline=e,observed=x))
   path=Path('bench.json')
   path.write_bytes(raw)
   rules=dict(audit=dict(domain=domain,expect_sha256=hashlib.sha256(wire(e)).hexdigest()))
   timer=time.perf_counter_ns();clk=time.process_time_ns()
   z=cv.run([path.name],rules)
   cpu=(time.process_time_ns()-clk)/1e6;elapsed=(time.perf_counter_ns()-timer)/1e6
   d=z['items'][0]['details'];m=d.get('mutations',{})
   assert not d.get('reused') and z['status']=='pass' and m['caught']==m['generated'],(domain,z['summary'])
   assert path.read_bytes()==raw
   if i>=0:results.append(dict(run=offset+i,domain=domain,tree=mode,version=cv.VERSION,snapshot=hashlib.sha256(raw).hexdigest(),wall_ms=round(elapsed,4),cpu_ms=round(cpu,4),generated=m['generated'],checks=len(d['records'])))
 return results
def run():
 all_rows=[];out={}
 for offset,order in [(1,('old','new')),(6,('new','old'))]:
  for mode in order:
   raw=subprocess.check_output([sys.executable,'-IB',str(Path(__file__).resolve()),mode,str(offset),'5'],cwd=D)
   all_rows+=json.loads(raw)
 for dom in ('ui','database','game','ledger'):
  old,new=[sorted([x for x in all_rows if x['domain']==dom and x['tree']==a],key=lambda x:x['run']) for a in ('old','new')]
  assert len(old)==len(new)==10
  assert len(set(x['snapshot'] for x in old))==10
  assert all(a['snapshot']==b['snapshot'] and a['generated']==b['generated'] for a,b in zip(old,new))
  r={'pairs':len(old),'mutants_each':old[0]['generated'],'checks_before':old[0]['checks'],'checks_after':new[0]['checks']}
  for field in ('wall_ms','cpu_ms'):
   pre=statistics.median(x[field] for x in old);post=statistics.median(x[field] for x in new)
   r[field]={'old_median':round(pre,3),'new_median':round(post,3),'median_change_pct':round((post/pre-1)*100,2),
             'faster_pairs':sum(b[field]<a[field] for a,b in zip(old,new))}
  out[dom]=r
 return {'summary':out,'raw':all_rows}
if len(sys.argv)>1:
 with tempfile.TemporaryDirectory() as td:
  os.chdir(td);results=one(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]));os.chdir(D)
else:results=run()
print(json.dumps(results,ensure_ascii=False,indent=2))
