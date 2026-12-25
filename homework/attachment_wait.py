"""Decide when a per-member attachment request can leave the durable inbox."""
import re

MAX_WAIT = 120
QUIET = 5
CANCEL = {'取消','取消任务','清空附件','删除我的记录','新建会话','继续上次任务'}
MEDIA = r'(?:pdf|附件|文档|文件|图片|图(?!形|表|书)|照片|视频|截图|试卷原件|表格|word|excel)'
COUNT = re.compile(r'([0-9]{1,3}|[一二两三四五六七八九十])\s*[个份张段]\s*'+MEDIA, re.I)


def required(text):
    """Return minimum input count, zero for independent generation or conversation."""
    s = text.strip().lower()
    if not s or s in CANCEL or s.startswith(('修改共享规则','【月度题目】','取文件')):
        return 0
    linked = re.search(r'(?:这|那|上述|上面|以下|刚才|刚发|发来|已发|上传|所发|每|各|原)(?:里|的|些|几|个|[一二两三四五六七八九十]|份|张|段|\d|\s)*'+MEDIA,s)
    action = re.search(r'提取|抽取|分别取|各取|合并|拼接|拆分|分拆|删[掉除]|去掉|移除|重排|排序|转换|转成|转图|识别|整理|读取|解析|总结|分析|翻译|还原|修改|截取|取第|取一页|转为',s)
    source = re.split(r'生成|输出|制作|做成|合成|整理成|转成|导出',s,maxsplit=1)[0]
    match = COUNT.search(source)
    if re.search(r'怎么|如何|是什么|支持吗|教程',s) and not linked and not match:
        return 0
    if re.fullmatch(r'(?:请|帮我)?(?:合并|拆分|提取|删除|重排|调换)(?:第?[0-9一二两三四五六七八九十、,，至-]+页)?[。！]?',s):
        return 1
    if not linked and not match and not re.search(MEDIA,source) and not re.search(r'每(?:个|份)取|每份.{0,4}一页',s):
        return 0
    if not (linked or (match and re.search(r'根据|按|参考|照着|基于|从',source)) or re.search(r'附件|图中|上图|下图|如图|照图|按图|图里|看图|根据图|图片中|文档中|文件中|pdf中|pdf里|按原件',s)
            or re.search(r'(根据|按照|参考|基于|照着|按|对|把|将|从)\s*(?:这|那|我|发|的|几|个|份|张|[一二两三四五六七八九十]|\d|\s)*'+MEDIA,s)
            or (action and re.search(MEDIA,s))
            or re.search(r'(?:pdf|word|excel)\s*转|每(?:个|份)取|每份.{0,4}一页',s)):
        return 0
    if match:
        n = match[1].replace('两','二')
        return max(1,int(n) if n.isdigit() else '零一二三四五六七八九十'.index(n))
    return 2 if re.search(r'(?:这几|多个|几份|几张|这些|下列几)',s) else 1


def decide(request, attachments, now, downloading=False):
    need = required(request['text'])
    if not need:
        return 'ready'
    deadline = request['queued'] + MAX_WAIT
    latest = max((a.get('received',a['ts']) for a in attachments),default=0)
    if any(a['typ']==-1 for a in attachments):
        return 'repair'
    if not downloading and len(attachments)>=need and latest+QUIET<=min(deadline,now):
        return 'ready'
    return 'timeout' if now>=deadline else 'wait'
