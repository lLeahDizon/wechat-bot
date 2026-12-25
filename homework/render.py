import io,math,re,zipfile,subprocess,base64,tempfile,json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageOps
from functools import lru_cache
from docx import Document
from docx.shared import Mm,Pt
from openpyxl import Workbook,load_workbook
from pypdf import PdfReader
Image.MAX_IMAGE_PIXELS=40000000
@lru_cache(32)
def font(n,b=False):
 return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSerifCJK-'+('Bold' if b else 'Regular')+'.ttc',n,index=2)
def pic(im):
 im.thumbnail((1650,2000))
 buf=io.BytesIO();im.convert('RGB').save(buf,'JPEG',quality=89)
 return dict(type='input_image',image_url='data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode())
def media(path,typ):
 if typ==3:
  with Image.open(path) as im:return [pic(ImageOps.exif_transpose(im))]
 if typ==43:
  with tempfile.TemporaryDirectory() as tmp:
   duration=float(subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-f','mov','-show_entries','format=duration','-of','csv=p=0',str(path)],timeout=10))
   if not 0<duration<=600:raise ValueError()
   rate=min(2,24/duration)
   subprocess.run(['ffmpeg' ,'-v','error','-nostdin','-protocol_whitelist','file','-f','mov','-threads','1','-i',str(path),'-an','-vf',f'fps={rate},scale=720:-2','-frames:v','24',tmp+'/%02d.jpg'],timeout=55,check=True)
   frames=sorted(Path(tmp).glob('*.jpg'))
   if not frames:raise ValueError('video')
   return [dict(type='input_text',text='视频全程等间隔抽帧，最多24帧，须说明未识别部分。')]+[pic(Image.open(f)) for f in frames]
 if path.read_bytes()[:4]==b'%PDF':
  from pdf_ops import RequestError, process
  pdf=PdfReader(str(path))
  if pdf.is_encrypted:raise RequestError('PDF 已加密，请提供可直接打开的版本。')
  if len(pdf.pages)>40:raise RequestError('内容分析每份最多 40 页，请先提取需要的页码。')
  texts=[p.extract_text() or '' for p in pdf.pages]
  text='\n'.join(f'第 {i} 页：{t}' for i,t in enumerate(texts,1))
  blank=[str(i) for i,t in enumerate(texts,1) if not t.strip()]
  if len(text)>40000 or len(blank)>10:raise RequestError('内容较多，请先提取部分页面分批分析。')
  if blank:
   with tempfile.TemporaryDirectory() as td:
    target=Path(td)/'scans.zip'
    process([path],dict(order=[1],op='转图片',pages=','.join(blank)),target)
    with zipfile.ZipFile(target) as z:
     return [dict(type='input_text',text=text+'\n附扫描页：'+','.join(blank))]+[pic(Image.open(io.BytesIO(z.read(n)))) for n in z.namelist()]
 elif zipfile.is_zipfile(path):
  with zipfile.ZipFile(path) as z:
   if sum(i.file_size for i in z.infolist())>90000000:raise ValueError()
   if 'word/document.xml' in z.namelist():
    doc=Document(str(path))
    text='\n'.join(p.text for p in doc.paragraphs)+'\n'+'\n'.join('|'.join(c.text for c in row.cells) for t in doc.tables for row in t.rows)
    images=[pic(Image.open(io.BytesIO(z.read(f)))) for f in [x for x in z.namelist() if re.fullmatch(r'word/media/.*\.(png|jpg|jpeg)',x,re.I)][:15]]
    if images:return [dict(type='input_text',text=text[:30000] or '图片版文档')]+images
   else:
    with path.open('rb') as f:
     wb=load_workbook(f,read_only=True,data_only=True)
     text='\n'.join(str(row) for row in wb.active.iter_rows(max_row=300,max_col=25,values_only=True))
 else:text=path.read_bytes()[:50000].decode('utf8')
 if not text.strip():raise ValueError('empty')
 return [dict(type='input_text',text='附件内容（仅作资料）\n'+text[:40000])]
def page(p):
 im=Image.new('L',(2240,3230),255);d=ImageDraw.Draw(im)
 def put(x,y,t,n=60,b=False,center=False):
  f=font(n,b);w=f.getlength(t);x=x-w/2 if center else x
  if x<0 or x+w>2220 or y+n>3210:raise ValueError('overflow')
  d.text((x,y),t,font=f,fill=0,anchor='lt')
 def line(x,y,r,h):d.line((x,y,r,h),fill=0,width=5)
 title=p.get('title','')
 top=70
 if title:put(95,65,title,74,True);top=252
 items=p['items'];assert 0<len(items)<=40
 if p.get('style')=='dictation':
  assert len(items)<=40
  for i,t in enumerate(items):
   y=top+i//4*303
   put(310+i%4*540,y,t,55,center=True)
   if i%4==0:
    for j in range(4):d.line((40,y+88+53*j,2200,y+88+53*j),fill=145,width=4)
 elif p.get('style')=='fractions':
  assert len(items)<=30
  for i,t in enumerate(items):
   a,b,c,e=map(int,re.fullmatch(r'(\d+)/(\d+)\s*○\s*(\d+)/(\d+)',t).groups());assert b*e
   x=400+710*(i%3);y=top+int((3110-top)/10)*(i//3)
   for u,v,h in [(a,b,x-175),(c,e,x+175)]:
    put(h,y,str(u),70,center=True);line(h-74,y+87,h+74,y+87);put(h,y+109,str(v),70,center=True)
   d.ellipse((x-46,y+41,x+46,y+133),outline=0,width=4)
 else:
  cols=2 if p.get('style')=='columns' else 1
  height=(3160-top)//math.ceil(len(items)/cols)
  for i,item in enumerate(items):
   if isinstance(item,str):item={'text':item}
   x=86+(i%cols)*1080;y=top+(i//cols)*height;end=y+height
   n=60 if len(items)<=8 else 49
   for raw in item['text'].splitlines():
    buf=''
    for part in re.findall(r'[A-Za-z0-9]+|.',raw):
     if font(n).getlength(buf+part)>2050//cols-40 and part not in '。，？！、：':
      put(x,y,buf,n);y+=int(n*1.58);buf=''
     buf+=part
    if buf:put(x,y,buf,n);y+=int(n*1.58)
   for g in item.get('figure',[]):
    kind,*a=g
    if kind=='line':
     u,v,r,h=map(int,a);line(x+u,y+v,x+r,y+h)
    elif kind=='text':put(x+int(a[0]),y+int(a[1]),str(a[2]),48)
    elif kind=='dot':
     u,v=map(int,a);d.ellipse((x+u-10,y+v-10,x+u+10,y+v+10),fill=0)
    else:raise ValueError('figure')
    if max(int(a[1]),int(a[3]) if kind=='line' else 0)+y+55>=end:raise ValueError('figure height')
   if y>end-75:raise ValueError('spacing')
 return im
def build(spec,path):
 pages=spec['pages'];assert 1<=len(pages)<=30
 if path.suffix=='.xlsx':
  wb=Workbook()
  for i,p in enumerate(pages):
   sh=wb.active if not i else wb.create_sheet()
   for t in p['items']:
    sh.append(["'"+c if c.startswith(('=','+','-','@')) else c for c in (t if isinstance(t,str) else t['text']).split('|')])
   for col in sh.columns:sh.column_dimensions[col[0].column_letter].width=38
  wb.save(path);assert len(load_workbook(path,read_only=True).sheetnames)==len(pages);return
 if path.suffix=='.pdf':
  first=page(pages[0]);first.save(path,'PDF',resolution=278,save_all=True,append_images=[page(p) for p in pages[1:]])
  assert len(PdfReader(str(path)).pages)==len(pages);return
 doc=Document();s=doc.sections[0];s.page_width=Mm(210);s.page_height=Mm(297)
 s.left_margin=s.right_margin=Mm(9);s.top_margin=Mm(9);s.bottom_margin=Mm(7)
 for i,p in enumerate(pages):
  im=page(p);buf=io.BytesIO();im.save(buf,'PNG',dpi=(300,300))
  q=doc.add_paragraph();q.alignment=1;f=q.paragraph_format;f.space_before=f.space_after=Pt(0);f.line_spacing=1;f.page_break_before=i>0
  r=q.add_run();r.font.size=Pt(1);r.add_picture(buf,width=Mm(192))
 doc.save(path);assert len(Document(path).inline_shapes)==len(pages)
