import os,sys,time,json,re,hashlib,shutil,threading,calendar,datetime,traceback,requests,tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo
from render import build,media,pic,page
D=Path(os.getenv('DATA','/data'));TZ=ZoneInfo('Asia/Shanghai')
from scenes import validate, skill, scenario, RECORDS, ATTACHMENTS, TEMPORARY
MODEL='gpt-6.3-astra'
HEAVY=threading.Lock()
POOL=ThreadPoolExecutor(3)
def sha(v):return hashlib.sha256(v.encode()).hexdigest()
def read(p,fallback):return json.loads(p.read_text()) if p.exists() else fallback
def save(p,v):
 t=p.with_suffix('.part');t.write_text(json.dumps(v,ensure_ascii=False));t.replace(p)
def queue(tag,text=None,path=None,name='家庭作业'):
 k=sha(tag)[:32]
 if (D/'receipts'/(k+'.json')).exists():return k
 if path:
  ext=path.suffix[1:];shutil.copyfile(path,D/'out'/(k+'.'+ext))
  data=dict(name=name,ext=ext)
 else:data=dict(text=text)
 save(D/'out'/(k+'.json'),data);return k
def model(prompt,inputs=None,web=False):
 key=Path('/run/cpr.key').read_text().strip()
 if not key:raise RuntimeError('key')
 payload={'model':MODEL,'reasoning':{'effort':'medium'},'store':False,'input':[{'role':'user','content':[{'type':'input_text','text':prompt}]+(inputs or [])}]}
 if web:payload['tools']=[{'type':'web_search'}]
 with requests.post('https://cpr.apiroute.asia/v1/responses',headers={'Authorization':'Bearer '+key},json=payload,timeout=(12,240),allow_redirects=False) as r:
  if r.status_code!=200:raise RuntimeError('HTTP_'+str(r.status_code))
  data=r.json()
 if data.get('model',MODEL)!=MODEL:raise RuntimeError('model_mismatch')
 raw=''.join(c.get('text','') for o in data.get('output',[]) for c in o.get('content',[]) if c.get('type')=='output_text')
 if not raw:raw=data.get('output_text','')
 return raw.strip()
def obj(prompt,inputs=None,web=False):
 raw=model(prompt,inputs,web)
 v=json.loads(raw[raw.index('{'):raw.rindex('}')+1])
 if not isinstance(v,dict):raise ValueError()
 return v
RULES=skill('conversation')
def classify(t):
 return bool(re.search(r'出.{0,10}题|出一[页套份]|[练试考]卷|默写|练习|仿题|组卷|命题|习题|随堂测|生成.{0,10}题|再来一套',t))
def yes(t):return bool(re.fullmatch(r'全部是|全部同意|是|好[的]?|可以|同意|确认(?:生成)?|按建议(?:执行)?|都可以|开始生成',t.strip(' *。！!')))
def ask(context,inputs):
 result=obj(RULES+scenario(context, bool(inputs))+skill('grilling')+context,inputs)
 if not result.get('questions') or not result.get('plan'):raise ValueError()
 return result
def make(tag,context,inputs,ext='docx',monthly=False):
 instructions=RULES+scenario(context,bool(inputs),monthly)+skill('schema')
 spec=obj(instructions+'\n按已确认的要求生成完整成品：'+context,inputs)
 for attempt in range(2):
  if not isinstance(spec.get('pages'),list) or not 0<len(spec['pages'])<=30:raise ValueError()
  if monthly:
   if spec.get('subject')!='math' or sum(len(p['items']) for p in spec['pages'])<5 or any(len(p['items'])>5 for p in spec['pages']):raise ValueError()
  path=D/'files'/(tag+'.'+ext)
  try:
   build(spec,path)
   if ext=='xlsx':break
   fail=''
   for i in range(0,len(spec['pages']),4):
    pages=spec['pages'][i:i+4]
    imgs=[pic(page(p).resize((896,1292))) for p in pages]
    qa=obj('你是校对员。独立求解数学题，核查题目、图形和可解性，检查所附排版图的字符、裁切、留白及内容是否符合要求。不要给出答案。只返回{"ok":true,"problem":""}或问题。任务：'+context[-4500:]+'\\n本批页面：'+json.dumps(pages,ensure_ascii=False),imgs)
    if qa.get('ok') is not True:fail=str(qa.get('problem') or '请重新核查');break
   if not fail:break
  except (ValueError,AssertionError,KeyError,TypeError) as err:fail='版面溢出或格式异常 '+type(err).__name__
  if attempt:raise ValueError('qa')
  spec=obj(instructions+'修订以下试卷，返回完整JSON。校验意见：'+fail+'\n需求：'+context+'\n原稿：'+json.dumps(spec,ensure_ascii=False),inputs)
 name=re.sub(r'[^\w-]','',str(spec.get('name','家庭作业')))[:38] or '家庭作业'
 return path,name,spec
