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
 import shutil,zipfile,json
 from unittest.mock import MagicMock
 def upload(n,fail=False):
  v=msg(n,'pdf');v.update(typ=-1 if fail else 49,text='',label=n+'.pdf')
  if not fail:shutil.copyfile(d/'test.pdf',d/'inbox'/(v['key']+'.bin'))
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
 print('PASS: alert deduplication, 7 day expiry, bounded HTTP retries')

 with patch.object(w,'available',return_value=True),patch.object(w,'obj',return_value={'action':'unsupported','need':'schedule'}):
  w.run(d/'dummy',msg('定时操作','gap'))
 log=list((d/'control'/'events').glob('*.json'))
 assert len(log)==1 and json.loads(log[0].read_text())['reason']=='schedule'
 assert len([p for p in (d/'out').glob('*.json') if '自定义定时任务 Skill' in p.read_text()])==1
 print('PASS: missing skill logged and group alert queued offline')
