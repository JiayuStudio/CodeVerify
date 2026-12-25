"""Reproducible synthetic regression checks. Run with python -IB holdout.py [old | new]."""
from collections import Counter
from copy import deepcopy
import hashlib,io,json,os,random,sys,tempfile
from pathlib import Path
D=Path(__file__).resolve().parent
CURRENT=D.parents[1]/'codeverify-stepcode'
LEGACY=Path(os.environ.get("CV_LEGACY_CORE","missing")).resolve()
if not __debug__: raise SystemExit("Enable assertions")
SEED=806859733
MODE=sys.argv[1] if len(sys.argv)>1 else 'new'
assert MODE in ('old','new')
SRC=CURRENT if MODE=='new' else LEGACY
assert (SRC/'portable.py').is_file(), 'Set CV_LEGACY_CORE to the trusted 0.13.1 codeverify-stepcode folder'
sys.path.insert(0,str(SRC))
import portable as cv
def wire(x):
 return json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
def checksum(x):return hashlib.sha256(wire(x)).hexdigest()
def book(seed):
 rand=random.Random(seed)
 raw=[];posted=[]
 for idx in range(rand.randint(3,18)):
  session=idx//3
  issue=('场馆A-'+str(session)) if session%2 else 100000+session
  ticket=idx%3
  net=rand.randrange(-80000,200000)
  st=rand.choice([True,False,None])
  raw.append(dict(ref=issue,row=ticket,cents=net,closed=st))
  posted.append(dict(refNo=issue,seq=ticket,minor=net,done=st,ignored="OK"))
 rand.shuffle(raw);rand.shuffle(posted)
 return raw,posted
def ledger_variants(seed):
 original,target=book(seed)
 def pair(label='valid', edit=lambda x:None,src=None):
  t=deepcopy(target);edit(t)
  return label,(src if src is not None else original),t
 yield pair()
 yield pair('ignored',lambda x:x[0].update(ignored=1))
 yield pair('change',lambda x:x[0].update(minor=target[0]['minor']+1))
 yield pair('compensation',lambda x:[x[0].update(minor=target[0]['minor']+1),x[-1].update(minor=target[-1]['minor']-1)])
 yield pair('omitted',lambda x:x.pop(2))
 yield pair('duplicate',lambda x:x.append(x[0]))
 yield pair('duplicate_changed',lambda x:x.append(dict(x[0],minor=x[0]['minor']+1)))
 yield pair('constant_length',lambda x:x.__setitem__(0,x[1]))
 yield pair('new_unapproved',lambda x:x.append(dict(x[0],seq=909)))
 yield pair('wrong_type_key',lambda x:x[0].update(seq=str(x[0]['seq'])))
 yield pair('bool_key',lambda x:x[0].update(seq=False))
 yield pair('incomplete',lambda x:x[0].pop('done'))
 yield pair('coercion',lambda x:x[0].update(done=int(bool(x[0]['done']))))
 yield pair('missing_id',lambda x:x[0].pop('refNo'))
 yield pair('nonrow',lambda x:x.append('N/A'))
 yield pair('missing_source_key',src=[*original,{'row':1}])
 yield pair('duplicate_source',src=original+[dict(original[0])])
 yield pair('missing_source_column',src=[*original[1:],{k:v for k,v in original[0].items() if k!='cents'}])
 yield pair('empty',lambda x:x.clear())
 yield pair('empty_both',lambda x:x.clear(),src=[])
def expected(source,target):
 # Standalone oracle: compare immutable bags of JSON tuples with strict type tags.
 def typed(a):return type(a).__name__,a
 approved=set()
 for s in source:
  if not {'ref','row','cents','closed'}<=s.keys():return 'review'
  k=tuple(map(typed,(s['ref'],s['row'])))
  if k in approved:return 'review'
  approved.add(k)
 orig=Counter(tuple(map(typed,[s[k] for k in ('ref','row','cents','closed')])) for s in source)
 try:current=Counter(tuple(map(typed,[t[k] for k in ('refNo','seq','minor','done')])) for t in target)
 except (KeyError,TypeError):return 'fail'
 return 'pass' if orig==current else 'fail'
def configure(seed,source,target):
 rules={'keys':{'ref':'refNo','row':'seq'},'fields':{'cents':'minor','closed':'done'}}
 if seed%2:
  rules['expect']=source
  data=target
 else:
  rules['expect_sha256']=checksum(source)
  data={'baseline':source,'observed':target}
 return {'reconcile':rules},data
def subject(rules,actual,**kw):
 a=wire(actual);b=wire(rules)
 inp.write_bytes(a)
 res=cv.run([inp.name],rules,**kw)
 assert inp.read_bytes()==a and wire(rules)==b
 return res
