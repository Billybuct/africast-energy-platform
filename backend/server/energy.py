"""Energy tool process boundary and isolated, owner-scoped evidence store."""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
import hashlib,json,math,os,sqlite3,subprocess,sys,threading,uuid
from .energy_attachments import MAX_BYTES_PER_PLAN,MAX_FILES_PER_PLAN,clean_attachment
from .energy_config import compare_plans,configuration_record
from .energy_modes import mode_description
from .energy_events import describe_action,describe_event,outstanding_actions,plan_events,review_state,with_text
from .energy_readiness import ACCEPTABLE_STATES,apply_acceptances,basis,clean_evidence,readiness,site_items,summarize
from .energy_review import automatic_items
from .fengyun import FengyunStore,default_root,source_usage
from .knowledge import KnowledgeBase
from .energy_review_text import describe_readiness,describe_review_item

DEFAULT_ROOT=Path(__file__).resolve().parents[2]/'research'/'energy-model'
ALLOWED_METHODS={'smart_persistence','nwp_raw','nwp_corrected','hgb','lightgbm','fengyun_blend'}
CHECK_KEYS=('equipment','fuel','water')
MAX_TEXT=1000
# A cold start (first import of the numerical stack) can take much longer than a warm calculation.
SPEC_FOLDER='energy-model'
RUN_TIMEOUT_SECONDS=90
# Overlapping requests (a second click, a comparison running) wait for their turn; only a very long wait reports busy.
QUEUE_WAIT_SECONDS=120

class SelectionConflict(Exception):
 """The plan exists but cannot be adopted, for example because it is infeasible."""

def clean_checks(checks):
 """Validate the structured site checks; None means the review recorded no checks."""
 if checks is None:return None
 if not isinstance(checks,dict) or set(checks)!=set(CHECK_KEYS) or not all(isinstance(checks[key],bool) for key in CHECK_KEYS):
  raise ValueError('Review checks must state equipment, fuel and water as booleans')
 return {key:checks[key] for key in CHECK_KEYS}

