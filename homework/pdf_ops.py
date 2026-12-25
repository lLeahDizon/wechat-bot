"""Local PDF operations. Page and file numbers are one-based in messages."""
import json
import re
import sys
import zipfile
from pathlib import Path


class RequestError(ValueError):
    pass


class Gap(Exception):
    pass


def operation(text):
    if re.search(r'出题|仿题|解答|讲解|分析|重新排版|转(?:成|为)?\s*(?:word|文档)|知识点|答案解析', text, re.I):
        return None
    for pattern, name in [(r'转.{0,4}(?:图片|图像|png|jpg)|转图|导出图片','转图片'),
                          (r'删除|删去|删掉|去掉|移除','删除'),
                          (r'拆分|分拆|拆开|分割','拆分'),
                          (r'重排|排序|调整.{0,3}顺序|调换|页序','排序'),
                          (r'提取|抽取|截取|选取|取出|各取|分别取|每.{0,6}取|取第|取一页|各.{0,3}一页','提取'),
                          (r'合并|合成|拼接|合在一起','合并')]:
        if re.search(pattern, text, re.I):
            return name
    return None


def numbers(raw, limit):
    values = []
    for part in re.split(r'[,，、\s]+', raw.strip()):
        m = re.fullmatch(r'(\d{1,4})(?:[-至到~—](\d{1,4}))?', part)
        if not m:
            raise RequestError('请使用数字，例如 3,1,2 或 1-3。')
        start, end = int(m[1]), int(m[2] or m[1])
        if not 1 <= start <= end <= limit:
            raise RequestError(f'编号超出范围，请在 1 到 {limit} 之间选择。')
        values.extend(range(start, end + 1))
        if len(values) > 300:
            raise RequestError('一次最多处理 300 页，请分批。')
    if len(set(values)) != len(values):
        raise RequestError('编号有重复，请核对。')
    return values


def inspect_files(paths):
    from pypdf import PdfReader
    counts = []
    for i, path in enumerate(paths, 1):
        try:
            with path.open('rb') as f:
                reader = PdfReader(f)
                if reader.is_encrypted or not len(reader.pages):
                    raise ValueError()
                counts.append(len(reader.pages))
        except Exception:
            raise RequestError(f'第 {i} 份 PDF 无法读取或已加密，请发“替换 {i}”后补发该文件。') from None
    return counts


def plan(text, counts, prior=None):
    task = dict(prior or {})
    op = operation(text) or task.get('op')
    if not op:
        raise RequestError('请说明要提取、合并、拆分、删除、排序还是转图片。')
    if task.get('op') != op:
        task = {'op':op, 'order':list(range(1,len(counts)+1)), 'pages':''}
    text = text.replace('第一页','第1页').replace('首页','第1页')
    order = re.search(r'(?:文件顺序|顺序|文件序号)\s*[:：=]?\s*([0-9,，、\s至到~—-]+)',text)
    if order:
        task['order'] = numbers(order[1],len(counts))
        if len(task['order']) != len(counts):
            raise RequestError('文件顺序需列出每个文件编号一次。')
        text = text[:order.start()] + text[order.end():]
    pages = re.search(r'(?:页码|页序)\s*[:：=]?\s*([0-9,，、\s至到~—/／-]+)',text)
    if not pages and op=='提取' and re.search(r'取[0-9]+页',text) and '第' not in text:
        raise RequestError('请区分取几页和第几页，例如“提取第 2 页”或“提取第 1-2 页”。')
    if not pages:
        pages = re.search(r'(?:第|删除|去掉|提取|取|按|移除)\s*([0-9,，、\s至到~—-]+)\s*页',text)
    if pages:
        task['pages'] = pages[1].strip().replace('／','/')
    elif '全部页' in text or '所有页' in text:
        task['pages'] = ''
    elif op=='提取' and not task['pages'] and '全部页' not in text:
        task['pages']='1'
    if op in ('删除','排序') and not task['pages'] and not (op=='排序' and order):
        raise RequestError('请明确页码，例如“删除第 2 页”或“排序 页码 3,1,2”。')
    if prior and not pages and not order and not operation(text) and not re.search('全部页|所有页',text):
        raise RequestError('请回复“确认”或指定“页码 2”“顺序 2,1”。')
    select(task, counts)
    return task


def select(task,counts):
    result = []
    pages = task['pages'].split('/')
    if len(pages) not in (1,len(counts)):
        raise RequestError('不同文件的页码请按文件编号用 / 分隔，每份填一组。')
    for idx in task['order']:
        count = counts[idx-1]
        raw = pages[0] if len(pages)==1 else pages[idx-1]
        chosen = numbers(raw,count) if raw else list(range(1,count+1))
        if task['op']=='删除':
            chosen = [n for n in range(1,count+1) if n not in chosen]
        if task['op']=='排序' and len(chosen)!=count:
            raise RequestError('排序需要列出全部页码，选取部分页请用“提取”。')
        if not chosen:
            raise RequestError(f'第 {idx} 份将没有剩余页面，请重新选择。')
        result.extend((idx-1,n-1) for n in chosen)
    if len(result) > (60 if task['op']=='转图片' else 300):
        raise RequestError('超过单批处理上限，请缩小页码范围或分批提交。')
    return result


