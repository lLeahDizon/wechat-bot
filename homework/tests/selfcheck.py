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