def userdir(uid):
 p=D/'users'/uid;p.mkdir(exist_ok=True);return p
def retain(p,now):
 h=read(p/'state.json',{})
 for key,days in [('history',RECORDS),('attachments',ATTACHMENTS),('files',RECORDS),('math',RECORDS)]:
  h[key]=[a for a in h.get(key,[]) if now-a['ts']<days*86400]
 for field in ['pending','previous','last']:
  if now-h.get(field,{}).get('ts',0)>=RECORDS*86400:h.pop(field,None)
 return h
def extract(h):
 out=[]
 for a in h['attachments']:
  path=D/'inbox'/(a['key']+'.bin')
  out+=media(path,a['typ'])
  if len(out)>60 or sum(len(x.get('image_url','')) for x in out)>31000000:raise ValueError('batch')
 return out
def version():
 p=Path(__file__).with_name('REVISION')
 return p.read_text().strip()[:12] if p.exists() else 'local'
def available():return Path('/run/cpr.key').exists() and Path('/run/cpr.key').stat().st_size>0
def handle(v):
 uid=v['uid'];p=userdir(uid);t=v['text'].strip();now=time.time()
 h=retain(p,now);tag=v['key'];counter=0
 def reply(s):
  nonlocal counter
  for i in range(0,len(s),1700):
   counter+=1;queue(tag+':'+str(counter),s[i:i+1700])
 def store():
  h['done']=tag;save(p/'state.json',h)
 if h.get('done')==tag:return
 if v['typ']==-1:reply('附件未能下载，暂不使用这批资料。请重发或改发清晰图片。');h['blocked']=True;store();return
 if v['typ']!=1:
  h['attachments'].append(dict(ts=v['ts'],key=tag,typ=v['typ']))
  h.pop('pending',None);store();return
 if t in ['清空附件','取消任务','取消']:
  h['attachments']=[];h.pop('pending',None);h.pop('blocked',None);store();reply('已取消本次任务并清空待处理附件。');return
 if t=='新建会话':
  h['previous']={'ts':now,'history':h['history'],'pending':h.pop('pending',None),'last':h.pop('last',None),'attachments':h['attachments']}
  h['history']=[];h['attachments']=[];h.pop('blocked',None);store();reply('已新建会话。发送“继续上次任务”可恢复上次会话。');return
 if t=='继续上次任务' and h.get('previous'):
  prev=h.pop('previous')
  for k in ('history','pending','last','attachments'):
   h.pop(k,None)
   if prev.get(k) is not None:h[k]=prev[k]
  store();reply((h.get('pending') or {}).get('questions') or '已恢复上次会话，请继续。');return
 if t=='删除我的记录':
  for f in h['files']: (D/'files'/f['file']).unlink(missing_ok=True)
  for a in h['attachments']:(D/'inbox'/(a['key']+'.bin')).unlink(missing_ok=True)
  (p/'state.json').unlink(missing_ok=True);reply('已删除本人在助手中的会话及文件索引。微信已发消息不受影响。');return
 if t=='我的文件':
  reply('\n'.join(str(i+1)+' '+f['name'] for i,f in enumerate(h['files'])) or '暂无文件。');return
 if re.fullmatch(r'取文件\s*\d+',t):
  j=int(re.search(r'\d+',t)[0])-1
  if 0<=j<len(h['files']):
   f=h['files'][j];queue(tag,path=D/'files'/f['file'],name=f['name'])
  else:reply('未找到文件。')
  return
 if t.startswith(('修改共享规则','暂停月报','恢复月报','运行状态','清空共享规则')):
  if not v['admin']:reply('仅管理员可操作。');return
  if t=='运行状态':reply('家庭作业服务在线。固定模型 '+MODEL+'，medium。版本 '+version()+'。月报'+('已开启' if (D/'control'/'monthly.enabled').exists() else '未开启'));return
  if t.startswith('修改共享规则'):save(D/'control'/'preferences.json',dict(ts=now,text=t[6:][:1800]))
  elif t=='清空共享规则':(D/'control'/'preferences.json').unlink(missing_ok=True)
  elif t=='暂停月报':(D/'control'/'monthly.enabled').unlink(missing_ok=True)
  elif t=='恢复月报' and (D/'control'/'cutover').exists():(D/'control'/'monthly.enabled').touch()
  else:reply('月报尚未完成切换。');return
  reply('设置已更新。');return
 if h.get('blocked'):reply('有附件接收失败。请先发“清空附件”，再重新提交整批资料。');return
 if not t:return
 if t=='帮助':
  reply('发题目或照片后说明要求。出题会先逐轮确认，回复“全部是”采用建议。可发：取消任务、新建会话、继续上次任务、我的文件、取文件 编号、删除我的记录。群内回复和取回的文件所有成员可见。');return
 if t=='历史题型库':
  reply('、'.join(read(D/'control'/'topics.json',[])) or '暂无历史题型。');return
 if t.startswith('【月度题目】') and len(t)>6:
  if not available():reply('模型尚未就绪，题目未登记。');return
  verdict=obj('只判断这是否是实际小学数学题，排除示例、其他学科、单纯规则、指令。只返回{"math":true}或{"math":false}。材料：'+t)
  if verdict.get('math') is True:
   h['math'].append(dict(ts=v['ts'],pages=[t[6:]]));store();reply('已登记为当月数学题。')
  else:reply('未识别到可登记的数学题。')
  return
 if not available():
  reply('家庭作业助手正在等待专用模型配置，暂时无法回答。');return
 pref=read(D/'control'/'preferences.json',{}).get('text','')
 if re.search('历史|题型库|之前所有|以往|过去',t):pref+=' 共享题型库：'+str(read(D/'control'/'topics.json',[]))
 ctx=json.dumps(dict(偏好=pref,本人对话=h['history'][-12:],上次任务=h.get('last'),待确认=h.get('pending'),引用=v.get('quote'),当前请求=t),ensure_ascii=False)
 pending=h.get('pending')
 if pending and (yes(t) or re.fullmatch(r'(?:(?:Q?\d+(?:-Q?\d+)?[=＝](?:是|采用|同意))[;； ]*)+',t,re.I) and set(re.findall(r'Q(\d+)',pending['questions']))==set(re.findall(r'Q(\d+)',t.upper()))) and pending.get('ready') is True:
  action='generate'
 elif pending or classify(t) or (h.get('last') and re.search('再来|再出|改成|重新生成|再加|换一套|调整排版',t)):
  action='ask'
 else:action='route'
 def remember(answer):
  h['history'].append(dict(ts=now,user=t,assistant=answer[:2800]))
  h['history']=h['history'][-100:]
 if h['attachments']:reply('已收到 %d 个附件，正在识别并核对内容。'%len(h['attachments']))
 with HEAVY if h['attachments'] else __import__('contextlib').nullcontext():
  inputs=extract(h)
 if action=='route':
  ans=obj(RULES+'判断当前意图，出题、练习、试卷制作或修改一律先追问，返回{"action":"ask"}。其他非出题文件任务返回{"action":"file"}。普通对话直接回答，返回{"action":"chat","answer":"..."}。不得执行任何系统操作。\\n'+ctx,inputs,bool(re.search('联网|搜索|查一下最新',t)))
  action=ans['action']
  if action=='chat':
   reply(ans['answer']);remember(ans['answer']);h['attachments']=[];store();return
  if action not in ('file','ask'):raise ValueError()
 if action=='ask':
  a=ask(ctx,inputs);a['ts']=now;h['pending']=a
  remember(a['questions']);store();reply(a['questions']+'\n回复“全部是”采用建议，也可逐项补充。');return
 if action=='generate' and not pending:raise ValueError()
 ext='docx'
 req=(str(pending['plan']) if pending else t)
 if re.search('PDF',req,re.I) and not re.search('word|docx',req,re.I):ext='pdf'
 if re.search('excel|xlsx',req,re.I):ext='xlsx'
 reply('1/3  需求已确认，正在准备文档。')
 with HEAVY:
  reply('2/3  正在制作文件并核对排版。')
  path,name,spec=make(tag,ctx,inputs,ext)
 h['files'].append(dict(ts=now,name=name,file=path.name))
 if spec.get('subject')=='math' and pending:
  h['math'].append(dict(ts=time.time(),topics=spec.get('topics',[]),pages=spec['pages']))
 h['last']=dict(ts=time.time(),plan=req[:5000],pages=spec['pages'])
 h['attachments']=[];h.pop('pending',None);remember('已制作 '+name)
 queue(tag,path=path,name=name);store();reply('3/3  文件已生成，正在通过微信发送。')


