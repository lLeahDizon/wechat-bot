"""Per-sender work in progress. Never treat a resume request as consent."""
import re
import conversation as c

TIMEOUT = 30 * 60
FIELDS = ('pdf','pending','last','retry_text','replace','attachments','blocked','waiting')
TOPICS = ('数学','语文','英语','手抄报','线稿','默写','口算','分数','作文','阅读','试卷','练习','PDF','Word','Excel','图片','视频')
DRAW = re.compile(r'线稿|手抄报|插画|海报|绘画|涂色画|涂色图|思维导图|画一[幅张个]|生成.{0,5}(图片|图像)')
NEW = re.compile(r'新任务|另一个需求|换个话题|手抄报|线稿|帮我写|写一|画一|做一|制作|请问|是什么|为什么|怎么|如何|[？?]|出一|出.{0,8}题|默写|试卷|练习|生成')
RESUME = re.compile(r'^(?:请|帮我|再)*(?:继续|恢复|接着|再处理|重新处理)(?:处理|做)?(.*)$')
CORRECTION = re.compile(r'^(?:Q?\d+\s*[=＝]|改成|改为|改一下|换成|再加|增加|减少|不要|只要|保持|按照|补充|调整|还是用|每页|题量|难度)',re.I)


def drawing(t):
    return bool(DRAW.search(t) and not re.search(r'怎么|如何|建议|思路|只要文字|文案|教程|排版方案|步骤|能不能|是什么|支持吗|转图片|转为图片|转(?:成|为)?(?:PDF|pdf|Word)|不要画|不用画|不需要画',t)
                and re.search(r'做|画|绘制|生成|制作|出一|来一|给我|设计|帮我|想要|我要|线稿$|思维导图$|手抄报$|海报$',t))


def standalone(t):
    return bool(NEW.search(t) and not CORRECTION.search(t) and not c.quiet(t))


def unrelated(h,t,operation,linked):
    if c.SELECT.match(t):
        return False
    if drawing(t):
        if (h.get('pending') or {}).get('art') and not re.search('新任务|另一个需求|换个话题',t):return False
        return bool(h.get('pdf') or h.get('pending') or h.get('last') or h.get('retry_text') or 'replace' in h)
    if h.get('pdf'):
        if c.page_number(t) is not None or re.match(r'^(?:文件)?(?:页码|页序|顺序|文件序号|全部页|所有页)',t):
            return False
        return not operation or bool(re.search('怎么|如何|为什么|是什么|教程',t))
    if h.get('pending'):
        if re.search('换个话题|新任务|另一个需求',t):return True
        if h['pending'].get('art') and re.search(r'横向|竖向|纵向|黑白|彩色|打印|线稿|格式|改为|标题|PNG',t,re.I) and not re.search('试卷|练习|出题',t):return False
        if CORRECTION.search(t) or re.search('再来|再出|重新生成|换一套|再加|调整排版',t):
            return False
        return standalone(t) or bool(operation)
    if h.get('retry_text') or 'replace' in h or any(a['typ']==-1 for a in h.get('attachments',[])):
        return standalone(t) and not linked
    if h.get('last') and not h.get('attachments'):
        return standalone(t) and not re.search(r'再来|再出|改成|重新生成|再加|换一套|调整排版|刚才|上次|之前',t)
    if h.get('history') and not h.get('attachments'):
        return standalone(t) and not re.search('再来|再出|重新生成|刚才|之前|上次|这个|上述',t)
    return False


def park(h,now):
    data={k:h.pop(k) for k in FIELDS if k in h}
    data['history']=[r for r in h.pop('history',[]) if r['ts']>=h.get('ended',0)]
    h['history']=[]
    h.update(attachments=[],ended=now)
    h.pop('failure',None)
    if not any(data.values()):
        return
    number=h.get('task_number',0)+1
    h['task_number']=number
    h.setdefault('shelf',[]).append(dict(number=number,ts=now,data=data))


