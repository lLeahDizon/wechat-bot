"""Privileged fixed readers. No caller-supplied command, SQL, filename or URL."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import urllib.request

ROOT=Path('/opt/sub2api-wechat-bot')
CONTAINERS={'gateway':'sub2api','database':'sub2api-postgres','cache':'sub2api-redis',
            'responder':'sub2api-wechat-astrbot','wechat':'sub2api-wechat-native'}
POST_ROUTES={'/v1/responses','/v1/chat/completions','/v1/completions'}
MODEL_ID=re.compile(r'^(?:gpt|o[1-9]|claude|gemini|\*)[A-Za-z0-9.*_+-]{0,78}$')


def command(args,timeout=3):
    result=subprocess.run(args,capture_output=True,text=True,timeout=timeout,
                          env={**os.environ,'LC_ALL':'C'})
    if result.returncode or len(result.stdout)>131072:raise OSError('reader_unavailable')
    return result.stdout


def percentile(values,percent):
    if not values:return None
    values=sorted(values);position=(len(values)-1)*percent
    low,high=math.floor(position),math.ceil(position)
    return round(values[low]+(values[high]-values[low])*(position-low),2)


def gateway_logs(path,minutes,now=None,byte_limit=8*1024*1024,start=None):
    """Read bounded tail, discard identities/bodies before returning any data."""
    now=time.time() if now is None else now
    start=now-minutes*60 if start is None else start
    with path.open('rb') as handle:
        size=os.fstat(handle.fileno()).st_size
        offset=max(0,size-byte_limit);handle.seek(offset);raw=handle.read(byte_limit)
    if offset:raw=raw.partition(b'\n')[2]
    earliest=None;count=errors=client_errors=0;durations=[];invalid=0
    if raw and not raw.endswith(b'\n'):invalid+=1
    for line in raw.splitlines():
        try:
            item=json.loads(line);stamp=item.get('ts')
            if not isinstance(stamp,(int,float)) or not math.isfinite(stamp):continue
            earliest=stamp if earliest is None else min(earliest,stamp)
            if not start<=stamp<=now:continue
            request=item.get('request') or {};uri=request.get('uri','')
            if request.get('method')!='POST' or not isinstance(uri,str) or uri.split('?',1)[0] not in POST_ROUTES:continue
            status=item.get('status')
            if type(status) is not int or not 100<=status<=599:continue
            count+=1;errors+=status>=500;client_errors+=400<=status<500
            duration=item.get('duration')
            if isinstance(duration,(int,float)) and math.isfinite(duration) and 0<=duration<86400:
                durations.append(duration*1000)
        except (ValueError,TypeError,AttributeError):invalid+=1
    complete=earliest is not None and earliest<=start and invalid==0
    return {'metric':'gateway_http_5xx','window_minutes':minutes,'coverage_complete':complete,
        'observed_completed_requests':count,'http_5xx':errors,'http_4xx':client_errors,
        'http_5xx_rate':round(errors/count,6) if count and complete else None,
        'completed_http_duration_p95_ms':percentile(durations,.95) if complete else None,
        'requested_start_epoch':start,'requested_end_epoch':now,
        'limitations':'bounded_current_log_not_rotated_logs_or_http_200_stream_errors_or_ws_turns'}


class Sources:
    def __init__(self,root=ROOT):
        self.root=root
        self.lock=threading.RLock()
        self.cpu_previous=None
        self.cpu_value=None

    def sql(self,select):
        return self._sql(select, ['docker','exec','-i','sub2api-postgres','psql','-X','-qAt',
            '-U','bot_diagnostics_ro','-d','sub2api','-v','ON_ERROR_STOP=1'])

    def cpr_sql(self, select):
        password=(self.root/'diagnostics/cpr-reader-password').read_text().strip()
        if not re.fullmatch(r'[a-f0-9]{48}',password):
            raise OSError('cpr_reader_unavailable')
        args=['docker','exec','-i','codex-proxy-rs-postgres-1','sh','-c',
            'IFS= read -r PGPASSWORD && export PGPASSWORD && exec psql -XqAt -U wechat_cpr_ro -d codex_proxy -v ON_ERROR_STOP=1']
        return self._sql(select,args,password+'\n')

    def _sql(self,select,args,prefix=''):
        # The role sees only dedicated views. SQL text is constructed solely by
        # the fixed methods below after protocol validation, never by the model.
        text="BEGIN READ ONLY; SET LOCAL statement_timeout='2500ms'; SET LOCAL lock_timeout='500ms'; "+select+'; ROLLBACK;'
        result=subprocess.run(args,input=prefix+text,capture_output=True,text=True,timeout=4)
        if result.returncode or len(result.stdout)>32768:raise OSError('database_reader_unavailable')
        # json_agg(row) may include literal formatting newlines between rows.
        # psql -qAt emits this one SELECT value without transaction tags.
        try:value=json.loads(result.stdout.strip())
        except ValueError:raise OSError('database_reader_format') from None
        if not isinstance(value,(dict,list)):raise OSError('database_reader_format')
        return value

    def resources(self):
        with self.lock:
            counters=[int(x) for x in Path('/proc/stat').read_text().splitlines()[0].split()[1:9]]
            total,idle=sum(counters),counters[3]+counters[4];stamp=time.monotonic()
            if self.cpu_previous and stamp-self.cpu_previous[0]>=5:
                _,old_total,old_idle=self.cpu_previous
                if total>old_total:self.cpu_value=round(100*(1-(idle-old_idle)/(total-old_total)),2)
                self.cpu_previous=(stamp,total,idle)
            elif self.cpu_previous is None:self.cpu_previous=(stamp,total,idle)
            memory={line.split(':',1)[0]:int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()}
            fs=os.statvfs(self.root);free=fs.f_bavail*fs.f_frsize;capacity=fs.f_blocks*fs.f_frsize
            size=None
            try:
                stored=json.loads((self.root/'admin-evidence/storage-status.json').read_text())
                if time.time()-stored['captured_at']<120:size=stored['bot_data_bytes']
            except (OSError,ValueError,KeyError,TypeError):pass
            return {'cpu_percent':self.cpu_value,'memory_available_percent':round(100*memory['MemAvailable']/memory['MemTotal'],2),
                'memory_available_mib':round(memory['MemAvailable']/1024,2),'disk_available_percent':round(100*free/capacity,2),
                'disk_available_gib':round(free/1024**3,2),'bot_data_mib':round(size/1024**2,2) if size is not None else None,
                'bot_data_gib':round(size/1024**3,4) if size is not None else None}

    def services(self):
        result={}
        deadline=time.monotonic()+3
        for label,name in CONTAINERS.items():
            try:
                remaining=deadline-time.monotonic()
                if remaining<=0:raise OSError('reader_budget')
                raw=command(['docker','inspect','--format','{{.State.Running}} {{if .State.Health}}{{.State.Health.Status}}{{else}}unknown{{end}} {{.State.OOMKilled}}',name],timeout=min(1,remaining))
                running,health,oom=raw.strip().split()
                result[label]={'observed':True,'running':running,'health':health if health in {'healthy','unhealthy','starting'} else 'unknown',
                    'oom':oom=='true'}
                result[label]['running']=running=='true'
            except (OSError,ValueError,subprocess.TimeoutExpired):result[label]={'observed':False,'running':None,'health':'unknown','oom':False}
        try:
            proc=subprocess.run(['systemctl','is-active','caddy'],capture_output=True,text=True,timeout=max(.01,min(.5,deadline-time.monotonic())))
            state=proc.stdout.strip();observed=state in {'active','inactive','failed','activating','deactivating'}
            result['proxy']={'observed':observed,'running':state=='active' if observed else None}
        except (OSError,subprocess.TimeoutExpired):result['proxy']={'observed':False,'running':None}
        return result

    def host(self):
        loads=[float(v) for v in Path('/proc/loadavg').read_text().split()[:3]]
        memory={line.split(':')[0]:int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()}
        received=sent=0
        for line in Path('/proc/net/dev').read_text().splitlines()[2:]:
            name,values=line.split(':',1);values=values.split()
            if name.strip()!='lo':received+=int(values[0]);sent+=int(values[8])
        established=waiting=0
        for filename in ['/proc/net/tcp','/proc/net/tcp6']:
            for line in Path(filename).read_text().splitlines()[1:]:
                state=line.split()[3];established+=state=='01';waiting+=state=='06'
        return {'load_1m':loads[0],'load_5m':loads[1],'load_15m':loads[2],
            'uptime_hours':round(float(Path('/proc/uptime').read_text().split()[0])/3600,2),
            'swap_total_mib':round(memory['SwapTotal']/1024,2),
            'swap_used_mib':round((memory['SwapTotal']-memory['SwapFree'])/1024,2),
            'process_count':sum(p.name.isdigit() for p in Path('/proc').iterdir()),
            'tcp_established':established,'tcp_time_wait':waiting,
            'network_received_mib':round(received/1024**2,2),'network_sent_mib':round(sent/1024**2,2),
            'network_counter_scope':'all_non_loopback_interfaces_since_boot_not_internet_throughput'}

    def database(self):
        return self.sql("SELECT json_build_object('connections',numbackends,'committed_transactions',xact_commit,"
            "'rolled_back_transactions',xact_rollback,'deadlocks',deadlocks,'blocks_read',blks_read,"
            "'blocks_hit',blks_hit,'temporary_mib',round(temp_bytes/1048576.0,2),"
            "'database_mib',round(pg_database_size(datid)/1048576.0,2),"
            "'scope','cumulative_database_statistics_not_individual_query_text') "
            "FROM pg_stat_database WHERE datname=current_database()")

    def health(self):
        try:
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open('http://127.0.0.1:8080/health',timeout=1) as response:
                data=json.loads(response.read(8192))
                return {'service':'healthy' if response.status==200 and data.get('status')=='ok' else 'degraded'}
        except (OSError,ValueError):return {'service':'unavailable'}

    def traffic(self,window,start=None,end=None):
        result={}
        try:result['gateway']=gateway_logs(Path('/var/log/caddy/sub2api-access.log'),window,now=end,start=start)
        except (OSError,ValueError):result['gateway']={'metric':'gateway_http_5xx','coverage_complete':False,'http_5xx_rate':None}
        try:
            result['metered']=self.sql("SELECT json_build_object('metered_records',count(*),"
                "'metered_duration_p50_ms',percentile_cont(0.5) WITHIN GROUP(ORDER BY duration_ms) FILTER(WHERE duration_ms>=0),"
                "'metered_duration_p95_ms',percentile_cont(0.95) WITHIN GROUP(ORDER BY duration_ms) FILTER(WHERE duration_ms>=0),"
                "'metered_ttfb_p95_ms',percentile_cont(0.95) WITHIN GROUP(ORDER BY first_token_ms) FILTER(WHERE first_token_ms>=0)) "
                'FROM bot_diagnostics.metered WHERE '+self.time_filter(window,start,end))
        except (OSError,ValueError,subprocess.TimeoutExpired):result['metered']={'state':'unavailable'}
        return result

    def time_filter(self,window,start=None,end=None):
        if start is not None and end is not None:
            return f'created_at>=to_timestamp({int(start)}) AND created_at<to_timestamp({int(end)})'
        return f"created_at>=now()-interval '{window} minutes'"

    def events(self,window,start=None,end=None):
        return self.sql("SELECT json_build_object('final_failure_event_rows',count(*) FILTER(WHERE is_failure),"
            "'logged_failure_requests_with_id',count(DISTINCT request_identity) FILTER(WHERE is_failure),"
            "'failure_events_missing_identity',count(*) FILTER(WHERE is_failure AND request_identity IS NULL),"
            "'recovered_upstream_error_event_rows',count(*) FILTER(WHERE recovered),"
            "'recorded_upstream_context_entries',coalesce(sum(context_entries),0),"
            "'limitations','events_are_not_unique_end_to_end_requests') "
            'FROM bot_diagnostics.error_events WHERE '+self.time_filter(window,start,end))

    def history(self,start,end):
        import sqlite3
        path=self.root/'diagnostics/monitor.sqlite'
        db=sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=1)
        try:
            deadline=time.monotonic()+2
            db.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
            rows=db.execute('SELECT at,data FROM samples WHERE at>=? AND at<? ORDER BY at LIMIT 1001',(start,end)).fetchall()
        finally:db.close()
        truncated=len(rows)>1000;rows=rows[:1000]
        metrics={name:[] for name in ('cpu_percent','memory_available_percent','disk_available_percent')}
        for _,raw in rows:
            data=json.loads(raw).get('resources',{})
            for name,values in metrics.items():
                value=data.get(name)
                if type(value) in {int,float} and math.isfinite(value):values.append(value)
        return {'sample_count':len(rows),'truncated':truncated,'sample_limit':1000,
            'first_sample_epoch':rows[0][0] if rows else None,'last_sample_epoch':rows[-1][0] if rows else None,
            'requested_start_epoch':start,'requested_end_epoch':end,'coverage':'retained_samples_only_not_continuous_evidence',
            'metrics':{name:{'min':min(values) if values else None,'max':max(values) if values else None,
                'mean':round(sum(values)/len(values),2) if values else None} for name,values in metrics.items()}}

    def configuration(self):
        data=self.sql("SELECT json_build_object('accounts',(SELECT row_to_json(a) FROM bot_diagnostics.account_summary a),"
            "'mappings',(SELECT coalesce(json_agg(x),'[]'::json) FROM "
            '(SELECT source_model,target_model FROM bot_diagnostics.model_mapping LIMIT 30) x))')
        return {'account_availability':data['accounts'],'model_mappings':[x for x in data['mappings']
            if MODEL_ID.fullmatch(x['source_model']) and MODEL_ID.fullmatch(x['target_model'])],
            'excluded_mapping_entries':sum(not (MODEL_ID.fullmatch(x['source_model']) and MODEL_ID.fullmatch(x['target_model'])) for x in data['mappings']),
            'account_identity_disclosed':False,'authentication_probe_performed':False}

    def token_usage(self,target,period,window):
        subjects=['flower','gentle'] if target=='both' else target
        data=self.member_usage(subjects,['tokens'],period,window,False)
        return {**data,'items':data['token_items']}

    def account_quota(self):
        from guard.account_quota import account_snapshots
        rows=self.cpr_sql("""SELECT coalesce(json_agg(q ORDER BY q.account_slot NULLS LAST,q.record_order NULLS LAST),'[]'::json)
 FROM (SELECT * FROM wechat_cpr.quota
       WHERE account_slot IS NULL OR (account_slot<=8 AND record_order<=16)) q""")
        data=account_snapshots(rows)
        return {'source':'cpr',**data}

    def member_usage(self,target,metrics,period,window,rank,range_start_epoch=None,range_end_epoch=None):
        from diagnostics.protocol import validate
        params=dict(op='member_usage',target=target,metrics=metrics,period=period,window_minutes=window,rank=rank)
        if period=='range':params.update(range_start_epoch=range_start_epoch,range_end_epoch=range_end_epoch)
        validate(params)
        if period=='today':start="date_trunc('day', now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'"
        elif period=='window':start=f"now()-interval '{window} minutes'"
        elif period=='range':start=f'to_timestamp({range_start_epoch})'
        else:start='to_timestamp(0)'
        end=f'LEAST(to_timestamp({range_end_epoch}), now())' if period=='range' else 'now()'
        if rank:
            data=self.cpr_sql(f"SELECT wechat_cpr.ranking({start},{end})")
            if period=='all' and data['coverage']=='partial':
                data['coverage']='available'
        else:
            data=self._member_totals(target,metrics,period,start,end)
        data.update(period=period,window_minutes=window if period=='window' else None,rank=rank)
        if period=='range':data.update(range_start_epoch=range_start_epoch,range_end_epoch=range_end_epoch)
        return data

    def _member_totals(self,target,metrics,period,start,end):
        subjects=[target] if isinstance(target,str) else target
        selector='u.subject IN ('+','.join("'"+x+"'" for x in subjects)+')'
        def items(fields,order):
            return f"coalesce((SELECT json_agg(x) FROM (SELECT subject,binding_available,{fields} FROM usage ORDER BY {order},subject LIMIT 10) x),'[]'::json)"
        return self.cpr_sql(f"""
            WITH bounds AS (
                SELECT {start} AS requested_start, {end} AS requested_end, available_since
                FROM wechat_cpr.coverage
            ), usage AS (
                SELECT u.* FROM bounds t CROSS JOIN LATERAL
                    wechat_cpr.usage(t.requested_start,t.requested_end) u WHERE {selector}
            )
            SELECT json_build_object('source','cpr',
                'token_items',{items('total_tokens','total_tokens DESC') if 'tokens' in metrics else "'[]'::json"},
                'usd_items',{items('usd_amount,cost_incomplete,cost_estimated','usd_amount::numeric DESC NULLS LAST') if 'usd' in metrics else "'[]'::json"},
                'covered_since',extract(epoch FROM t.available_since)::bigint,
                'coverage',CASE WHEN t.requested_end <= t.available_since THEN 'unavailable'
                   WHEN t.requested_start < t.available_since AND '{period}' <> 'all' THEN 'partial' ELSE 'available' END)
            FROM bounds t
        """)

    def connectivity(self):
        # A child deadline also bounds DNS resolution, which socket timeouts do
        # not consistently bound. Targets and program text are compile-time.
        source="""import socket,ssl,time,json
