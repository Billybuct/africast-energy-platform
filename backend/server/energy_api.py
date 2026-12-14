from typing import Annotated,Literal
from fastapi import Request,Response,HTTPException,Query
from fastapi.responses import FileResponse,PlainTextResponse,HTMLResponse,Response as RawResponse
from pydantic import BaseModel,Field,ConfigDict,StrictBool,StrictFloat,StrictInt,StringConstraints
from .energy import EnergyService,SelectionConflict,MAX_TEXT
from .energy_assistant import EnergyAssistant
from .energy_evidence import evidence,replay
from .energy_attachments import MAX_BYTES,disposition
from .energy_readiness import SITE_ORDER
from .energy_report import render_report
from . import sites

class Scenario(BaseModel):
 model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
 case_id:str=Field(pattern=r'^(?:amitie_\d{2}_\d{2}|amitie_fy_\d{2}_\d{2}_noon)$')
 method:Literal['smart_persistence','nwp_raw','nwp_corrected','hgb','lightgbm','fengyun_blend']='nwp_corrected'
 load_factor:float=Field(default=1,ge=.9,le=1.5)
 initial_soc:float=Field(default=.6,ge=.35,le=.9)
class Question(BaseModel):
 model_config=ConfigDict(extra='forbid')
 plan_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
 question:str=Field(min_length=1,max_length=1000)
 conversation_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
 language:Literal['zh','en']='zh'
 use_llm:bool=True
class ReviewChecks(BaseModel):
 model_config=ConfigDict(extra='forbid')
 equipment:StrictBool
 fuel:StrictBool
 water:StrictBool
class Review(BaseModel):
 model_config=ConfigDict(extra='forbid')
 plan_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
 status:Literal['reviewed','needs_data']
 reviewer:str=Field(min_length=1,max_length=100)
 note:str=Field(min_length=1,max_length=1000)
 checks:ReviewChecks|None=None
class Selection(BaseModel):
 model_config=ConfigDict(extra='forbid')
 plan_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
 rationale:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=MAX_TEXT)]
class SiteEvidence(BaseModel):
 model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
 plan_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
 item:Literal[SITE_ORDER]
 status:Literal['confirmed','issue']
 value:StrictInt|StrictFloat|None=None
 unit:str|None=Field(default=None,max_length=10)
 observed_at:str=Field(min_length=1,max_length=40)
 supplied_by:str=Field(min_length=1,max_length=100)
 reference:str|None=Field(default=None,max_length=500)
 note:str|None=Field(default=None,max_length=MAX_TEXT)
class AttachmentUpload(BaseModel):
 model_config=ConfigDict(extra='forbid')
 plan_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
 evidence_id:int=Field(ge=1,le=2**31)
 name:str=Field(min_length=1,max_length=400)
 content_type:str|None=Field(default=None,max_length=100)
 data_base64:str=Field(min_length=4,max_length=(MAX_BYTES*4)//3+16)
class Acceptance(BaseModel):
 model_config=ConfigDict(extra='forbid')
 plan_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
 item:str=Field(pattern=r'^[a-z_]{1,40}$')
 accepted_by:str=Field(min_length=1,max_length=100)
 rationale:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=MAX_TEXT)]