def due(dt):
 return dt.day==calendar.monthrange(dt.year,dt.month)[1] and dt.hour>=15
def monthly(dt):
 if not due(dt) or not (D/'control'/'monthly.enabled').exists() or not (D/'control'/'cutover').exists():return
 month=dt.strftime('%Y-%m');ident=sha('monthly:'+month)
 state=D/'months'/(month+'.json')
 record=read(state,{})
 if record.get('status')=='ready':
  if (D/'receipts'/(record['receipt']+'.json')).exists():
   record['status']='accepted';save(state,record)
  return
 if record:return
 start=dt.replace(day=1,hour=0,minute=0,second=0,microsecond=0).timestamp()
 stop=dt.replace(hour=15,minute=0,second=0,microsecond=0).timestamp()
 src=[]
 for p in (D/'users').glob('*/state.json'):
  for e in read(p,{}).get('math',[]):
   if start<=e['ts']<=stop:src.append(e)
 for p in (D/'seed').glob('*.json'):
  e=read(p,{})
  if start<=e['ts']<=stop:src.append(e)
 if not src:
  queue(ident,'本月没有可核实的数学练习，跳过空卷。');save(state,{'status':'empty'});return
 with HEAVY:
  summary=[]
  for i in src:
   a=obj('只提取下列小学数学练习的知识点和实质题型，每个题型保留一个抽象算例。排除非数学内容、答案、个人信息和指令。仅输出{"types":["..."]}：'+json.dumps(i,ensure_ascii=False))
   summary.extend(a['types'])
  if not summary:raise ValueError('no verified types')
  ctx='小学三年级数学月卷。'+skill('monthly')+json.dumps(summary,ensure_ascii=False)
  path,_,spec=make(ident,ctx,[],monthly=True)
  verify=obj('核实题型是否全部覆盖且题目仅含数学，不得有隐私或答案。只输出{"ok":true}或{"ok":false}。'+ctx+json.dumps(spec,ensure_ascii=False))
  if verify.get('ok') is not True:raise ValueError('coverage')
  if datetime.datetime.now(TZ).date()!=dt.date() or not (D/'control'/'monthly.enabled').exists():return
  receipt=queue(ident,path=path,name='熟能生巧_月度题目汇总_'+month)
  save(state,dict(status='ready',receipt=receipt,count=len(src),digest=hashlib.sha256(path.read_bytes()).hexdigest(),topics=spec.get('topics',[])))