class EnergyService:
 def __init__(self,path,runner=None,root=None):
  self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
  self.root=Path(root or os.environ.get('AFRICAST_ENERGY_ROOT',DEFAULT_ROOT))
  self.python=Path(os.environ.get('AFRICAST_ENERGY_PYTHON',sys.executable))
  self.spec_path=self.root.parent/SPEC_FOLDER/'case_spec.json';self._spec_cache=None
  self.runner=runner or self._run;self.lock=threading.BoundedSemaphore(1)
  self.fengyun_reader=None  # no HDF5/NetCDF reader is part of the delivered requirements; the gate then reports reader_unavailable
  self.fengyun=FengyunStore(self.path.parent/'fengyun.sqlite3',default_root(Path(__file__).resolve().parents[1]))
  self.knowledge=KnowledgeBase(self.path.parent/'knowledge.sqlite3',self.root,Path(__file__).resolve().parents[1],self.fengyun)
  with closing(sqlite3.connect(self.path)) as db:
   db.executescript('CREATE TABLE IF NOT EXISTS energy_plans(id TEXT PRIMARY KEY, actor TEXT NOT NULL, input_hash TEXT NOT NULL, packet TEXT NOT NULL, created_at TEXT NOT NULL); CREATE TABLE IF NOT EXISTS energy_messages(id INTEGER PRIMARY KEY, actor TEXT, plan_id TEXT, conversation TEXT, question TEXT, answer TEXT, trace TEXT, mode TEXT, created_at TEXT); CREATE TABLE IF NOT EXISTS energy_reviews(id INTEGER PRIMARY KEY, actor TEXT, plan_id TEXT, input_hash TEXT, status TEXT, reviewer TEXT, note TEXT, created_at TEXT); CREATE TABLE IF NOT EXISTS energy_selections(id INTEGER PRIMARY KEY, actor TEXT NOT NULL, plan_id TEXT NOT NULL, input_hash TEXT NOT NULL, rationale TEXT NOT NULL, created_at TEXT NOT NULL); CREATE INDEX IF NOT EXISTS energy_selections_plan ON energy_selections(actor, plan_id, id); CREATE TABLE IF NOT EXISTS energy_evidence(id INTEGER PRIMARY KEY, actor TEXT NOT NULL, plan_id TEXT NOT NULL, input_hash TEXT NOT NULL, item TEXT NOT NULL, status TEXT NOT NULL, value REAL, unit TEXT, observed_at TEXT NOT NULL, supplied_by TEXT NOT NULL, reference TEXT, note TEXT, created_at TEXT NOT NULL); CREATE INDEX IF NOT EXISTS energy_evidence_plan ON energy_evidence(actor, plan_id, id); CREATE TABLE IF NOT EXISTS energy_acceptances(id INTEGER PRIMARY KEY, actor TEXT NOT NULL, plan_id TEXT NOT NULL, input_hash TEXT NOT NULL, item TEXT NOT NULL, basis TEXT NOT NULL, accepted_by TEXT NOT NULL, rationale TEXT NOT NULL, created_at TEXT NOT NULL); CREATE INDEX IF NOT EXISTS energy_acceptances_plan ON energy_acceptances(actor, plan_id, id); CREATE TABLE IF NOT EXISTS energy_plan_configs(plan_id TEXT PRIMARY KEY, actor TEXT NOT NULL, record TEXT NOT NULL, recorded_at TEXT NOT NULL); CREATE TABLE IF NOT EXISTS energy_attachments(id INTEGER PRIMARY KEY, actor TEXT NOT NULL, plan_id TEXT NOT NULL, evidence_id INTEGER NOT NULL, name TEXT NOT NULL, content_type TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, data BLOB NOT NULL, created_at TEXT NOT NULL); CREATE INDEX IF NOT EXISTS energy_attachments_plan ON energy_attachments(actor, plan_id, id);')
   self._migrate(db);db.commit()
 @staticmethod
 def _migrate(db):
  # Databases created before the structured review checks existed lack this column.
  columns={row[1] for row in db.execute('PRAGMA table_info(energy_reviews)')}
  if 'checks' not in columns:db.execute('ALTER TABLE energy_reviews ADD COLUMN checks TEXT')
  # answers record the plan, configuration and knowledge-graph versions they were written against
  if 'context' not in {row[1] for row in db.execute('PRAGMA table_info(energy_messages)')}:db.execute('ALTER TABLE energy_messages ADD COLUMN context TEXT')
 def case_spec(self):
  """Facility parameters of the case specification and a reference to the exact file used; (None,None) if unreadable."""
  try:
   stamp=self.spec_path.stat().st_mtime_ns
   if self._spec_cache and self._spec_cache[0]==stamp:return self._spec_cache[1:]
   raw=self.spec_path.read_bytes();spec=json.loads(raw.decode('utf-8'))
   if not isinstance(spec,dict):return None,None
   reference={'file':'case_spec.json','case_id':spec.get('case_id'),'version':spec.get('version'),'sha256':hashlib.sha256(raw).hexdigest()}
   self._spec_cache=(stamp,spec,reference)
   return spec,reference
  except (OSError,ValueError):return None,None
 def cases(self):
  file=self.root/'operating_windows.json'
  cases=json.loads(file.read_text(encoding='utf-8')) if file.exists() else []
  candidate=self.root/'fengyun_cases.json'
  if candidate.exists():cases.extend(json.loads(candidate.read_text(encoding='utf-8')))
  return cases
 def status(self):
  metrics=self.root/'outputs'/'energy_metrics.csv'
  return {'available':self.python.is_file() and (self.root/'runtime.py').is_file() and bool(self.cases()),'cases':self.cases(),'methods':sorted(ALLOWED_METHODS),'scope':'historical_reference','timezone':'Indian/Mahe','verification_available':(self.root/'verification.json').exists(),'report_url':'/api/energy/research','forecast_horizon_hours':48,'personal_keys':True}
 def _run(self,payload):
  if not self.lock.acquire(timeout=QUEUE_WAIT_SECONDS):raise RuntimeError('Energy tool busy; retry shortly')
  try:
   result=subprocess.run([str(self.python),str(self.root/'runtime.py')],input=json.dumps(payload),text=True,encoding='utf-8',capture_output=True,timeout=RUN_TIMEOUT_SECONDS,cwd=self.root,env={**os.environ,'PYTHONIOENCODING':'utf-8'},creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   if result.returncode!=0:raise RuntimeError('Energy calculation unavailable; retry or check data coverage')
   packet=json.loads(result.stdout)
   if 'error' in packet:raise RuntimeError('Energy calculation unavailable')
   return packet
  except subprocess.TimeoutExpired:raise RuntimeError('Energy calculation timed out; retry') from None
  except (OSError,json.JSONDecodeError):raise RuntimeError('Energy runtime unavailable; check installation') from None
  finally:self.lock.release()
 def calculate(self,actor,payload):
  cases={x['name'] for x in self.cases()}
  case=payload.get('case_id');method=payload.get('method','nwp_corrected')
  factor=float(payload.get('load_factor',1));soc=float(payload.get('initial_soc',.6))
  if case not in cases or method not in ALLOWED_METHODS or not math.isfinite(factor) or not .9<=factor<=1.5 or not math.isfinite(soc) or not .35<=soc<=.9:raise ValueError('Invalid energy scenario / 能源条件超出范围')
  inp={'case_id':case,'method':method,'load_factor':factor,'initial_soc':soc}
  _,before=self.case_spec();packet=self.runner(inp);spec,reference=self.case_spec()
  # the configuration a plan records must be the one the calculation read
  if (before or {}).get('sha256')!=(reference or {}).get('sha256'):raise RuntimeError('Facility configuration changed during the calculation; retry')
  stamp=datetime.now(timezone.utc).isoformat();pid=str(uuid.uuid4());config=configuration_record(spec,reference)
  digest=hashlib.sha256(json.dumps({'input':inp,'source':packet.get('source')},sort_keys=True).encode()).hexdigest()
  with closing(sqlite3.connect(self.path)) as db:
   db.execute('INSERT INTO energy_plans VALUES (?,?,?,?,?)',(pid,actor,digest,json.dumps(packet,ensure_ascii=False,allow_nan=False),stamp))
   if config:db.execute('INSERT INTO energy_plan_configs VALUES (?,?,?,?)',(pid,actor,json.dumps(config,ensure_ascii=False,allow_nan=False),stamp))
   db.commit()
  return self.get_plan(actor,pid)
 def list_plans(self,actor,limit=200):
  """Short rows for the caller's plans, newest first; used by the site map to show which plans relate to an object."""
  with closing(sqlite3.connect(self.path)) as db:
   rows=db.execute('SELECT p.id,p.created_at,p.packet,(SELECT COUNT(*) FROM energy_selections s WHERE s.actor=p.actor AND s.plan_id=p.id),c.record FROM energy_plans p LEFT JOIN energy_plan_configs c ON c.plan_id=p.id AND c.actor=p.actor WHERE p.actor=? ORDER BY p.created_at DESC LIMIT ?',(actor,limit)).fetchall()
  out=[]
  for pid,created,packet,selected,config in rows:
   packet=json.loads(packet);inp=packet.get('input') or {}
   out.append({'id':pid,'created_at':created,'case_id':inp.get('case_id'),'method':inp.get('method'),'quality':packet.get('quality'),'adopted':bool(selected),'configuration_version':json.loads(config).get('version') if config else None})
  return out
 def get_plan(self,actor,pid):
  with closing(sqlite3.connect(self.path)) as db:
   row=db.execute('SELECT id,input_hash,packet,created_at FROM energy_plans WHERE actor=? AND id=?',(actor,pid)).fetchone()
   reviews=db.execute('SELECT status,reviewer,note,created_at,input_hash,checks FROM energy_reviews WHERE actor=? AND plan_id=? ORDER BY id',(actor,pid)).fetchall()
   selection=db.execute('SELECT id,plan_id,input_hash,rationale,created_at FROM energy_selections WHERE actor=? AND plan_id=? ORDER BY id DESC LIMIT 1',(actor,pid)).fetchone()
   stored=db.execute('SELECT record,recorded_at FROM energy_plan_configs WHERE actor=? AND plan_id=?',(actor,pid)).fetchone()
   evidence=[self._evidence_dict(r) for r in db.execute('SELECT id,plan_id,input_hash,item,status,value,unit,observed_at,supplied_by,reference,note,created_at FROM energy_evidence WHERE actor=? AND plan_id=? ORDER BY id',(actor,pid))]
   attachments=[dict(zip(['attachment_id','evidence_id','name','content_type','size','sha256','created_at'],r)) for r in db.execute('SELECT id,evidence_id,name,content_type,size,sha256,created_at FROM energy_attachments WHERE actor=? AND plan_id=? ORDER BY id',(actor,pid))]
   acceptances=[self._acceptance_dict(r) for r in db.execute('SELECT id,plan_id,input_hash,item,basis,accepted_by,rationale,created_at FROM energy_acceptances WHERE actor=? AND plan_id=? ORDER BY id',(actor,pid))]
  if not row:raise KeyError(pid)
  packet=json.loads(row[2]);reviews=[self._review_dict(r) for r in reviews];selection=self._selection_dict(selection,packet)
  spec,spec_reference=self.case_spec();configuration=self._configuration(stored,spec_reference)
  if configuration['recorded']:spec,spec_reference={'simulation_parameters':configuration['parameters']},{'file':configuration['source_file'],'case_id':configuration['config_id'],'version':configuration['version'],'sha256':configuration['sha256']}
  items=with_text(apply_acceptances(automatic_items(packet,spec)+site_items(packet,evidence),acceptances),describe_review_item)
  state=readiness(items);state['text']={'zh':describe_readiness(state,items,'zh'),'en':describe_readiness(state,items,'en')}
  # events, review_state, outstanding and the review items are derived on every read and never stored
  return {'id':row[0],'input_hash':row[1],'packet':packet,'created_at':row[3],'reviews':reviews,'selection':selection,'events':with_text(plan_events(packet),describe_event),'review_state':review_state(reviews),'outstanding':with_text(outstanding_actions(packet,reviews,selection),describe_action),'review_items':items,'review_summary':summarize(items),'review_readiness':state,'review_evidence':[{**record,'attachments':[a for a in attachments if a['evidence_id']==record['evidence_id']]} for record in evidence],'review_attachments':attachments,'review_acceptances':acceptances,'review_source':spec_reference,'configuration':configuration,'graph_version':self.knowledge.graph_version,'source_usage':source_usage(packet,self.fengyun.quick_state()),'fengyun_usage':self.fengyun.usage(actor,pid)}
 @staticmethod
 def _configuration(stored,current):
  """The configuration recorded when the plan was created; plans from before it was recorded say so."""
  if not stored:return {'recorded':False}
  record=json.loads(stored[0])
  return {**record,'recorded':True,'recorded_at':stored[1],'matches_current':(record['sha256']==current['sha256']) if current else None}
 def compare(self,actor,id_a,id_b):
  """Which conditions two of the caller's plans share; unknown or foreign plans raise KeyError."""
  return compare_plans(self.get_plan(actor,id_a),self.get_plan(actor,id_b))
 @staticmethod
 def _evidence_dict(row):
  return dict(zip(['evidence_id','plan_id','input_hash','item','status','value','unit','observed_at','supplied_by','reference','note','created_at'],row))
 @staticmethod
 def _acceptance_dict(row):
  return dict(zip(['acceptance_id','plan_id','input_hash','item','basis','accepted_by','rationale','created_at'],row))
 def record_evidence(self,actor,pid,item,status,value,unit,observed_at,supplied_by,reference,note):
  """Append one site observation to a feasible plan; the latest record of each item is the current one."""
  plan=self.get_plan(actor,pid)
  if not any(entry['layer']=='site' for entry in plan['review_items']):raise SelectionConflict('Infeasible plans take no site evidence')
  clean=clean_evidence(item,status,value,unit,observed_at,supplied_by,reference,note)
  stamp=datetime.now(timezone.utc).isoformat()
  row=(None,pid,plan['input_hash'],clean['item'],clean['status'],clean['value'],clean['unit'],clean['observed_at'],clean['supplied_by'],clean['reference'],clean['note'],stamp)
  with closing(sqlite3.connect(self.path)) as db:
   cursor=db.execute('INSERT INTO energy_evidence(actor,plan_id,input_hash,item,status,value,unit,observed_at,supplied_by,reference,note,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(actor,)+row[1:]);db.commit()
  return self._evidence_dict((cursor.lastrowid,)+row[1:])
 def add_attachment(self,actor,pid,evidence_id,name,content_type,data):
  """Attach a validated file to one of the caller's evidence records; the bytes are stored with their SHA256."""
  plan=self.get_plan(actor,pid)
  if not any(r['evidence_id']==evidence_id for r in plan['review_evidence']):raise ValueError('Unknown evidence record')
  meta=clean_attachment(name,content_type,data)
  if len(plan['review_attachments'])>=MAX_FILES_PER_PLAN:raise ValueError('A plan holds at most 20 files')
  if sum(a['size'] for a in plan['review_attachments'])+meta['size']>MAX_BYTES_PER_PLAN:raise ValueError('A plan holds at most 20 MB of files')
  stamp=datetime.now(timezone.utc).isoformat()
  with closing(sqlite3.connect(self.path)) as db:
   cursor=db.execute('INSERT INTO energy_attachments(actor,plan_id,evidence_id,name,content_type,size,sha256,data,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(actor,pid,evidence_id,meta['name'],meta['content_type'],meta['size'],meta['sha256'],bytes(data),stamp));db.commit()
  return {'attachment_id':cursor.lastrowid,'plan_id':pid,'evidence_id':evidence_id,**meta,'created_at':stamp}
 def get_attachment(self,actor,attachment_id):
  """Metadata and bytes of one of the caller's attachments; another owner's file raises KeyError like an unknown one."""
  with closing(sqlite3.connect(self.path)) as db:
   row=db.execute('SELECT id,plan_id,evidence_id,name,content_type,size,sha256,created_at,data FROM energy_attachments WHERE actor=? AND id=?',(actor,attachment_id)).fetchone()
  if not row:raise KeyError(attachment_id)
  return dict(zip(['attachment_id','plan_id','evidence_id','name','content_type','size','sha256','created_at'],row[:8])),row[8]
 def accept(self,actor,pid,item,accepted_by,rationale):
  """Record that an operator accepts an open limitation, bound to the item's current values."""
  plan=self.get_plan(actor,pid)
  entry=next((x for x in plan['review_items'] if x['id']==item),None)
  if entry is None:raise ValueError('Unknown review item')
  if entry['state'] not in ACCEPTABLE_STATES:raise SelectionConflict('Only an open limitation can be accepted')
  accepted_by=accepted_by.strip();rationale=rationale.strip()
  if not accepted_by or len(accepted_by)>100 or not rationale or len(rationale)>MAX_TEXT:raise ValueError('Name and rationale required')
  stamp=datetime.now(timezone.utc).isoformat();row=(None,pid,plan['input_hash'],item,basis(entry),accepted_by,rationale,stamp)
  with closing(sqlite3.connect(self.path)) as db:
   cursor=db.execute('INSERT INTO energy_acceptances(actor,plan_id,input_hash,item,basis,accepted_by,rationale,created_at) VALUES(?,?,?,?,?,?,?,?)',(actor,)+row[1:]);db.commit()
  return self._acceptance_dict((cursor.lastrowid,)+row[1:])
 @staticmethod
 def _review_dict(row):
  record=dict(zip(['status','reviewer','note','created_at','input_hash'],row[:5]))
  record['checks']=json.loads(row[5]) if row[5] else None
  return record
 @staticmethod
 def _selection_dict(row,packet):
  """Selection record; quality and gap come from the immutable numerical snapshot."""
  if row is None:return None
  return {'selection_id':row[0],'plan_id':row[1],'input_hash':row[2],'rationale':row[3],'created_at':row[4],'quality':packet.get('quality'),'mip_gap':(packet.get('plan') or {}).get('mip_gap')}
 def select(self,actor,pid,rationale):
  """Adopt a feasible plan. Selections are append-only; the latest one is the current choice."""
  plan=self.get_plan(actor,pid);packet=plan['packet']
  if not packet.get('feasible') or not packet.get('plan'):raise SelectionConflict('Infeasible plans cannot be adopted')
  rationale=rationale.strip()
  if not rationale or len(rationale)>MAX_TEXT:raise ValueError('Selection rationale required')
  stamp=datetime.now(timezone.utc).isoformat()
  with closing(sqlite3.connect(self.path)) as db:
   cursor=db.execute('INSERT INTO energy_selections(actor,plan_id,input_hash,rationale,created_at) VALUES(?,?,?,?,?)',(actor,pid,plan['input_hash'],rationale,stamp));db.commit()
   row=(cursor.lastrowid,pid,plan['input_hash'],rationale,stamp)
  return self._selection_dict(row,packet)
 def _current_context(self,plan):
  configuration=plan['configuration']
  return {'graph_version':self.knowledge.graph_version,'input_hash':plan['input_hash'],'configuration_sha256':configuration.get('sha256') if configuration.get('recorded') else None}
 @staticmethod
 def _answer_view(row,current):
  """One stored answer as shown: the trace, how it was produced and whether its citations still apply."""
  context=json.loads(row[5]) if row[5] else None
  # an answer is only current while the graph, the plan and its configuration are what it was written against
  return {'question':row[0],'answer':row[1],'tools':json.loads(row[2]),'mode':row[3],'created_at':row[4],'mode_description':mode_description(row[3]),'context':context,'citations_current':(context==current) if context else None}
 def history(self,actor,pid,conversation):
  plan=self.get_plan(actor,pid)
  with closing(sqlite3.connect(self.path)) as db:
   rows=db.execute('SELECT question,answer,trace,mode,created_at,context FROM energy_messages WHERE actor=? AND plan_id=? AND conversation=? ORDER BY id DESC LIMIT 50',(actor,pid,conversation)).fetchall()
  current=self._current_context(plan)
  return [self._answer_view(r,current) for r in reversed(rows)]
 def answers(self,actor,pid,limit=20):
  """The newest answers recorded for a plan across its conversations, each with its citations; used by the handover report."""
  plan=self.get_plan(actor,pid)
  with closing(sqlite3.connect(self.path)) as db:
   rows=db.execute('SELECT question,answer,trace,mode,created_at,context FROM energy_messages WHERE actor=? AND plan_id=? ORDER BY id DESC LIMIT ?',(actor,pid,limit)).fetchall()
  current=self._current_context(plan);out=[]
  for row in reversed(rows):
   view=self._answer_view(row,current);seen={};
   for entry in view.pop('tools'):
    result=entry.get('result') if isinstance(entry,dict) else None
    for citation in (result.get('citations') if isinstance(result,dict) else None) or []:
     seen.setdefault(citation.get('entity'),citation)
   out.append({**view,'citations':list(seen.values())})
  return out
 def add_message(self,actor,pid,conversation,question,answer,trace,mode,context=None):
  self.get_plan(actor,pid)
  with closing(sqlite3.connect(self.path)) as db:
   db.execute('INSERT INTO energy_messages(actor,plan_id,conversation,question,answer,trace,mode,created_at,context) VALUES(?,?,?,?,?,?,?,?,?)',(actor,pid,conversation,question,answer,json.dumps(trace,ensure_ascii=False),mode,datetime.now(timezone.utc).isoformat(),json.dumps(context) if context else None));db.commit()
 def review(self,actor,pid,status,reviewer,note,checks=None):
  plan=self.get_plan(actor,pid)
  if status not in {'reviewed','needs_data'} or not reviewer.strip() or not note.strip():raise ValueError('Reviewer and review note required')
  checks=clean_checks(checks)
  record={'plan_id':pid,'input_hash':plan['input_hash'],'status':status,'reviewer':reviewer.strip(),'note':note.strip(),'checks':checks,'created_at':datetime.now(timezone.utc).isoformat()}
  with closing(sqlite3.connect(self.path)) as db:
   db.execute('INSERT INTO energy_reviews(actor,plan_id,input_hash,status,reviewer,note,created_at,checks) VALUES(?,?,?,?,?,?,?,?)',(actor,pid,record['input_hash'],status,record['reviewer'],record['note'],record['created_at'],json.dumps(checks) if checks else None));db.commit()
  return record
