"""Exercise the real aggregate with disposable, offline PostgreSQL data."""

import json
import os
import subprocess
import time
import unittest
from datetime import datetime

from admin.provision_cpr import ranking_upgrade_sql, setup_sql
from diagnostics.protocol import evidence, public_result
from diagnostics.sources import Sources
from guard.core import unsafe
from guard.usage import format_member_usage


class RankingMessageTests(unittest.TestCase):
    def setUp(self):
        self.names = {"flower": "成员甲", "gentle": "成员乙"}
        self.data = {
            "source": "cpr",
            "rank": True,
            "period": "today",
            "coverage": "available",
            "as_of": int(datetime.fromisoformat("2026-12-15T18:30:00+08:00").timestamp()),
            "token_items": [
                {"subject": "flower", "binding_available": True, "total_tokens": 12800000, "global_rank": 2},
                {"subject": "gentle", "binding_available": True, "total_tokens": 8400000, "global_rank": 4},
            ],
            "usd_items": [
                {"subject": "gentle", "binding_available": True, "usd_amount": "12.4", "global_rank": 1},
                {"subject": "flower", "binding_available": True, "usd_amount": "9.6", "global_rank": 3},
            ],
            "other_totals": {"total_tokens": 35200000, "usd_amount": "18.6"},
        }

    def render(self, commentary=False):
        value = evidence("member_usage", self.data)
        self.assertTrue(public_result(value))
        text = format_member_usage(value, names=self.names, commentary=commentary)
        self.assertFalse(unsafe(text))
        return text

    def test_template_uses_metric_specific_ranks(self):
        self.assertEqual(
            self.render(),
            """📊 今日用量排行
12-15 00:00 至 18:30（北京时间）

🏆 Token 用量排行
1. 成员甲（总榜第2） 12.80 M
2. 成员乙（总榜第4） 8.40 M

💰 费用消耗排行
1. 成员乙（总榜第1） $12.40
2. 成员甲（总榜第3） $9.60

📦 其他 Key 消耗合计
Token  35.20 M
费用   $18.60""",
        )
        text = self.render(commentary=True)
        self.assertIn("数据趋势", text)
        self.assertTrue(text.endswith("费用   $18.60"))

    def test_empty_members_still_reports_other_keys_and_actual_coverage(self):
        end = self.data["as_of"]
        self.data.update(
            period="range",
            range_start_epoch=end - 86400,
            range_end_epoch=end,
            coverage="partial",
            covered_since=end - 3600,
            token_items=[],
            usd_items=[],
        )
        self.data["other_totals"].update(cost_incomplete=True)
        text = self.render()
        self.assertIn("2026-12-14 18:30:00至2026-12-15 18:30:00", text)
        self.assertIn("仅覆盖北京时间 2026-12-15 17:30", text)
        self.assertIn("暂无已记录用量", text)
        self.assertTrue(text.endswith("$18.60（部分记录未定价）"))
        self.data.update(coverage="unavailable")
        self.assertNotIn("其他 Key", self.render())

    def test_missing_mapping_or_invalid_rank_does_not_publish_partial_board(self):
        self.data["token_items"][1].update(subject="member_0123456789abcdef")
        self.assertIn("显示映射不完整", self.render())
        self.assertNotIn("成员甲", self.render())
        self.data["token_items"][1].update(subject="gentle", global_rank=True)
        self.assertIn("排行数据不完整", self.render())
        self.data.update(token_items=[], usd_items=[])
        del self.data["other_totals"]
        self.assertNotIn("$0.00", self.render())