def question(task, paths, counts, attachments):
    lines = []
    for i,(path,n,a) in enumerate(zip(paths,counts,attachments),1):
        label = a.get('label','')
        lines.append(f"{i}. {label} {n}页，{path.stat().st_size/1024:.1f} KB")
    op=task['op']
    fmt={'转图片':'每页一张 PNG，打包 ZIP','拆分':'每页一份 PDF，打包 ZIP'}.get(op,'合成一份 PDF')
    order=','.join(map(str,task['order']))
    choice=task['pages'] or '全部'
    return ('请核对接收顺序，可能与手机显示不同。\n'+'\n'.join(lines)+
            f'\nQ1 文件顺序采用 {order}？\nQ2 {op}，页码 {choice}，{fmt}，共 {len(select(task,counts))} 页？'
            '\n回复“全部是”执行。可改“页码 2”“顺序 2,1”。不同文件可按原编号发“页码 1/2”。')


def produce(task, paths, counts, dest):
    from pypdf import PdfReader, PdfWriter
    from contextlib import ExitStack
    selection = select(task,counts)
    op=task['op']
    with ExitStack() as stack:
        readers=[PdfReader(stack.enter_context(p.open('rb'))) for p in paths]
        if op in ('拆分','转图片'):
            import io
            docs={}
            with zipfile.ZipFile(dest,'w') as z:
                for index,(f,n) in enumerate(selection,1):
                    buf=io.BytesIO()
                    if op=='拆分':
                        writer=PdfWriter()
                        writer.add_page(readers[f].pages[n])
                        writer.write(buf)
                        buf.seek(0)
                        if len(PdfReader(buf).pages)!=1:
                            raise ValueError()
                        suffix='pdf'
                    else:
                        import pypdfium2 as pdfium
                        from PIL import Image
                        if f not in docs:
                            docs[f]=pdfium.PdfDocument(str(paths[f]))
                            stack.callback(docs[f].close)
                        page=docs[f][n]
                        try:
                            scale=min(2.0,2400/max(page.get_size()))
                            bitmap=page.render(scale=scale)
                            try:
                                bitmap.to_pil().save(buf,format='PNG')
                            finally:
                                bitmap.close()
                        finally:
                            page.close()
                        buf.seek(0)
                        Image.open(buf).verify()
                        suffix='png'
                    z.writestr(f'{index:03d}-{f+1}-{n+1}.{suffix}',buf.getvalue())
                    if dest.stat().st_size>=45000000:
                        raise RequestError('文件过大，请减少页数。')
            with zipfile.ZipFile(dest) as z:
                if len(z.namelist())!=len(selection) or z.testzip():
                    raise ValueError()
        else:
            writer=PdfWriter()
            for f,n in selection:
                writer.add_page(readers[f].pages[n])
            writer.write(str(dest))
            if len(PdfReader(str(dest)).pages)!=len(selection):
                raise ValueError()
    if not 0<dest.stat().st_size<45000000:
        raise RequestError('文件过大，请减少页数。')


def process(paths, task=None, dest=None):
    import subprocess
    data = json.dumps([list(map(str,paths)), task, str(dest)])
    result = subprocess.run([sys.executable,'-B',__file__],input=data,text=True,
                            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=90)
    if result.returncode:
        raise RequestError('PDF 处理失败，请检查文件或减少页数重试。')
    answer=json.loads(result.stdout)
    if 'gap' in answer:
        raise Gap('renderer')
    if 'error' in answer:
        raise RequestError(answer['error'])
    return answer['counts']


if __name__=='__main__':
    import resource
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS,(400*1024**2,400*1024**2))
    resource.setrlimit(resource.RLIMIT_FSIZE,(45000000,45000000))
    files,task,dest=json.load(sys.stdin)
    try:
        paths=list(map(Path,files))
        counts=inspect_files(paths)
        if task:
            produce(task,paths,counts,Path(dest))
        print(json.dumps({'counts':counts}))
    except RequestError as exc:
        print(json.dumps({'error':str(exc)}))
    except ImportError:
        print(json.dumps({'gap':True}))


def to_word(source, dest):
    """Place the exact rendered pages in Word, with no OCR or reflow."""
    import tempfile
    import io
    from docx import Document
    from docx.shared import Mm, Pt
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        archive=Path(td)/'pages.zip'
        process([source],dict(op='转图片',order=[1],pages=''),archive)
        doc=Document()
        section=doc.sections[0]
        section.page_width,section.page_height=Mm(210),Mm(297)
        section.left_margin=section.right_margin=section.top_margin=section.bottom_margin=Mm(6)
        with zipfile.ZipFile(archive) as z:
            for i,n in enumerate(z.namelist()):
                data=z.read(n)
                with Image.open(io.BytesIO(data)) as image:
                    width=min(196,278*image.width/image.height)
                p=doc.add_paragraph()
                p.alignment=1
                p.paragraph_format.page_break_before=i>0
                p.paragraph_format.space_after=p.paragraph_format.space_before=Pt(0)
                p.paragraph_format.line_spacing=1
                p.add_run().add_picture(io.BytesIO(data),width=Mm(width))
            target=Path(td)/'result.docx'
            doc.save(target)
            if target.stat().st_size>=45000000 or len(Document(target).inline_shapes)!=len(z.namelist()):
                raise RequestError('Word 文件过大或缺页，请分批转换。')
            import shutil
            shutil.copyfile(target,dest)
