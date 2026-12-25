import json,time,os,stat,shutil
from pathlib import Path
settings=json.loads(Path(__file__).with_name('rules').joinpath('retention.md').read_text())
RECORDS,ATTACHMENTS,TEMPORARY=(settings[k] for k in ('records','attachments','temporary'))
if (RECORDS,ATTACHMENTS,TEMPORARY)!=(365,30,1):raise ValueError('unexpected retention')
now=time.time()
data=Path('/var/lib/homework-bot')
for path,days in [(Path('/etc/homework-bot/archive'),RECORDS),(data/'seed',RECORDS),(data/'files',RECORDS),(data/'receipts',RECORDS),(data/'months',RECORDS),(data/'inbox',ATTACHMENTS),(data/'out',TEMPORARY)]:
 for f in path.iterdir():
  st=f.lstat()
  if stat.S_ISREG(st.st_mode) and now-st.st_mtime>=days*86400:f.unlink(missing_ok=True)
for f in [data/'control'/'topics.json',data/'control'/'preferences.json']:
 if f.exists() and now-f.lstat().st_mtime>=RECORDS*86400:f.unlink(missing_ok=True)
if shutil.disk_usage(data).free<5*1024**3:print('WARNING less than 5 GiB available',flush=True)

for f in (data/'control'/'events').glob('*.json'):
 if stat.S_ISREG(f.lstat().st_mode) and now-f.lstat().st_mtime>=7*86400:
  f.unlink(missing_ok=True)