def expire(h,now,records,attachments):
    if h.get('previous'):
        old=h.pop('previous')
        seq=h.get('task_number',0)+1
        h['task_number']=seq
        h.setdefault('shelf',[]).insert(0,dict(number=seq,ts=old['ts'],data={k:v for k,v in old.items() if k!='ts' and v is not None}))
    active=h.get('pdf') or h.get('pending')
    if active and now-active['ts']>=TIMEOUT:
        park(h,now)
    keep=[]
    for entry in h.get('shelf',[]):
        data=entry['data']
        if now-entry['ts']>=records*86400:continue
        if any(now-a['ts']>=attachments*86400 for a in data.get('attachments',[])):continue
        data['history']=[r for r in data.get('history',[]) if now-r['ts']<records*86400]
        for k in ('last','pending','pdf'):
            if data.get(k) and now-data[k]['ts']>=records*86400:data.pop(k)
        if any(data.values()):keep.append(entry)
    h['shelf']=keep


def description(data):
    if data.get('pdf'):
        task=data['pdf']['task']
        return 'PDF '+task['op']+' '+str(len(data['attachments']))+' 份，页码 '+(task['pages'] or '全部')
    if data.get('waiting'):return '等待附件'
    if data.get('retry_text') or 'replace' in data:return '待补发附件'
    return ' '.join(topics(data)) or ('附件' if data.get('attachments') else '对话')


def topics(data):
    text=' '.join([str((data.get(k) or {}).get('plan','')) for k in ('pending','last')]+
                  [m.get('user','') for m in data.get('history',[])])
    return [s for s in TOPICS if s.lower() in text.lower()]


def choose(h,t):
    listing=t in ('我的任务','历史任务','查看历史任务')
    match=RESUME.fullmatch(c.plain(t))
    if not listing and not match:return None
    tail='' if listing else match[1].strip()
    number=re.fullmatch(r'(?:任务|第)\s*(\d+)\s*(?:个任务)?',tail)
    if not listing and not number and not re.search('之前|上次|以前|先前|刚才|原来|上一个|历史|那份|那个|原先|前面',tail):
        return None
    items=list(reversed(h.get('shelf',[])))
    automatic=not listing
    if number:
        items=[e for e in items if e['number']==int(number[1])]
    elif not listing:
        keys=[k for k in TOPICS if k.lower() in tail.lower()]
        if keys:
            items=[e for e in items if all(k in description(e['data']) or k in topics(e['data']) for k in keys)]
        elif tail in ('上次任务','上一个任务','上次的任务'):
            items=items[:1]
        else:
            # A fragment such as “之前的鸡兔同笼” can identify a specific exercise.
            words=re.sub(r'之前|上次|以前|先前|刚才|原来|上一个|历史|那份|那个|原先|前面|那道|那套|任务|需求|的|[，,。 ]','',tail)
            if words:
                matches=[e for e in items if any(words in str(x) for x in
                         [e['data'].get('pending',{}).get('plan',''),e['data'].get('last',{}).get('plan','')]+
                         [r.get('user','') for r in e['data'].get('history',[])])]
                if matches:items=matches
                else:automatic=False
    if not items:return '没有匹配的历史任务。发“我的任务”可查看可恢复项。'
    if len(items)==1 and automatic:return items[0]
    return '请发“恢复任务 编号”选择：\n'+'\n'.join(str(e['number'])+' '+description(e['data']) for e in items)


def restore(h,entry,now):
    h['shelf'].remove(entry)
    park(h,now)
    data=entry['data']
    history=data.pop('history',[])
    h.update(data)
    h['history']=history
    h['ended']=0
    for k in ('pdf','pending'):
        if h.get(k):h[k]['ts']=now
    if h.get('pdf'):return '已恢复 '+description(data)+'。请核对后回复“确认”，或指定页码和顺序。'
    if h.get('pending'):return h['pending']['questions']+'\n核对后再确认。'
    if h.get('waiting'):
        h['retry_text']=h.pop('waiting')
        return '已恢复等待任务。请补发所需附件，收到后将按原要求处理。'
    return '已恢复'+description(data)+'，请说明下一步要求。'
