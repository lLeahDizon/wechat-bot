import unittest
import conversation as c


class Conversation(unittest.TestCase):
    def test_boundaries(self):
        for text,num in [('再取页码4生成一份',4),('再取第二页',2),('每份取第十二页',12),('再取第20页',20)]:
            self.assertEqual(c.page_number(text),num)
        for text in ['已经做了第三页','第三页错了','取第3页和第4页','不要取第2页','下一个','第2页怎么做？']:
            self.assertIsNone(c.page_number(text))
        self.assertTrue(c.WORD.fullmatch('帮我换成 Word'))
        for text in ['结束当前任务','停止处理','不用了。','取消任务']:
            self.assertTrue(c.ending(text))
        for text in ['已经结束了吗','不要停止处理','不用了，改成另一套']:
            self.assertFalse(c.ending(text))
        for text in ['[破涕为笑]','哈哈哈😂','收到，谢谢！','👍🏻','知道了']:
            self.assertTrue(c.quiet(text))
        for text in ['全部是','收到后帮我取第2页','怎么做？','哈哈，继续生成','你好']:
            self.assertFalse(c.quiet(text))