def records():
 totals=Counter();problems=Counter();diag=Counter();examples=[]
 for i in range(64):
  seed=SEED+i
  for label,src,rows in ledger_variants(seed):
   goal=expected(src,rows)
   hist=cv.report.History();before={}
   for reverse in (False,True):
    rt=list(reversed(rows)) if reverse else rows
    rules,data=configure(seed,src,rt)
    prior='pass' if goal!='pass' else 'fail'
    a=subject(rules,data,independent=prior,reviewer='step-5')
    totals[goal]+=1
    if a.get('supplemental')!=goal:problems['object_status']+=1
    if a.get('independent')!=prior:problems['prior']+=1
    if goal!='review':
     totals['hard_conflicts']+=1
     if a.get('secondary',{}).get('status')!=goal:problems['confirm']+=1
     if not a['report']['conflict']:problems['missing_conflict']+=1
    if goal=='pass':
     probes=a['items'][0]['details']['mutations']
     totals['mutants']+=probes.get('generated',0)
     totals['caught']+=probes.get('caught',0)
     if probes.get('generated')!=probes.get('caught'):problems['mutants']+=1
    if i<4:
     plan=dict(reviewer='step-5',files={'record':dict(name=inp.name,rules=rules,independent=prior)},groups={'posted':['record']})
     project=cv.project(io.BytesIO(wire(plan)))
     totals['project_runs']+=1
     if project.get('files',{}).get('record',{}).get('status')!=goal:problems['project status']+=1
     if goal!='review' and project['files']['record'].get('secondary',{}).get('status')!=goal:problems['project confirm']+=1
    if reverse:
     totals['permutations']+=1
    receipt=subject(rules,data,history=hist)
    detail=receipt['items'][0]['details'].get('differences')
    if reverse and before!=detail:
     diag['order:'+label]+=1
     if len(examples)<2:examples.append([i,label,before,detail])
    if reverse and receipt['report']['changes']['fixed']:
     diag['false_repair:'+label]+=1
    before=detail
  for mutation in ['missing_source','missing_target','wrong_source']:
   source,target=book(seed)
   rules,data=configure(0,source,target)
   if mutation=='missing_source':del data['baseline']
   if mutation=='missing_target':del data['observed']
   if mutation=='wrong_source':data['baseline'][0]['row']+=1
   a=subject(rules,data,independent="pass",reviewer="step-5")
   totals['missing_or_untrusted']+=1
   if a.get('status')!='review':problems['insufficient:'+mutation]+=1
 return dict(totals=totals,problems=problems,diagnostic_issues=diag,diagnostic_examples=examples)