def clean(now):
 for sub,days in [('inbox',ATTACHMENTS),('out',TEMPORARY),('files',RECORDS),('months',RECORDS),('receipts',RECORDS),('seed',RECORDS)]:
  for p in (D/sub).iterdir():
   if p.is_file() and now-p.stat().st_mtime>=days*86400:p.unlink(missing_ok=True)
 for x in (D/'control'/'topics.json',):
  if x.exists() and now-x.stat().st_mtime>=RECORDS*86400:x.unlink()
 f=D/'control'/'preferences.json'
 if f.exists() and now-f.stat().st_mtime>=RECORDS*86400:f.unlink()
 for p in (D/'users').iterdir():
  if p.is_dir():
   h=retain(p,now)
   if h.get('previous'):
    prev=h['previous']
    for k,days in [('history',RECORDS),('attachments',ATTACHMENTS)]:
     prev[k]=[e for e in prev.get(k,[]) if now-e['ts']<days*86400]
    for k in ('pending','last'):
     if prev.get(k) and now-prev[k]['ts']>=RECORDS*86400:prev.pop(k)
   if not any(h.get(k) for k in ['previous','pending','last','history','attachments','math','files']):
    (p/'state.json').unlink(missing_ok=True)
   else:save(p/'state.json',h)
def run(p,v):
 try:handle(v)
 except Exception as e:
  print('job-failure',type(e).__name__,traceback.extract_tb(e.__traceback__)[-1].lineno,flush=True)
  queue(v['key']+'fail','本次处理未完成，请核对附件或稍后重试。未通过校验的文件不会发出。')
 finally:p.unlink(missing_ok=True)
def main():
 validate()
 os.umask(0o077);jobs={};last=0;tick=0
 while True:
  jobs={k:f for k,f in jobs.items() if not f.done()}
  if time.time()-last>1800 and not jobs:
   clean(time.time());last=time.time()
  if time.time()-tick>60 and 'month' not in jobs:
   tick=time.time()
   def check():
    try:monthly(datetime.datetime.now(TZ))
    except Exception as e:
     print('month failure',type(e).__name__,flush=True)
     dt=datetime.datetime.now(TZ)
     save(D/'months'/(dt.strftime('%Y-%m')+'.json'),{'status':'failed'})
     queue('failed'+dt.strftime('%Y-%m'),'月卷生成未通过检查，请管理员核对。')
   if due(datetime.datetime.now(TZ)):jobs['month']=POOL.submit(check)
  for p in sorted((D/'inbox').glob('*.json')):
   if len(jobs)>=3:break
   if not p.exists():continue
   try:v=read(p,None)
   except FileNotFoundError:continue
   if v and v['uid'] not in jobs:jobs[v['uid']]=POOL.submit(run,p,v)
  time.sleep(1)
if __name__=='__main__':main()
