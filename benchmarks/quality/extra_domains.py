"""More held-out synthetic boundary and transformation checks, using no developer fixtures."""
from pathlib import Path
import hashlib,json,os,random,sys,tempfile
from collections import Counter
from copy import deepcopy
D=Path(__file__).resolve().parent
CURRENT=D.parents[1]/'codeverify-stepcode'
LEGACY=Path(os.environ.get("CV_LEGACY_CORE","missing")).resolve()
if not __debug__: raise SystemExit("Enable assertions")
MODE=sys.argv[1] if len(sys.argv)>1 else "new"
assert MODE in ('old','new')
SRC=CURRENT if MODE=='new' else LEGACY
assert (SRC/'portable.py').is_file(), 'Set CV_LEGACY_CORE to the trusted 0.13.1 codeverify-stepcode folder'
sys.path.insert(0,str(SRC))
import portable as cv
def wire(data):
 return json.dumps(data,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
def sha(text):
 return hashlib.sha256(text.encode('utf-8')).hexdigest()
def samples(seed):
 rng=random.Random(seed)
 size=rng.randrange(3,10)
 # API
 call=dict(method='POST',path='/order/create',key=f"job{seed}",status=201,body={'commit':True})
 repeats=[deepcopy(call) for _ in range(size)]
 e=dict(requests=repeats,effects=[seed],max_ms=301)
 x=dict(requests=[dict(v,ms=rng.randrange(30,300)) for v in repeats],readback=[seed])
 x['requests'][0]['ms']=301
 yield 'api',e,x,'pass','ok'
 yield 'api',e,{'requests':x['requests']},'review','readback_absent'
 z=deepcopy(x);del z['requests'][1]['ms']
 yield 'api',e,z,'review','missing_measurement'
 z=deepcopy(x);z['requests'][-1]['ms']=302
 yield 'api',e,z,'fail','slow'
 z=deepcopy(x);z['requests'][2]['body']['commit']=1
 yield 'api',e,z,'fail','integer_is_not_true'
 # Automation
 packet={f'control_{i}':{'qty':rng.randrange(1,1000),'posted':True} for i in range(size)}
 receipts=[dict(id=k,result='done') for k in packet]
 rng.shuffle(receipts)
 e=dict(targets=packet);x=dict(receipts=receipts, readback=packet)
 yield 'automation',e,x,'pass','ok'
 yield 'automation',e,dict(receipts=receipts),'review','missing_readback'
 z=deepcopy(x);z['receipts'][0]['result']='queued'
 yield 'automation',e,z,'fail','not_done'
 z=deepcopy(x);z['receipts'][1]=receipts[-1]
 yield 'automation',e,z,'fail','duplicate'
 z=deepcopy(x);z['readback']['control_1']['posted']=1
 yield 'automation',e,z,'fail','boolean_change'
 # Backup
 files={f'副本/{i:03}.wav':dict(bytes=50+i,sha256=sha(str(i+seed))) for i in range(size)}
 selected=rng.sample(list(files),2)
 e=dict(files=files,restore=selected)
 x=dict(remote=files,restored={k:files[k] for k in selected})
 yield 'backup',e,x,'pass','ok'
 yield 'backup',e,dict(remote=files),'review','no_restore'
 z=deepcopy(x);z['restored'][selected[0]]=dict(z['restored'][selected[0]],sha256=sha('replacement'))
 yield 'backup',e,z,'fail','changed_restore'
 z=deepcopy(x);del z['remote'][selected[0]]
 yield 'backup',e,z,'fail','missing_remote'
 z=deepcopy(x);z['remote']['副本/long.wav']=files[selected[0]]
 yield 'backup',e,z,'fail','extra_remote'
 # Manufacture
 h=rng.randrange(5200,6500)
 e=dict(size_um=[42000,18000,h],tolerance_um=10,min_wall_um=401,probes=[[22,500],[500,700]],unit='mm')
 x=dict(size_um=[42010,17990,h+10],walls_um=[h+10,401])
 yield 'manufacture',e,x,'pass','ok'
 yield 'manufacture',e,dict(x,walls_um=[h+11,401]),'fail','physical_bound'
 yield 'manufacture',e,dict(x,walls_um=[h-10,400]),'fail','under_minimum'
 yield 'manufacture',e,dict(x,walls_um=[h]),'fail','missing_probe'
 yield 'manufacture',e,dict(x,size_um=[41989,18000,h]),'fail','dimension'
 # Media
 duration=rng.randrange(3200,8500)
 e=dict(duration_ms=duration,tolerance_ms=5,max_black_ms=duration+50,max_silence_ms=duration+50,subtitles=True)
 x=dict(duration_ms=duration+5,silence_ms=duration+5,black_ms=0,subtitles=[[0,130],[130,duration+5]])
 yield 'media',e,x,'pass','ok'
 yield 'media',e,{k:v for k,v in x.items() if k!='black_ms'},'review','black_unmeasured'
 yield 'media',e,dict(x,subtitles=[]),'fail','empty_caption'
 yield 'media',e,dict(x,subtitles=[[0,131],[130,duration+5]]),'fail','overlap'
 yield 'media',e,dict(x,black_ms=duration+6),'fail','impossible_black'
 # Knowledge
 header=f'🔷第{seed}份变更单，'
 body='转运到西岸前重新检查'
 sources={'知识':header+body}
 e=dict(sources={'知识':dict(date='2026-12-13',sha256=sha(sources['知识']))},claims={'Q':'知识'},earliest='2026-12-13')
 x=dict(sources=sources,claims=[dict(id='Q',source='知识',quote=body,start=len(header))])
 yield 'knowledge',e,x,'pass','ok'
 yield 'knowledge',e,dict(x,sources={}), 'fail','missing_source'
 yield 'knowledge',e,dict(x,claims=[]),'fail','omission'
 yield 'knowledge',e,dict(x,claims=x['claims']*2),'fail','duplicate_citation'
 yield 'knowledge',e,dict(x,claims=[dict(x['claims'][0],start=len(header)+1)]),'fail','unicode_offset'
 # Release
 release={str(i)+'.json':sha(str(seed+i)) for i in range(size)}
 e=dict(version=f'1.{size}.0',files=release,dependencies={'runtime':'1.0.4'},launch=True)
 x=dict(version=e['version'],files=release,dependencies=e['dependencies'],launch={'version':e['version'],'exit':0})
 yield 'release',e,x,'pass','ok'
 yield 'release',e,{k:v for k,v in x.items() if k!='launch'},'review','no_launch'
 yield 'release',e,{k:v for k,v in x.items() if k!='dependencies'},'review','no_dependency_list'
 yield 'release',e,dict(x,launch=dict(version=e['version'],exit=1)),'fail','launch_failed'
 yield 'release',e,dict(x,files={}), 'fail','empty_members'
def main():
 totals=Counter();problems=Counter();matrix=Counter();first=[];seed=22647377
 for i in range(24):
  for domain,expect,obj,goal,why in samples(seed+19*i):
   rules=dict(audit=dict(domain=domain,expect=expect))
   raw=wire(obj);p=Path("inspection.json");p.write_bytes(raw)
   prior='pass' if goal!='pass' else 'fail'
   r=cv.run([p.name],rules,independent=prior,reviewer='step-5')
   assert p.read_bytes()==raw
   totals['cases']+=1
   matrix[goal+'/'+str(r.get('supplemental'))]+=1
   if r.get('supplemental')!=goal:
    problems[domain+':'+why]+=1
    if len(first)<5:first.append([domain,why,r['summary']])
   if r.get('supplemental') in ('pass','fail') and prior!=r['supplemental']:
    totals['conflicts']+=1
    if r.get('secondary',{}).get('status')!=r['supplemental']:problems['secondary']+=1
   if goal=='pass' and MODE=='new':
    from cv_checks import audit_core,domains
    # Reparse the wire data exactly as the plugin does. Python generator aliases
    # such as a single metadata object reused for two paths do not exist in JSON.
    obj=json.loads(raw)
    report=audit_core.Report()
    domains.CHECKS[domain](report,expect,obj)
    plan=audit_core.select_probes(report.probes);acts=r['items'][0]['details']['mutations']
    if len(plan)!=acts.get('generated'):problems['probe_coverage']+=1
    for (label,path,replacement),observed in zip(plan,acts['cases']):
     edited=deepcopy(obj);loc=edited
     for key in path[:-1]:loc=loc[key]
     loc[path[-1]]=deepcopy(replacement)
     trial=audit_core.Report();domains.CHECKS[domain](trial,expect,edited)
     full=[row['check'] for row in trial.records if row['status']=='fail']
     totals['full_rechecks']+=1
     if not full or observed['outcome']!='caught' or observed['detected_by']!=full[:5]:
      problems[domain+':full']+=1
      if len(first)<5:first.append([domain,label,observed['outcome'],observed['detected_by'],full[:5]])
 return dict(seed=seed,version=cv.VERSION,counts=totals,issues=problems,confusion=matrix,examples=first)
with tempfile.TemporaryDirectory() as td:
 os.chdir(td)
 out=main()
 os.chdir(D)
print(json.dumps(out,ensure_ascii=False,indent=2))
