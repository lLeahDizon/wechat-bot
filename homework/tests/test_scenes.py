import json
import unittest
from scenes import skill, scenario, validate, NAMES


class Routing(unittest.TestCase):
    def test_inventory(self):
        validate()
        with self.assertRaises(ValueError):
            skill("../secret")
        self.assertEqual(len(NAMES), 9)

    def test_chat(self):
        for key in NAMES - {"conversation"}:
            self.assertNotIn(skill(key), skill("conversation"))

    def test_subjects(self):
        for label, key in (("数学", "mathematics"), ("英语", "english"), ("汉字", "chinese")):
            self.assertEqual(scenario(label), skill("document") + skill(key))
        self.assertIn(skill("english"), scenario("英语和数学"))
        self.assertIn(skill("mathematics"), scenario("英语和数学"))
        self.assertNotIn(skill("chinese"), scenario("英语和数学"))
        for key in ("mathematics", "english", "chinese"):
            self.assertIn(skill(key), scenario("看图", True))
        self.assertEqual(scenario("英语", monthly=True), scenario("数学"))

    def test_confirmation(self):
        context = json.dumps({"当前请求":"全部是","待确认":{"plan":"小学英语"},"本人对话":["数学"]})
        self.assertEqual(scenario(context, True), scenario("英语"))
        self.assertNotIn(skill("grilling"), scenario(context))


if __name__ == "__main__":
    unittest.main()