@unittest.skipUnless(os.environ.get("BOT_TEST_POSTGRES") == "1", "requires local postgres:18-bookworm")
class RankingDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = subprocess.check_output(
            [
                "docker",
                "run",
                "--pull=never",
                "--network=none",
                "--rm",
                "-d",
                "-e",
                "POSTGRES_HOST_AUTH_METHOD=trust",
                "postgres:18-bookworm",
            ],
            text=True,
            timeout=30,
        ).strip()
        cls.addClassCleanup(
            subprocess.run, ["docker", "rm", "-f", db], stdout=subprocess.DEVNULL, check=True, timeout=20
        )
        cls.psql = ["docker", "exec", "-i", db, "psql", "-XqAt", "-U", "postgres", "-v", "ON_ERROR_STOP=1"]
        for _ in range(60):
            if not subprocess.run(
                ["docker", "exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                stdout=subprocess.DEVNULL,
                check=False,
                timeout=5,
            ).returncode:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("Offline PostgreSQL fixture did not start")
        bindings = {"flower": "key_a", "gentle": "key_b"}
        bindings.update({f"member_{i:016x}": f"key_{i}" for i in range(10)})
        cls.sql(
            """
            CREATE TABLE client_api_keys(id text PRIMARY KEY, enabled bool, starts_at timestamptz,
                expires_at timestamptz, created_at timestamptz);
            CREATE TABLE runtime_settings(usage_retention_days integer);
            CREATE TABLE request_analytics_facts(client_api_key_ref text, started_at timestamptz,
                total_tokens bigint, cost_amount numeric, cost_currency text, cost_source text);
            CREATE TABLE provider_accounts(id text, enabled bool, provider_kind text, plan_type text,
                quota_observed_at timestamptz, provider_quota_json jsonb);
        """
            + setup_sql(bindings, "acct_demo", "a" * 48)
            + """
            INSERT INTO client_api_keys SELECT key_ref,true,NULL,NULL,now()-interval '2 days'
                FROM wechat_cpr.bindings;
            UPDATE client_api_keys SET enabled=false WHERE id='key_9';
        """
        )
        # Exercise the additive upgrade on an existing schema and its re-run.
        cls.sql("DROP FUNCTION wechat_cpr.ranking(timestamptz,timestamptz);" + ranking_upgrade_sql() * 2)

    @classmethod
    def sql(cls, query):
        return subprocess.check_output(cls.psql, input=query, text=True, timeout=12).strip()

    def setUp(self):
        self.sql("TRUNCATE request_analytics_facts;")
        self.reader = Sources()
        self.reader.cpr_sql = lambda q: json.loads(
            self.sql(
                "BEGIN READ ONLY; SET LOCAL ROLE wechat_cpr_ro; SET LOCAL statement_timeout='2500ms'; "
                + q
                + "; ROLLBACK;"
            )
        )

    def test_rank_before_filtering_and_exclude_all_bindings_from_other_totals(self):
        self.sql("""
            INSERT INTO request_analytics_facts VALUES
              ('key_a',now(),550,1.111,'USD','recorded'), ('key_a',now(),450,0.001,'USD','recorded'),
              ('key_b',now(),1000,1.114,'USD','recorded'), ('key_9',now(),1800,9,'USD','recorded'),
              ('key_bot',now(),1500,0.5,'USD','calculated'),
              ('key_deleted',now()-interval '5 days',100,2,'USD','recorded'),
              ('key_old',now()-interval '35 days',99999,100,'USD','recorded'),
              (NULL,now(),88888,101,'USD','recorded'), (' ',now(),88888,101,'USD','recorded');
            INSERT INTO request_analytics_facts SELECT 'key_'||i,now(),i+1,0.1,'USD','recorded'
                FROM generate_series(0,8) i;
        """)
        data = self.reader.member_usage("all", ["tokens", "usd"], "all", 15, True)
        self.assertTrue(public_result(evidence("member_usage", data)))
        self.assertNotIn("key_", json.dumps(data))
        self.assertEqual(data["coverage"], "available")
        self.assertEqual([len(data[k]) for k in ("token_items", "usd_items")], [10, 10])
        self.assertEqual(
            [(x["subject"], x["global_rank"]) for x in data["token_items"][:3]],
            [("flower", 3), ("gentle", 3), ("member_0000000000000008", 6)],
        )
        self.assertEqual(
            [(x["subject"], x["global_rank"]) for x in data["usd_items"][:2]], [("gentle", 3), ("flower", 4)]
        )
        self.assertEqual(
            data["other_totals"],
            {"total_tokens": 1600, "usd_amount": "2.5", "cost_incomplete": False, "cost_estimated": True},
        )
        names = {"flower": "甲", "gentle": "乙", **{f"member_{i:016x}": f"成员{i}" for i in range(10)}}
        text = format_member_usage(evidence("member_usage", data), names=names)
        self.assertIn("1. 甲（总榜第3） 1.00 K\n1. 乙（总榜第3） 1.00 K\n3. 成员8（总榜第6） 9", text)
        self.assertIn("1. 乙（总榜第3） $1.11\n2. 甲（总榜第4） $1.11", text)
        self.assertTrue(text.endswith("Token  1.60 K\n费用   $2.50（含估算）"))
        personal = self.reader.member_usage("flower", ["tokens", "usd"], "all", 15, False)
        self.assertEqual(personal["token_items"][0]["total_tokens"], 1000)
        self.assertNotIn("global_rank", personal["token_items"][0])
        self.assertNotIn("other_totals", personal)

    def test_exact_range_unknown_prices_and_privileges(self):
        start = int(time.time()) - 3600
        self.sql(f"""
            INSERT INTO request_analytics_facts VALUES
              ('key_a',to_timestamp({start}),40,NULL,NULL,NULL),
              ('key_guest',to_timestamp({start + 1}),50,NULL,NULL,NULL),
              ('key_end',to_timestamp({start + 2}),100,2,'USD','recorded');
        """)
        data = self.reader.member_usage("all", ["tokens", "usd"], "range", 15, True, start, start + 2)
        self.assertEqual(data["token_items"][0]["global_rank"], 2)
        self.assertIsNone(data["usd_items"][0]["global_rank"])
        self.assertTrue(data["other_totals"]["cost_incomplete"])
        self.assertEqual(data["other_totals"]["total_tokens"], 50)
        self.assertIsNone(data["other_totals"]["usd_amount"])
        text = format_member_usage(evidence("member_usage", data), names={"flower": "甲"})
        self.assertIn("甲（总榜未知）", text)
        self.assertTrue(text.endswith("Token  50\n费用   未知"))
        self.assertNotIn("$0.00", text)
        self.assertNotIn("key_guest", text)
        self.assertEqual(
            self.sql("""
            SELECT has_table_privilege('wechat_cpr_ro','request_analytics_facts','SELECT'),
                   has_table_privilege('wechat_cpr_ro','wechat_cpr.bindings','SELECT'),
                   has_function_privilege('public','wechat_cpr.ranking(timestamptz,timestamptz)','EXECUTE');
        """),
            "f|f|f",
        )

    def test_no_other_keys_and_partial_retention(self):
        self.sql("""
            INSERT INTO request_analytics_facts VALUES
              ('key_a',now()-interval '2 minutes',1234,0.01,'USD','recorded'),
              ('key_a',now()-interval '1 minute',66,NULL,NULL,NULL);
        """)
        end = int(time.time())
        for period, args in [("window", ()), ("range", (end - 60 * 86400, end))]:
            data = self.reader.member_usage("all", ["tokens", "usd"], period, 15, True, *args)
            self.assertEqual(data["coverage"], "partial" if period == "range" else "available")
            text = format_member_usage(evidence("member_usage", data), names={"flower": "甲"})
            self.assertIn("甲（总榜第1） 1.30 K", text)
            self.assertIn("甲（总榜第1） $0.01（部分记录未定价）", text)
            self.assertTrue(text.endswith("Token  0\n费用   $0.00"))