result={'path':'host_direct','authenticated_probe':False}
for label,host in [('service','api.apiroute.asia'),('public_upstream','chatgpt.com')]:
 start=time.monotonic()
 try:
  with socket.create_connection((host,443),timeout=1) as raw:
   with ssl.create_default_context().wrap_socket(raw,server_hostname=host):pass
  result[label]={'tls_verified':True,'elapsed_ms':round((time.monotonic()-start)*1000,2)}
 except OSError:result[label]={'tls_verified':False}
result['limitations']='does_not_verify_account_auth_or_container_proxy_path'
print(json.dumps(result))
"""
        return json.loads(command(['/usr/bin/python3','-c',source],timeout=3))

    def overview(self):
        return {'health':self.health(),'resources':self.resources(),'services':self.services()}

    def execute(self,request):
        from .protocol import validate
        request=validate(request)
        op=request['op'];window=request['window_minutes']
        end=request.get('range_end_epoch',int(time.time()));start=request.get('range_start_epoch',end-window*60)
        if op in {'overview','services','resources','host','database','configuration','connectivity'}:return getattr(self,op)()
        if op in {'traffic','events'}:return getattr(self,op)(window,start,end)
        if op=='history':return self.history(start,end)
        if op in {'exposure','firewall','ssh','versions','backups'}:
            from . import security
            if op=='ssh':return security.ssh_events(start,end)
            if op=='backups':return security.backups(self.root)
            return getattr(security,op)()
        if op=='account_quota':return self.account_quota()
        if op=='token_usage':return self.token_usage(request['target'],request['period'],window)
        if op=='member_usage':return self.member_usage(request['target'],request['metrics'],request['period'],window,
            request['rank'],request.get('range_start_epoch'),request.get('range_end_epoch'))
        raise ValueError('operation_not_allowed')
