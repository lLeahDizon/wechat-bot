"""One confirmed drawing, with local Chinese typesetting and A4 export."""
import base64
import io
import re
from PIL import Image, ImageDraw, ImageOps
from render import font

GUIDE = """本轮是儿童绘图规划，不是出题，不调用工具。用简体中文。只输出 JSON：
{"plan":"主题、画面及已确定要求","kind":"poster","title":"标题","landscape":true,"outline":true,"format":"png","sections":["短文一","短文二","短文三"],"questions":"","ready":true}
kind 仅限 poster 手抄报或海报、picture 插画或涂色画、map 思维导图。
尊重已确认内容及本次修改。标题最多16字，picture 可留空。手抄报图文并茂时 sections 为2至3个不重复的准确短句，每句最多32字，纯涂色或留白用空数组。map 使用4个知识分支，每个最多24字。不可编造事实、名言。
plan 仅描述主插图的主体、动作、环境，不写标题、文字、位置、字体、边框或排版建议。图文作品在上方居中排标题、中央主插图、下方短文，思维导图为中心主题和四个分支。方向默认横向，线稿和涂色用白底黑线，彩色插画用彩色。默认 png，要求打印或 PDF 时 pdf。
缺少主题等关键内容时 ready=false，questions 按Q1起逐项追问。其余偏好给出建议，可确认时 ready=true。只生成一张，勿声称已绘图。"""


def plan(data):
    kind=data.get('kind')
    sections=data.get('sections',[])
    if not isinstance(data.get('plan'),str) or not data['plan'].strip():
        raise ValueError('art_plan')
    if data.get('ready') is not True:
        if not isinstance(data.get('questions'),str) or not data['questions'].strip():
            raise ValueError('art_plan')
        return dict(art=True,plan=data['plan'],ready=False,questions=data['questions'])
    title=data.get('title','')
    if (kind not in ('poster','picture','map') or data.get('format') not in ('pdf','png')
        or type(data.get('outline')) is not bool or type(data.get('landscape')) is not bool
        or not isinstance(title,str) or len(title)>16 or (kind!='picture' and not title.strip())
        or not isinstance(sections,list) or (len(sections)!=4 if kind=='map' else len(sections)>3)
        or any(not isinstance(s,str) or not s.strip() or len(s)>(24 if kind=='map' else 32) for s in sections)):
        raise ValueError('art_plan')
    result={k:data[k] for k in ('kind','plan','landscape','outline','format')}
    style='白底黑线，留出涂色空间' if data['outline'] else '彩色'
    direction='横向' if data['landscape'] else '纵向'
    fmt='A4 打印 PDF' if data['format']=='pdf' else '高清 PNG'
    content=''.join('\n· '+s for s in sections)
    questions=(f"Q1 画面和文字是否合适？\n{title} {data['plan']}"+content
               +f"\nQ2 确认版式和文件？A4 {direction}，{style}，{fmt}。")
    return dict(result,art=True,ready=True,title=title,sections=sections,questions=questions)


def decode(response):
    calls=[item for item in response.get('output',[]) if item.get('type')=='image_generation_call']
    if len(calls)!=1 or not calls[0].get('result'):
        raise ValueError('no_image')
    raw=base64.b64decode(calls[0]['result'],validate=True)
    with Image.open(io.BytesIO(raw)) as im:
        if im.format!='PNG' or min(im.size)<768 or max(im.size)>4096:raise ValueError('art_quality')
        layer=im.convert('RGBA')
        base=Image.new('RGB',im.size,'white')
        base.paste(layer,mask=layer.getchannel('A'))
        lo,hi=base.convert('L').getextrema()
        if hi-lo<48:raise ValueError('art_quality')
        return base


def label(draw,box,text,size,ink,bold=False):
    x,y,r,b=box
    for n in range(size,31,-4):
        face=font(n,bold)
        lines=['']
        for ch in text.replace('\n',' '):
            if draw.textlength(lines[-1]+ch,font=face)>r-x:lines.append('')
            lines[-1]+=ch
        value='\n'.join(lines)
        l,t,w,h=draw.multiline_textbbox((0,0),value,font=face,align='center',spacing=n//4)
        if w-l<=r-x and h-t<=b-y:
            draw.multiline_text(((x+r-l-w)//2,(y+b-t-h)//2),value,font=face,fill=ink,align='center',spacing=n//4)
            return
    raise ValueError('overflow')


def compose(a,source):
    w,h=(3508,2480) if a['landscape'] else (2480,3508)
    page=Image.new('RGB',(w,h),'white')
    pen=ImageDraw.Draw(page)
    ink='black' if a['outline'] else '#17364a'
    accent='black' if a['outline'] else '#237c76'
    sections=a['sections']
    if a['kind']=='map':
        for i,text in enumerate(sections):
            x,y=(w*(1+2*(i%2))//4,h*(1+3*(i//2))//5)
            pen.line((w//2,h//2,x,y),accent,10)
            dx,dy=w//5,h//10
            pen.rounded_rectangle((x-dx,y-dy,x+dx,y+dy),58,'white',accent,8)
            label(pen,(x-dx+50,y-dy+40,x+dx-50,y+dy-40),text,88,ink)
        center=(w//4,2*h//5,3*w//4,3*h//5)
        pen.rounded_rectangle(center,80,'white',ink,10)
        label(pen,(w//4+48,2*h//5+30,3*w//4-48,3*h//5-30),a['title'],126,ink,True)
        return page
    top=112
    if a['title']:
        label(pen,(135,86,w-135,324),a['title'],155,ink,True)
        top=365
    bottom=h-112
    if sections:
        cols=len(sections) if a['landscape'] else 1
        row=438 if a['landscape'] else 280
        bottom-=row*(len(sections)//cols)+30
        for i,text in enumerate(sections):
            width=(w-208)//cols
            x=112+(i%cols)*width
            y=bottom+30+i//cols*row
            pen.rounded_rectangle((x,y,x+width-24,y+row-24),42,'white',accent,6)
            label(pen,(x+45,y+30,x+width-69,y+row-54),text,75,ink)
    scaled=ImageOps.contain(source,(w-224,bottom-top),Image.Resampling.LANCZOS)
    if a['outline']:scaled=scaled.convert('L').point(lambda n: 255 if n>204 else max(0,(n-90)*2))
    page.paste(scaled,((w-scaled.width)//2,top+(bottom-top-scaled.height)//2))
    return page


def generate(a,inputs,model):
    source=None
    if a['kind']!='map':
        size='1536x1024' if a['landscape'] else '1024x1536'
        style='儿童涂色用的清晰黑色轮廓，白底，不加阴影或灰色填充。' if a['outline'] else '儿童彩色插画，色彩清晰。'
        prompt='仅画一张完整主插图，四周留安全边距。不要画标题、文字、字母、边框或水印，文字由程序单独排版。'+style+'画面主题：'+a['title']+'。'+a['plan']
        source=model(prompt,inputs,canvas=size)
    return compose(a,source)


def export(page,path):
    if path.suffix=='.pdf':page.save(path,'PDF',resolution=300,quality=95)
    else:page.save(path,'PNG',dpi=(300,300))
    if not 0<path.stat().st_size<45000000:raise ValueError('art_quality')
