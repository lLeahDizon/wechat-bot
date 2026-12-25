import os,tempfile,datetime,time
from pathlib import Path
from unittest.mock import patch
with tempfile.TemporaryDirectory() as tmp:
 os.environ['DATA']=tmp
 import worker as w
 from render import media,build
 d=Path(tmp)
 for n in ['inbox','users','files','receipts','out','months','seed','control']:(d/n).mkdir()
 s={'subject':'math','pages':[{'items':['1、计算 35 × 4。']},{'style':'fractions','items':['1/2○1/3']},{'style':'dictation','items':['你好','早上好']}]}
 for ext in ['docx','xlsx','pdf']:
  test=d/('test.'+ext);build(s,test)
  assert test.stat().st_size>500
  if ext=='docx':assert len(media(test,49))==4
 assert w.due(datetime.datetime(2028,2,29,15)) and not w.due(datetime.datetime(2028,2,28,15)) and not w.due(datetime.datetime(2028,2,29,14,59))
 def msg(t,u='a',a=False):
  return dict(key=w.sha(t+u),ts=time.time(),uid=u,admin=a,text=t,typ=1)
 old=d/'files'/'old.pdf';old.touch();os.utime(old,(0,0));w.clean(time.time());assert not old.exists()
 w.handle(msg('暂停月报'));assert '仅管理员' in next((d/'out').glob('*.json')).read_text()
 with patch.object(w,'available',return_value=True),patch.object(w,'ask',return_value={'ready':True,'plan':'数学','questions':'Q1 按建议吗？'}),patch.object(w,'make',return_value=(d/'test.docx','样本',s)) as make,patch.object(w,'obj',return_value={'action':'chat','answer':'你好'}):
  w.handle(msg('请出一套数学题'));w.handle(msg('全部是','b'));assert not make.called
  w.handle(msg('全部是'));assert make.call_count==1
  assert len(w.retain(d/'users'/'a',time.time())['math'])==1
  w.handle(msg('再来一套'));w.handle(msg('取消'));assert not w.retain(d/'users'/'a',time.time()).get('pending')
  w.handle(msg('新建会话'));w.handle(msg('继续上次任务'))
  assert '数学' not in (d/'users'/'b'/'state.json').read_text()
 print('PASS: formats, page count, identity, grilling, cancellation, admin, TTL, calendar')
 now=datetime.datetime.now(w.TZ)
 month=now.replace(day=__import__('calendar').monthrange(now.year,now.month)[1],hour=15,minute=0,second=0)
 (d/'control'/'monthly.enabled').touch();(d/'control'/'cutover').touch()
 w.save(d/'seed'/'x.json',dict(ts=month.timestamp()-1,pages=['算式']))
 w.save(d/'seed'/'late.json',dict(ts=month.timestamp()+1,pages=['超时']))
 class Clock(datetime.datetime):
  @classmethod
  def now(cls,*a):return month
 with patch.object(w.datetime,'datetime',Clock),patch.object(w,'obj',return_value={'ok':True,'types':['巧算']}),patch.object(w,'make',return_value=(d/'test.docx','月报',s)) as make:
  w.monthly(month);w.monthly(month)
  assert make.call_count==1
  entry=w.read(next((d/'months').glob('*.json')),{});assert entry['status']=='ready'
  assert entry['count']==(2 if now<=month else 1)
  w.save(d/'receipts'/(entry['receipt']+'.json'),dict(accepted=1));w.monthly(month)
  assert w.read(next((d/'months').glob('*.json')),{})['status']=='accepted'
 print('PASS: monthly cutoff, duplicates and receipt')
 with patch.object(w,'available',return_value=True), patch.object(w,'obj',return_value={'action':'chat','answer':'你好'}) as route:
  w.handle(msg('你好','c'))
  prompt=route.call_args.args[0]
  assert w.skill('conversation') in prompt
  assert all(w.skill(k) not in prompt for k in ['grilling','mathematics','english','chinese','document','schema','monthly'])
  route.return_value={'questions':'Q1 确认吗','plan':'英语','ready':True}
  w.handle(msg('英语单词默写','c'))
  prompt=route.call_args.args[0]
  assert w.skill('english') in prompt and w.skill('grilling') in prompt and w.skill('mathematics') not in prompt
 print('PASS: chat and grilling prompt isolation')
 import zipfile,json
 from unittest.mock import MagicMock
 def fixture(key,content):
  # Distinct synthetic files for distinct slots, even with identical visible pages.
  (d/'inbox'/(key+'.bin')).write_bytes((d/'test.pdf').read_bytes()+b'\n%'+content.encode()+b'\n')
 def upload(n,fail=False):
  v=msg(n,'pdf');v.update(typ=-1 if fail else 49,text='',label=n+'.pdf')
  if not fail:fixture(v['key'],n)
  w.handle(v)
 def state():return w.read(d/'users'/'pdf'/'state.json',{})
 with patch.object(w,'model',side_effect=AssertionError('no external call')):
  upload('a');upload('b',True);upload('c')
  w.handle(msg('分别取每个文档的一页，按顺序整理','pdf'))
  assert state()['retry_text']
  upload('b')
  assert [a['label'] for a in state()['attachments']]==['a.pdf','b.pdf','c.pdf']
  assert state()['pdf']['task']['pages']=='1'
  w.handle(msg('顺序 3,1,2','pdf'))
  assert state()['pdf']['task']['order']==[3,1,2]
  w.handle(msg('全部是','pdf'))
  assert len(state()['files'])==1 and not state()['attachments']
  upload('image')
  w.handle(msg('PDF转图片','pdf'));w.handle(msg('确认','pdf'))
  with zipfile.ZipFile(d/'files'/state()['files'][-1]['file']) as z:
   assert len(z.namelist())==3 and z.testzip() is None
  assert len(media(d/'test.pdf',49))>=2
 print('PASS: replacement, resume, page confirmation, zip images, scans')
 event=msg('private','alert');event['typ']=-2
 for _ in range(2):w.run(d/'dummy',event)
 log=list((d/'control'/'events').glob('*.json'));assert len(log)==1
 assert 'private' not in log[0].read_text() and json.loads(log[0].read_text())['reason']=='forward'
 w.expire_events(time.time()+6*86400);assert log[0].exists()
 w.expire_events(time.time()+7*86400+1);assert not log[0].exists()
 with patch.object(Path,'read_text',return_value='test'),patch.object(w.requests,'post') as post,patch.object(w.time,'sleep'):
  r=post.return_value.__enter__.return_value
  for status,calls in [(429,3),(503,3),(400,1),(413,1)]:
   r.status_code=status;post.reset_mock()
   try:w.model('test')
   except RuntimeError as e:assert str(e)=='HTTP_'+str(status)
   else:raise AssertionError()
   assert post.call_count==calls
  r.status_code=200
  r.json.return_value={'output_text':'ok'}
  assert w.model('中文\ud800',[dict(type='input_text',text='\udfff\ud83d\ude00𠮷')])=='ok'
  payload=post.call_args.kwargs['json']
  json.dumps(payload,ensure_ascii=False).encode('utf8')
  assert [i['text'] for i in payload['input'][0]['content']]==['中文�','�😀𠮷']
 print('PASS: alert deduplication, 7 day expiry, bounded HTTP retries')

 with patch.object(w,'available',return_value=True),patch.object(w,'obj',return_value={'action':'unsupported','need':'schedule'}):
  w.run(d/'dummy',msg('定时操作','gap'))
 log=list((d/'control'/'events').glob('*.json'))
 assert len(log)==1 and json.loads(log[0].read_text())['reason']=='schedule'
 assert len([p for p in (d/'out').glob('*.json') if '自定义定时任务 Skill' in p.read_text()])==1
 print('PASS: missing skill logged and group alert queued offline')
 # Real inbox dispatch with a virtual clock and isolated file storage.
 original='将这几个pdf里的内容整理：分别取每个文档的一页，按照顺序整理出来。'
 clock=[time.time()]
 def put(uid,kind=1,text=original):
  key=w.sha(uid+str(len(sent)))
  sent.append(key)
  if kind==49:fixture(key,key)
  f=d/'inbox'/('%06d.json'%len(sent))
  w.save(f,dict(uid=uid,typ=kind,key=key,text=text,ts=clock[0],queued=clock[0],admin=False))
  return f
 def step(delta=0):
  clock[0]+=delta
  jobs={}
  w.dispatch(jobs,clock[0])
  for future in jobs.values():future.result(timeout=15)
 def get(uid):return w.read(d/'users'/uid/'state.json',{})
 sent=[]
 with patch.object(w.time,'time',side_effect=lambda:clock[0]), patch.object(w,'model',side_effect=AssertionError('unexpected model')) as model:
  for uid in ('textfirst','filesfirst','same','batches'):
   if uid=='filesfirst':
    for _ in range(5):put(uid,49,'');step()
    request=put(uid)
   else:
    request=put(uid)
    if uid!='same':step()
    if uid=='textfirst':step(100)
    for i in range(5):
     put(uid,49,'')
     if uid!='same':step(3 if uid=='batches' else 0)
    if uid=='same':
     for _ in range(5):step()
   step(4)
   assert request.exists() and not get(uid).get('pdf'),uid
   step(1)
   assert not request.exists() and len(get(uid)['pdf']['keys'])==5,uid
   put(uid,1,'全部是');step()
   assert len(get(uid)['files'])==1
  r=put('timeout')
  put('other',49,'');step()
  assert r.exists() and len(get('other')['attachments'])==1
  step(119);assert r.exists()
  step(1);assert not r.exists() and not get('timeout').get('files')
  r=put('cancel');step();put('cancel',1,'取消任务');step();step()
  assert not r.exists() and not get('cancel')['attachments']
  assert not model.called
 print('PASS: four arrival orders, confirmation, isolation, cancellation, no fallback after 120s')
 with patch.object(w,'available',return_value=True),patch.object(w,'obj',side_effect=[{'action':'file'},s,s]),patch.object(w,'build',side_effect=ValueError('overflow')):
  event=msg('生成一份PDF','trace')
  w.run(d/'dummy',event)
  record=w.read(d/'control/events'/(w.sha('event:'+event['key'])[:12]+'.json'),{})
  assert (record['attachments'],record['route'],record['stage'],record['reason'],record['attempt'])==(0,'generate_pdf','render','overflow',2)
  assert event['text'] not in str(record)
 print('PASS: redacted stage, route, attachment count and validation cause')
 def repeat_file(user,seq,content,label):
  v=msg(str(seq),user)
  v.update(text='',typ=49,label=label)
  fixture(v['key'],content)
  w.handle(v)
 with patch.object(w,'model',side_effect=AssertionError('unexpected model')) as model:
  for n in range(5):repeat_file('dup',n,str(n),'same.pdf')
  first=get('dup')['attachments']
  assert len(first)==5
  w.handle(msg(original,'dup'))
  plan=get('dup')['pdf']
  for n in range(5):repeat_file('dup',n+10,str(n),'renamed.pdf')
  assert get('dup')['pdf']==plan and get('dup')['attachments']==first
  w.handle(msg('全部是','dup'))
  assert len(get('dup')['files'])==1
  repeat_file('other-user',1,'0','different.pdf')
  assert len(get('other-user')['attachments'])==1
  old=[]
  for n in range(10):
   key=w.sha('legacy'+str(n))
   fixture(key,str(n%5))
   old.append(dict(ts=time.time(),typ=49,key=key))
  w.save(w.userdir('legacy')/'state.json',dict(attachments=old))
  with patch.object(w,'extract',side_effect=AssertionError('no extraction')):
   v=msg('全部是','legacy')
   w.handle(v)
   reply=w.read(d/'out'/(w.sha(v['key']+':1')[:32]+'.json'),{})['text']
   assert '没有待确认' in reply and '5 份' in reply
  assert [a['key'] for a in get('legacy')['attachments']]==[a['key'] for a in old[:5]]
  assert all((d/'inbox'/(a['key']+'.bin')).exists() for a in old)
  assert not model.called
 print('PASS: renamed duplicates, identical names, isolation, active plan and orphan confirmation, 10 to 5')
 with patch.object(w,'model',side_effect=AssertionError('local only')),patch.object(w,'extract',side_effect=AssertionError('no extraction')):
  for n in range(5):repeat_file('short',n,str(n),'sample.pdf')
  for text,number in [('页码2','2'),('第三页','3')]:
   w.handle(msg(text,'short'))
   assert get('short')['pdf']['task']==dict(order=[1,2,3,4,5],pages=number,op='提取')
   assert not get('short')['files']
  w.handle(msg('确认','short'))
  assert len(get('short')['files'])==1
 repeat_file('read',1,'a','sample.pdf')
 with patch.object(w,'available',return_value=True),patch.object(w,'obj',return_value={'action':'silent'}) as route,patch.object(w,'extract',return_value=[dict(type='input_text',text='fixture')]) as extract,patch.object(w,'model',return_value='ok') as answer:
  w.handle(msg('这是给小明的','read'))
  assert not extract.called and not route.call_args.args[1]
  route.return_value={'action':'read'}
  w.handle(msg('材料讲了什么？','read'))
  assert not route.call_args.args[1] and extract.call_count==1 and answer.call_args.args[1]==extract.return_value
 print('PASS: short page commands, metadata routing, on-demand reading and valid Unicode')
 draft=dict(kind='poster',plan='丰收稻田',title='我的家乡',format='png',landscape=True,outline=True,sections=['稻田金黄，丰收在望。','一粥一饭，当思来之不易。'],ready=True)
 poster='绘制一张手抄报，要求图文并茂，A4大小，横向制作。做个线稿出来'
 with patch.object(w,'available',return_value=True),patch.object(w,'model',side_effect=AssertionError('unexpected model')),patch.object(w,'ask',return_value=dict(questions='Q1',plan='数学练习',ready=True)):
  for n in range(5):repeat_file('switch',n,str(n),'test.pdf')
  w.handle(msg('页码1','switch'))
  plan=get('switch')['pdf']['task']
  problem=msg(poster,'switch')
  with patch.object(w,'obj',return_value=draft) as planner:
   w.run(d/'dummy',problem)
   assert planner.call_args.kwargs['engine']==w.PLAN
   assert w.skill('grilling') in planner.call_args.args[0]
   assert get('switch')['pending']['art'] and not get('switch').get('pdf')
  w.handle(msg('请出一套数学题','switch'))
  assert get('switch')['pending'] and not get('switch')['attachments']
  w.handle(msg('继续之前的PDF','switch'))
  assert get('switch')['pdf']['task']==plan and not get('switch').get('pending')
  w.handle(msg('恢复任务 2','stranger'))
  assert not get('stranger').get('pending')
  w.handle(msg('继续之前的数学练习','switch'))
  assert get('switch')['pending']['plan']=='数学练习'
  st=get('switch')
  st['pending']['ts']-=1801
  w.save(w.userdir('switch')/'state.json',st)
  w.handle(msg('确认','switch'))
  assert not get('switch').get('pending') and not get('switch')['files']
  w.handle(msg('继续之前的PDF，取第2页','switch'))
  assert get('switch')['pdf']['task']['pages']=='2' and not get('switch')['files']
  w.handle(msg('全部是','switch'))
  assert len(get('switch')['files'])==1
  r=put('interrupt')
  put('interrupt',1,poster)
  with patch.object(w,'obj',return_value=draft):step();step()
  assert not r.exists() and get('interrupt')['shelf'][0]['data']['waiting']==original
  w.handle(msg('删除我的记录','switch'))
  assert not get('switch')
 print('PASS: new intent interrupts PDF and waiting, isolated history, restore, expiry, drawing notice, deletion')
 from PIL import Image,ImageDraw
 import io,base64
 from pypdf import PdfReader
 assert w.intent_model('你好')==w.CHAT and w.intent_model('设计活动计划')==w.PLAN and w.intent_model('分析数学题')==w.MODEL
 sample=Image.new('RGB',(1536,1024),'white')
 ImageDraw.Draw(sample).ellipse((300,60,1250,950),outline='black',width=20)
 buf=io.BytesIO();sample.save(buf,'PNG')
 result={'output':[dict(type='image_generation_call',result=base64.b64encode(buf.getvalue()).decode())]}
 with patch.object(Path,'read_text',return_value='test'),patch.object(w.requests,'post') as post:
  res=post.return_value.__enter__.return_value
  res.status_code=503
  try:w.model('test',canvas='1536x1024')
  except RuntimeError:pass
  assert post.call_count==1
  res.status_code=200;res.json.return_value=result
  sample=w.model('test',canvas='1536x1024')
  assert post.call_args.kwargs['json']['tool_choice']=={'type':'image_generation'}
 with patch.object(w,'available',return_value=True),patch.object(w,'obj',return_value=draft) as planner,patch.object(w,'model',return_value=sample) as draw:
  w.handle(msg(poster,'art'))
  w.handle(msg('确认','other-art'))
  assert not draw.called and not get('art')['files']
  planner.return_value={'ok':True}
  confirmed=msg('确认','art')
  w.handle(confirmed);w.handle(confirmed)
  assert draw.call_count==1 and draw.call_args.kwargs['canvas']=='1536x1024'
  f=d/'files'/get('art')['files'][0]['file']
  with Image.open(f) as im:assert im.size==(3508,2480) and im.format=='PNG'
  planner.return_value=dict(draft,kind='map',sections=['春','夏','秋','冬'],landscape=False,format='pdf')
  w.handle(msg('画一张四季思维导图','map'))
  planner.return_value={'ok':True}
  w.handle(msg('全部是','map'))
  assert draw.call_count==1
  pdf=PdfReader(str(d/'files'/get('map')['files'][0]['file']))
  assert len(pdf.pages)==1 and abs(float(pdf.pages[0].mediabox.width)-595)<1 and abs(float(pdf.pages[0].mediabox.height)-842)<1
  planner.return_value=draft
  w.handle(msg(poster,'reject'))
  planner.return_value={'ok':False}
  w.run(d/'dummy',msg('全部是','reject'))
  assert not get('reject')['files'] and not get('reject').get('pending')
 print('PASS: routing, confirmation isolation, single image attempt, PNG, A4 map PDF, review rejection')
 user='conversation'
 calls=[]
 def say(t,ref=None,uid=user):
  calls.append(t)
  v=msg(t,uid);v['key']=w.sha(v['key']+str(len(calls)));v['file_ref']=ref
  w.handle(v)
  return w.read(d/'out'/(w.sha(v['key']+':1')[:32]+'.json'),{}).get('text')
 with patch.object(w,'model',side_effect=AssertionError('unexpected model')) as model:
  for i in range(2):repeat_file(user,i,str(i),'test.pdf')
  say(original);say('顺序 2,1');say('全部是')
  first=get(user)['files'][0]
  ref=w.sha('test-ref')
  w.save(d/'receipts'/('ref-'+ref+'.json'),dict(file=first['file']))
  assert not say('再取第二页')
  second=get(user)['files'][-1]
  assert second['origin']['task']==dict(op='提取',pages='2',order=[2,1])
  assert '告诉我' in say('已经做了第三页',ref)
  assert len(get(user)['files'])==2
  assert '没能对应' in say('再取第二页',ref,'someone-else')
  assert '没能对应' in say('再取第三页',w.sha('unknown'))
  assert not say('帮我换成 Word',ref)
  assert get(user)['files'][-1]['file'].endswith('.docx')
  from docx import Document
  assert len(Document(str(d/'files'/get(user)['files'][-1]['file'])).inline_shapes)==2
  for text in ('[破涕为笑]','收到','谢谢','哈哈','😂'):assert not say(text)
  assert '已结束' in say('结束当前任务')
  assert not get(user).get('last') and len(get(user)['files'])==3
  assert '请指定' in say('再取页码4生成一份')
  assert not say('再取第三页',ref)
  assert get(user)['files'][-1]['origin']['task']['pages']=='3'
  assert not model.called
 print('PASS: PDF continuation, explicit quote, status, quiet, termination, Word, user isolation')
 with patch.object(w.threading,'Timer') as clock_timer,patch.object(w,'queue') as send:
  fast=msg('帮助','fast')
  w.run(d/'dummy',fast)
  assert clock_timer.call_args.args[0]==15 and clock_timer.return_value.cancel.called
  assert send.call_count==1 and '1/3' not in send.call_args.args[1]
  send.reset_mock()
  def slow(v):
   clock_timer.call_args.args[1]()
  with patch.object(w,'handle',side_effect=slow):
   w.run(d/'dummy',msg('制作文档','slow'))
  assert send.call_count==1 and send.call_args.args[0].endswith('progress')
  send.reset_mock()
  def stop(v):
   w.save(d/'inbox/stop.json',msg('停止处理','stop'))
   w.finish(v)
   raise AssertionError('cancel missed')
  with patch.object(w,'handle',side_effect=stop):
   w.run(d/'dummy',msg('制作文档','stop'))
  assert not send.called
  (d/'inbox/stop.json').unlink()
 assert '排版' in say('为什么没有执行成功',uid='trace')
 print('PASS: one progress at 15s, fast completion, in-flight stop, explain failure')
