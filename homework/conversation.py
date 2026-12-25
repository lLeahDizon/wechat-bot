"""Local decisions for conversational follow-ups. No group-wide task state."""
import re

END = re.compile(r'(?:请|帮我)?(?:结束|取消|停止|终止|暂停)(?:这个|当前|本次|刚才的)?(?:任务|处理|操作|生成|制作)?(?:吧|了)?|不用了|不做了|不要了|算了')
QUIET = re.compile(r'(?:谢谢你?|多谢|收到|好的呀|知道了|明白了|辛苦了|哈哈+|呵呵+|嘿嘿+|好嘞|嗯+|ok|thanks|thank you|\s|[~～！!。，,.、]|\[[^\[\]\s]{1,12}\]|[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f\u200d❤])+',re.I)
SELECT = re.compile(r'^(?:用|接着|继续)?文件\s*(\d{1,4})[，,：:\s]+(.+)$')
WORD = re.compile(r'(?:帮我|请|再|把|将|这个|这份|刚才的|上次的|文件|pdf|直接|给我|\s)*(?:换|转|改|导出)(?:成|为|一下)?(?:一份)?\s*(?:word|docx)(?:文档|版|格式)?',re.I)
PAGE = re.compile(r'(?:麻烦|请|帮我|给我|再|继续|重新|每份|每个|各|分别|从原文件|按原顺序|都|把|将|改为|换成|提取|选取|取|要|选|做|生成|，|,|\s)*(?:页码|第)\s*([0-9]{1,4}|[一二两三四五六七八九十]{1,3})\s*页?(?:[，,\s]*(?:再|并|合并|生成|出|做|一份|一个|pdf|文件|给我|吧|的))*',re.I)


def plain(text):
    return text.strip(' ！!。,.，~～')


def ending(text):
    return bool(END.fullmatch(plain(text)))


def quiet(text):
    return bool(text and QUIET.fullmatch(text))


def page_number(text):
    match=PAGE.fullmatch(plain(text))
    if not match:
        return None
    number=match[1].replace('两','二')
    if number.isdigit():
        return int(number)
    digits='零一二三四五六七八九'
    if number in digits and len(number)==1:
        return digits.index(number)
    if re.fullmatch('[一二三四五六七八九]?十[一二三四五六七八九]?',number):
        a,b=number.split('十')
        return (digits.index(a) if a else 1)*10+(digits.index(b) if b else 0)
    return None


def followup(text):
    return (page_number(text) is not None or WORD.fullmatch(plain(text))
            or re.search(r'再取|页码|顺序|第.{1,5}页|刚才那份|上次那份|原文件',text))
