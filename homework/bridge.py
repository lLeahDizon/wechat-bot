"""Host relay. Only the pinned group is read or sent to. No model-supplied paths or commands."""
import hashlib,json,time,os,sys,subprocess,datetime,secrets,shutil,re,stat
from pathlib import Path
sys.path.insert(0,'/opt/sub2api-wechat-bot/code/admin')
import native_control as n
B=json.loads(Path('/etc/homework-bot/binding.json').read_text())
GROUP=B['group']; assert GROUP.endswith('@chatroom') and B['account']==n.account_id()
assert GROUP!=json.load(open(n.ROOT/'config/policy.json'))['group_id']
D=Path('/var/lib/homework-bot')
STATE=Path('/etc/homework-bot/cursor.json')
WX=['docker','exec','sub2api-wechat-native']
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def wx(*args):return n.cli(list(args),B['account'],timeout=65)
def save(p,obj,worker=False):
 q=p.with_suffix('.'+secrets.token_hex(10))
 with q.open('x') as f:f.write(json.dumps(obj))
 if worker:os.chown(q,10002,10002,follow_symlinks=False)
 q.replace(p)
def transfer(src,dst,upload):
 path='/tmp/hw-'+secrets.token_hex(8)
 if upload:path+='/'+dst
 try:
  if upload:
   subprocess.run(WX+['mkdir','-m','700',path.rsplit('/',1)[0]],check=True)
   with src.open('rb') as f:subprocess.run(['docker','exec','-i',WX[-1],'sh','-c','cat > "$1"','sh',path],stdin=f,timeout=25,check=True)
   return wx('messages','send',GROUP,'--file',path,'--idempotency-key','family-'+src.stem)
  wx('messages','media',GROUP,src,'--output',path,'--wait','32')
  with dst.open('xb') as f:subprocess.run(WX+['cat',path],stdout=f,timeout=25,check=True)
  if not 0<dst.stat().st_size<=48*1024**2:raise ValueError()
  os.chown(dst,10002,10002,follow_symlinks=False)
 finally:
  subprocess.run(WX+['rm','-f',path],timeout=8)
  if upload:subprocess.run(WX+['rmdir',path.rsplit('/',1)[0]],timeout=8)
# Native accepts a send before the final server message ID may be available.
links={}
def link_file(key,filename,result):
 if result.get('threadId') not in (None,GROUP):return
 sid=result.get('serverMessageId')
 if not sid or str(sid)=='0':return
 save(D/'receipts'/('ref-'+sha(str(sid))+'.json'),{'file':filename},True)
 links.pop(key,None)

def refresh_links():
 for key,(filename,until) in list(links.items())[:3]:
  if time.monotonic()>until:
   links.pop(key,None);continue
  try:link_file(key,filename,wx('messages','sends','lookup','--idempotency-key','family-'+key))
  except Exception:continue

def send(p):
 assert re.fullmatch('[a-f0-9]{32}',p.stem)
 if p.is_symlink() or p.stat().st_size>40000:raise ValueError()
 a=json.loads(p.read_text())
 if 'text' in a:
  r=wx('messages','send',GROUP,'--text',a['text'][:3500],'--idempotency-key','family-'+p.stem)
 else:
  ext=a['ext'];assert ext in ['docx','pdf','xlsx','zip','png']
  f=D/'out'/(p.stem+'.'+ext)
  if not stat.S_ISREG(f.lstat().st_mode) or not 0<f.stat().st_size<45000000:raise ValueError()
  r=transfer(f,re.sub(r'[^\w-]','',a['name'])[:45]+'.'+ext,True)
 if r.get('state') not in ('accepted','sent','delivered'):raise RuntimeError('unconfirmed')
 print('accepted',p.stem[:8],a.get('ext','text'),flush=True)
 save(D/'receipts'/p.name,{'accepted':time.time()},True)
 p.unlink()
 if 'ext' in a:
  f.unlink(missing_ok=True)
  if re.fullmatch(r'[a-f0-9]{64}\.(pdf|docx|xlsx|zip|png)',a.get('source','')):
   links[p.stem]=(a['source'],time.monotonic()+120)
   link_file(p.stem,a['source'],r)
