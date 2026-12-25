import unittest
import task_switch as tasks


class Switching(unittest.TestCase):
    def test_prior(self):
        h={'pdf':{'ts':10,'task':{'op':'提取','pages':'1'}},'attachments':[{'ts':9}]}
        self.assertTrue(tasks.unrelated(h,'做个手抄报线稿',None,0))
        self.assertFalse(tasks.unrelated(h,'顺序 2,1',None,0))
        self.assertFalse(tasks.unrelated(h,'再取第三页',None,0))
        tasks.expire(h,1809,365,30)
        self.assertIn('pdf',h)
        tasks.expire(h,1810,365,30)
        self.assertNotIn('pdf',h)
        h['pending']={'ts':1810,'questions':'Q1','plan':'英语默写'}
        tasks.park(h,1811)
        h['pending']={'ts':1812,'questions':'Q2','plan':'语文默写'}
        tasks.park(h,1813)
        self.assertIn('恢复任务',tasks.choose(h,'继续之前的默写'))
        tasks.restore(h,tasks.choose(h,'继续之前的PDF'),1820)
        self.assertEqual(h['pdf']['ts'],1820)
        self.assertEqual(len(h['shelf']),2)
        tasks.restore(h,tasks.choose(h,'恢复任务 2'),1830)
        self.assertEqual(h['pending']['plan'],'英语默写')
        tasks.expire(h,31*86400,365,30)
        self.assertFalse(any('pdf' in item['data'] for item in h['shelf']))
        tasks.expire(h,400*86400,365,30)
        self.assertFalse(h['shelf'])

    def test_drawing(self):
        self.assertTrue(tasks.drawing('手抄报，A4横向制作。做个线稿出来'))
        for t in ('给我手抄报的文字和布局建议','怎么画一幅画？','PDF转图片','做一套看图写话练习'):
            self.assertFalse(tasks.drawing(t))

    def test_followups(self):
        for t in ['Q1=是','改成一页','每页5道题','再出一套练习']:
            self.assertFalse(tasks.unrelated({'pending':{'ts':1}},t,None,0))