def datasets(seed):
 rand=random.Random(seed)
 n=rand.randrange(3,10)
 # Realistic rotating inventory and operator flow.
 events=[];plan=[];cash=12309
 for j in range(n*2):
  change=rand.randrange(-200,400);cash+=change
  spec=dict(id=f'EV{seed}-{j}',delta=change);plan.append(spec)
  events.append(dict(**spec,tick=j,balance=cash))
 game=dict(initial=12309,cap=100000,events=plan)
 yield 'game',game,dict(events=events,save=cash),'pass','complete'
 yield 'game',game,dict(events=events),'review','no_save'
 yield 'game',game,dict(events=[],save=cash),'fail','empty_deposit'
 bad=deepcopy(events);bad[-2]['tick']=0
 yield 'game',game,dict(events=bad,save=cash),'fail','time'
 graph={'k'+str(j):dict(box=[j*8,100,7,30],font=14,color='#aa00ff') for j in range(n)}
 layout={k:dict(v,top=True) for k,v in graph.items()}
 design=dict(nodes=graph,viewport=[480,640],tolerance=1)
 yield 'ui',design,dict(nodes=layout,viewport=[480,640]),'pass','complete'
 varied=deepcopy(layout);varied['k1']['color']='#A0F'
 yield 'ui',design,dict(nodes=varied,viewport=[480,640]),'pass','css_equivalence'
 varied=deepcopy(layout);varied['k1']['top']=False
 yield 'ui',design,dict(nodes=varied,viewport=[480,640]),'fail','blocked'
 varied=deepcopy(layout);del varied['k1']['top']
 yield 'ui',design,dict(nodes=varied,viewport=[480,640]),'review','no_visibility'
 values={f'DB{j}':rand.randrange(-200,400) for j in range(n)}
 rows=[dict(id=k,cents=v) for k,v in values.items()]
 rand.shuffle(rows)
 ledger=dict(amounts=values); valid=dict(rows=rows,total=sum(values.values()),formula=f'SUM(B2:B{1+n})')
 yield 'ledger',ledger,valid,'pass','complete'
 yield 'ledger',ledger,dict(valid,formula=f'=SuM(b$2 : $B{1+n})'),'pass','equiv_formula'
 yield 'ledger',ledger,dict(valid,formula=f'=SuM(B2:B{n})'),'fail','short_formula'
 shifted=deepcopy(rows);shifted[1]['cents']+=1;shifted[-1]['cents']-=1
 yield 'ledger',ledger,dict(valid,rows=shifted),'fail','compensated'
 master=dict(teams=dict(key='id',before=[dict(id=i,tier='first') for i in range(n)]),
             jobs=dict(key='id',before=[dict(id=i,team=i,units=50+i) for i in range(n)],update=[dict(id=n-1,units=460)]))
 policy=dict(tables=master,links=[['jobs','team','teams']],retry=True,rollback=True)
 pre={k:r['before'] for k,r in master.items()};after=deepcopy(pre);after['jobs'][-1]['units']=460
 post=deepcopy(after);rand.shuffle(post['teams']);rand.shuffle(post['jobs'])
 yield 'database',policy,dict(tables=post,retry=after,rollback=pre),'pass','complete'
 yield 'database',policy,dict(tables=after,rollback=pre),'review','no_retry'
 yield 'database',policy,dict(tables=after,retry=pre,rollback=pre),'fail','stale_retry'
 orphan=deepcopy(after);orphan['jobs'][1]['team']=n+1
 yield 'database',policy,dict(tables=orphan,retry=after,rollback=pre),'fail','orphan'
 op=[dict(action='fill',target='tier',result='basic'),dict(action='submit',target='confirm',result='ok')]
 confirmed=dict(level=n,job=f'pub{seed}'); flow=dict(steps=op,saved=confirmed)
 yield 'flow',flow,dict(events=op,reopened=confirmed),'pass','complete'
 yield 'flow',flow,dict(events=op),'review','unmeasured'
 yield 'flow',flow,dict(events=op+[op[-1]],reopened=confirmed),'fail','duplicate_commit'
 yield 'flow',flow,dict(events=op,reopened=dict(confirmed,level=n-1)),'fail','stale'
def recovery():
 totals=Counter();issues=Counter();first=[];states=Counter()
 for i in range(24):
  for dom,rules,obj,goal,why in datasets(SEED+1009*i):
   policy=dict(audit=dict(domain=dom,expect=rules))
   prior='pass' if goal!='pass' else 'fail'
   got=subject(policy,obj,independent=prior,reviewer='step-5')
   states[(goal,got.get('supplemental'))]+=1
   totals['n']+=1
   if got.get('supplemental')!=goal:issues[dom+':'+why]+=1
   if got.get('supplemental') in {'pass','fail'} and prior!=got.get('supplemental'):
    totals['conflicts']+=1
    if got.get('secondary',{}).get('status')!=got['supplemental']:issues['secondary_disagreement']+=1
   if goal=='pass':
    again=subject(policy,obj)
    if again['status']!=got.get('supplemental'):issues['cached_decision_changed']+=1
    if again['items'][0]['details'].get('reused'):totals['cache_hits']+=1
    if MODE=='new':
     # Independently replay each proposed edit on a deep copy. Compare to the new incremental replay.
     from cv_checks import audit_core,domains
     spec=domains.CHECKS[dom]
     first_pass=audit_core.Report()
     spec(first_pass,rules,obj)
     planned=audit_core.select_probes(first_pass.probes)
     raw=got['items'][0]['details']['mutations']
     if raw['generated']!=len(planned):issues['generation_mismatch']+=1
     for (label,path,v),rec in zip(planned,raw['cases']):
      edited=deepcopy(obj);loc=edited
      for key in path[:-1]:loc=loc[key]
      loc[path[-1]]=deepcopy(v)
      replay=audit_core.Report()
      spec(replay,rules,edited)
      totals['full_rechecks']+=1
      failures=[r['check'] for r in replay.records if r['status']=='fail']
      if not failures or rec['outcome']!='caught' or rec['detected_by']!=failures[:5]:
       issues['mutation:'+dom]+=1
       if len(first)<4:first.append([dom,label,path,failures[:5],rec['detected_by']])
 return dict(counts=totals,issues=issues,confusion={a+'/'+b:n for (a,b),n in states.items()},examples=first)
with tempfile.TemporaryDirectory() as td:
 os.chdir(td);inp=Path('invoice.json')
 outcomes=dict(seed=SEED,version=cv.VERSION,audit=recovery())
 if MODE=='new':outcomes['reconcile']=records()
 os.chdir(D)
print(json.dumps(outcomes,ensure_ascii=False,indent=2))