def receive():
 state=json.loads(STATE.read_text()) if STATE.exists() else {'at':int(time.time()),'seen':[]}
 if not STATE.exists():save(STATE,state)
 batch=[];cursor=None
 for _ in range(10):
  a=wx('messages','list',GROUP,'--limit','50',*(['--cursor',cursor] if cursor else []))
  batch+=a['items'];cursor=a.get('nextCursor')
  if not cursor or any(v['id'] in state['seen'] for v in a['items']):break
 for v in sorted(reversed(batch),key=lambda v:v['createdAt']):
  if v['direction']!='incoming' or v['threadId']!=GROUP or not v.get('senderId'):continue
  ts=datetime.datetime.fromisoformat(v['createdAt'].replace('Z','+00:00')).timestamp()
  mid=v['id'];key=sha(mid)
  if ts<state['at'] or mid in state['seen']:continue
  who=sha(v['senderId']);typ=v['type'];text=(v.get('body') or '')[:10000]
  label=''
  if typ==49 and v.get('appMessageType')==6:
   m=re.search(r'([^/\\\n]{1,90}\.pdf)$',text.strip(),re.I)
   if m:label=m[1].removeprefix('[文件]').strip()
  if typ==34:
   typ=-3;text=''
  elif typ==49 and v.get('appMessageType')==19:
   typ=-2;text=''
  elif typ in (3,43) or (typ==49 and v.get('appMessageType')==6):
   marker=D/'inbox'/(who+'.receiving')
   marker.touch()
   dest=D/'inbox'/(key+'.bin')
   try:
    for attempt in range(2):
     dest.unlink(missing_ok=True)
     try:
      transfer(mid,dest,False);break
     except (TimeoutError,subprocess.TimeoutExpired,RuntimeError):
      if attempt:raise
      time.sleep(1)
    text='';typ=3 if typ==3 else 43 if typ==43 else 49
   except Exception:
    dest.unlink(missing_ok=True);typ=-1
  elif typ==1 or (typ==49 and v.get('appMessageType')==57):typ=1
  else:continue
  q=v.get('quote') or {}
  quoted=None
  if q.get('type')==49 and q.get('appMessageType')==6:
   quoted=sha(str(q['serverId'])) if q.get('direction')=='outgoing' and q.get('serverId') else 'unknown'
  state['sequence']=state.get('sequence',0)+1
  save(D/'inbox'/('%016d-%012d-%s.json'%(ts*1000,state['sequence'],key)),dict(uid=who,file_ref=quoted,peer_quote=bool(q.get('direction')=='incoming' and q.get('senderId')!=v.get('senderId')),queued=time.time(),label=label,admin=who==B['owner'],ts=ts,key=key,text=text,typ=typ,quote=(q.get('embeddedText') or '')[:3000] if q.get('state')=='embedded' else ''),True)
  if typ in (-1,3,43,49):
   marker.unlink(missing_ok=True)
  state['seen']=(state['seen']+[mid])[-1200:]
  state['at']=max(state['at'],ts-300)
  save(STATE,state)
if __name__=='__main__':
 os.umask(0o077)
 while True:
  for p in sorted((D/'out').glob('*.json'),key=lambda p:p.stat().st_mtime_ns):
   try:send(p)
   except Exception as e:
    print('send error',type(e).__name__,flush=True)
    if p.exists():p.rename(p.with_suffix('.failed'))
  refresh_links()
  try:receive()
  except Exception as e:print('receive error',type(e).__name__,flush=True)
  time.sleep(2 if any((D/'inbox').glob('*.json')) else 4)
