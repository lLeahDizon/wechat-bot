from pathlib import Path
import tempfile
import unittest
import zipfile
from pypdf import PdfWriter, PdfReader
from pdf_ops import plan,select,RequestError,process,operation


class PDF(unittest.TestCase):
    def test_prompt(self):
        task=plan('将这几个pdf里的内容整理：分别取每个文档的一页，按照顺序整理出来。',[5]*5)
        self.assertEqual(select(task,[5]*5),[(n,0) for n in range(5)])
        new=plan('顺序 2,1,3,4,5；页码 1/2/3/4/5',[5]*5,task)
        self.assertEqual(select(new,[5]*5)[:2],[(1,1),(0,0)])
        self.assertIsNone(operation('根据PDF提取知识点出题'))
        for msg in ['删除第1页','排序 页码 2','提取第0页','提取第3页']:
            with self.assertRaises(RequestError):
                plan(msg,[1])

    def test_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            files=[]
            for i in range(2):
                w=PdfWriter()
                for n in range(2):
                    w.add_blank_page(width=100+i*2+n,height=200)
                files.append(Path(d)/f'{i}.bin')
                w.write(str(files[-1]))
            for msg, expected in [('合并',[100,101,102,103]),('提取第2页',[101,103]),('删除第1页',[101,103]),('排序 页码 2,1',[101,100,103,102])]:
                dest=Path(d)/'result.pdf'
                process(files,plan(msg,[2,2]),dest)
                self.assertEqual([p.mediabox.width for p in PdfReader(str(dest)).pages],expected)
            dest=Path(d)/'split.zip'
            process(files,plan('拆分',[2,2]),dest)
            with zipfile.ZipFile(dest) as z:self.assertEqual(len(z.namelist()),4)
            files[1].write_bytes(b'%PDF broken')
            with self.assertRaisesRegex(RequestError,'第 2 份'):
                process(files)
