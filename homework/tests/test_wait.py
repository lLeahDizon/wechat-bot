import unittest
from attachment_wait import required, decide


class Wait(unittest.TestCase):
    def test_original_request(self):
        self.assertEqual(required('将这几个pdf里的内容整理：分别取每个文档的一页，按照顺序整理出来。'),2)
        self.assertEqual(required('按这两张图的题型出一份Word'),2)
        self.assertEqual(required('请根据三张图片生成一份 PDF'),3)
        self.assertEqual(required('把这些PDF合成一份PDF'),2)
        for text in ('根据这张图片出题','合并 PDF','根据附件生成Word','按上图出三道','整理文件','按图中题型出题','提取第1页PDF'):
            self.assertTrue(required(text),text)
        self.assertEqual(required('合并五份 PDF'),5)
        for text in ('帮我分析数学错题并生成一个PDF','给我生成一份PDF','给我出三道题','怎么合并 PDF','清空附件','取消任务','生成一个 Word 文档','全部是'):
            self.assertFalse(required(text),text)

    def test_deadline(self):
        v=dict(text='合并2份PDF',queued=100)
        a=dict(ts=100,typ=49,received=101)
        b=dict(a,received=110)
        self.assertEqual(decide(v,[],219.99),'wait')
        self.assertEqual(decide(v,[],220),'timeout')
        self.assertEqual(decide(v,[a],220),'timeout')
        self.assertEqual(decide(v,[a,b],114.99),'wait')
        self.assertEqual(decide(v,[a,b],115),'ready')
        self.assertEqual(decide(v,[a,b],115,True),'wait')
        self.assertEqual(decide(v,[a,b],220,True),'timeout')
        self.assertEqual(decide(v,[a,dict(b,received=218)],220),'timeout')
        self.assertEqual(decide(v,[dict(a,typ=-1)],110),'repair')