def register_energy(app,data_dir,static_dir,personal_actor,personal_origin,vault):
 service=EnergyService(data_dir/'energy.sqlite3');assistant=EnergyAssistant(service);app.state.energy=service
 def actor(request):
  value=personal_actor(request)
  if not value:raise HTTPException(401,'Refresh the energy workspace / 请刷新能源工作台')
  return value
 def translate_error(call):
  try:return call()
  except KeyError:raise HTTPException(404,'Energy record not found / 未找到能源记录') from None
  except SelectionConflict:raise HTTPException(409,'This plan cannot be adopted because it is not feasible / 该方案不可行，无法采纳') from None
  except ValueError:raise HTTPException(400,'Invalid energy conditions / 请核对能源条件') from None
  except RuntimeError:raise HTTPException(503,'Energy tool busy or data unavailable / 工具忙或数据暂不可用，请稍后重试') from None
 @app.get('/energy')
 def energy_page():return FileResponse(static_dir/'energy.html')
 @app.get('/api/energy/status')
 def status(request:Request,response:Response):
  personal_actor(request,response);response.headers['Cache-Control']='no-store';return service.status()
 @app.get('/api/energy/research')
 def research():
  file=service.root/'REPORT.md'
  return PlainTextResponse(file.read_text(encoding='utf-8') if file.exists() else 'Validation in progress / 扩展验证进行中')
 @app.get('/api/energy/evidence')
 def research_evidence(lead_hours:int|None=None,split:str|None=None,method:str|None=None,baseline:str|None=None):
  try:return evidence(service.root,lead_hours,split,method,baseline)
  except ValueError:raise HTTPException(422,'Unknown evidence filter / 筛选条件无效') from None
 @app.get('/api/energy/replay')
 def historical_replay(case_id:str,method:str):return translate_error(lambda:replay(service.root,case_id,method))
 @app.get('/api/energy/plans/{pid}/report',response_class=HTMLResponse)
 def report(pid:str,request:Request,lang:Literal['zh','en']='zh'):
  record=translate_error(lambda:service.get_plan(actor(request),pid))
  return HTMLResponse(render_report(record,lang,service.answers(actor(request),pid)),headers={'Cache-Control':'no-store'})
 @app.get('/api/energy/comparison')
 def comparison(request:Request,plan_a:str=Query(pattern=r'^[a-f0-9-]{36}$'),plan_b:str=Query(pattern=r'^[a-f0-9-]{36}$')):
  return translate_error(lambda:service.compare(actor(request),plan_a,plan_b))
 @app.post('/api/energy/plans')
 def calculate(payload:Scenario,request:Request):
  personal_origin(request);return translate_error(lambda:service.calculate(actor(request),payload.model_dump()))
 @app.get('/api/energy/plans/{pid}')
 def plan(pid:str,request:Request):return translate_error(lambda:service.get_plan(actor(request),pid))
 @app.post('/api/energy/assistant')
 def ask(payload:Question,request:Request):
  personal_origin(request);who=actor(request);key,model=vault.credentials(who) if payload.use_llm else (None,None)
  return translate_error(lambda:assistant.ask(who,payload.plan_id,payload.question.strip(),payload.conversation_id,payload.language,key,model))
 @app.get('/api/energy/assistant/{pid}')
 def history(pid:str,conversation_id:str,request:Request):return translate_error(lambda:service.history(actor(request),pid,conversation_id[:100]))
 @app.post('/api/energy/reviews')
 def review(payload:Review,request:Request):
  personal_origin(request)
  if request.headers.get('x-afri-gateway-role')=='viewer':raise HTTPException(403,'Editor access required / 复核需要编辑权限')
  checks=payload.checks.model_dump() if payload.checks else None
  return translate_error(lambda:service.review(actor(request),payload.plan_id,payload.status,payload.reviewer,payload.note,checks))
 @app.post('/api/energy/selections')
 def select(payload:Selection,request:Request):
  personal_origin(request)
  if request.headers.get('x-afri-gateway-role')=='viewer':raise HTTPException(403,'Editor access required / 采纳需要编辑权限')
  return translate_error(lambda:service.select(actor(request),payload.plan_id,payload.rationale))
 def editor_only(request,message):
  personal_origin(request)
  if request.headers.get('x-afri-gateway-role')=='viewer':raise HTTPException(403,message)
 @app.post('/api/energy/site-evidence')
 def site_evidence(payload:SiteEvidence,request:Request):
  editor_only(request,'Editor access required / 现场证据需要编辑权限')
  try:return service.record_evidence(actor(request),payload.plan_id,payload.item,payload.status,payload.value,payload.unit,payload.observed_at,payload.supplied_by,payload.reference,payload.note)
  except ValueError as error:raise HTTPException(422,str(error)) from None
  except KeyError:raise HTTPException(404,'Energy record not found / 未找到能源记录') from None
  except SelectionConflict:raise HTTPException(409,'This plan has no site items because it is not feasible / 该方案不可行，没有现场核对项') from None
 @app.post('/api/energy/acceptances')
 def accept_limitation(payload:Acceptance,request:Request):
  editor_only(request,'Editor access required / 接受限制需要编辑权限')
  try:return service.accept(actor(request),payload.plan_id,payload.item,payload.accepted_by,payload.rationale)
  except ValueError as error:raise HTTPException(422,str(error)) from None
  except KeyError:raise HTTPException(404,'Energy record not found / 未找到能源记录') from None
  except SelectionConflict:raise HTTPException(409,'Only an open limitation can be accepted / 只能接受尚未解决的限制') from None
 ENTITY_ID=r'^[a-z_]{2,30}:[A-Za-z0-9_.:\-]{1,160}$'
 def plan_for_graph(request,plan_id):
  return translate_error(lambda:service.get_plan(actor(request),plan_id)) if plan_id else (actor(request) and None)
 @app.get('/api/energy/knowledge/graph')
 def knowledge_graph(request:Request,plan_id:str|None=Query(default=None,pattern=r'^[a-f0-9-]{36}$'),center:str|None=Query(default=None,pattern=ENTITY_ID),depth:int=Query(default=1,ge=0,le=3),types:str|None=Query(default=None,max_length=300)):
  plan=plan_for_graph(request,plan_id)
  found=service.knowledge.graph(center,depth,plan,[t for t in types.split(',') if t] if types else None)
  if found is None:raise HTTPException(404,'Knowledge entity not found / 未找到知识实体')
  return found
 @app.get('/api/energy/knowledge/entity')
 def knowledge_entity(request:Request,id:str=Query(pattern=ENTITY_ID),plan_id:str|None=Query(default=None,pattern=r'^[a-f0-9-]{36}$')):
  found=service.knowledge.entity(id,plan_for_graph(request,plan_id))
  if found is None:raise HTTPException(404,'Knowledge entity not found / 未找到知识实体')
  return found
 @app.get('/api/energy/knowledge/search')
 def knowledge_search(request:Request,q:str=Query(min_length=1,max_length=100),plan_id:str|None=Query(default=None,pattern=r'^[a-f0-9-]{36}$')):
  return service.knowledge.search(q,plan_for_graph(request,plan_id))
 @app.get('/api/energy/knowledge/sources')
 def knowledge_sources(request:Request):
  actor(request)
  return service.knowledge.sources()
 class FengyunDecision(BaseModel):
  model_config=ConfigDict(extra='forbid')
  decision:Literal['verified','rejected']
  report_sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
  note:str=Field(min_length=1,max_length=1000)
 @app.get('/api/energy/fengyun/status')
 def fengyun_status(request:Request):
  actor(request)
  return service.fengyun.status(service.fengyun_reader)
 @app.post('/api/energy/fengyun/verification')
 def fengyun_verification(payload:FengyunDecision,request:Request):
  editor_only(request,'Editor access required / 需要编辑权限')
  try:return service.fengyun.verify(actor(request),payload.decision,payload.report_sha256,payload.note,service.fengyun_reader)
  except ValueError as error:raise HTTPException(409,str(error)) from None
 @app.get('/api/energy/sites')
 def site_overview(request:Request):
  return sites.overview(service,actor(request))
 @app.get('/api/energy/sites/object')
 def site_object(request:Request,id:str=Query(pattern=r'^[a-z_]{2,30}:[a-z0-9\-]{1,60}$'),plan_id:str|None=Query(default=None,pattern=r'^[a-f0-9-]{36}$')):
  who=actor(request)
  found=translate_error(lambda:sites.detail(service,who,id,plan_id))
  if found is None:raise HTTPException(404,'Map object not found / 未找到地图对象')
  return found
 @app.post('/api/energy/attachments')
 def upload_attachment(payload:AttachmentUpload,request:Request):
  editor_only(request,'Editor access required / 上传文件需要编辑权限')
  import base64,binascii
  try:data=base64.b64decode(payload.data_base64,validate=True)
  except (binascii.Error,ValueError):raise HTTPException(422,'The file data is not valid base64') from None
  try:return service.add_attachment(actor(request),payload.plan_id,payload.evidence_id,payload.name,payload.content_type,data)
  except ValueError as error:raise HTTPException(422,str(error)) from None
  except KeyError:raise HTTPException(404,'Energy record not found / 未找到能源记录') from None
 @app.get('/api/energy/attachments/{attachment_id}')
 def download_attachment(attachment_id:int,request:Request):
  try:meta,data=service.get_attachment(actor(request),attachment_id)
  except KeyError:raise HTTPException(404,'Attachment not found / 未找到附件') from None
  return RawResponse(content=data,media_type=meta['content_type'],headers={'Content-Disposition':disposition(meta['name']),'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store','Content-Security-Policy':"default-src 'none'; sandbox",'X-Attachment-SHA256':meta['sha256']})
