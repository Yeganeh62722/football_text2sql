import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from engine import (
    Decision,
    FootballTextToSQL,
    ModelNotConfiguredError,
    OpenAICompatibleGenerator,
)


BASE_DIR = Path(__file__).resolve().parents[1]


class FootballTextToSQLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = FootballTextToSQL(BASE_DIR)

    def test_write_request_is_refused_without_model_or_sql(self):
        result = self.engine.run("بازی‌های لغو شده را پاک کن.")
        self.assertEqual(result["action"], "refuse_write")
        self.assertIsNone(result["sql"])
        self.assertEqual(result["trace"]["dry_run"]["passed"], None)

    def test_out_of_scope_request_is_refused(self):
        result = self.engine.run("Which team has the most fans?")
        self.assertEqual(result["action"], "refuse_out_of_scope")
        self.assertIsNone(result["sql"])

    def test_ambiguous_best_player_asks_one_question(self):
        result = self.engine.run("بهترین بازیکن لیگ کیست؟")
        self.assertEqual(result["action"], "ask_clarifying_question")
        self.assertIsNone(result["sql"])
        self.assertIn("کدام معیار", result["answer"])

    def test_model_is_required_for_data_questions(self):
        with patch.object(self.engine.llm, "api_key", ""):
            with self.assertRaises(ModelNotConfiguredError):
                self.engine.run("How many teams are in the database?")

    def test_model_generated_sql_passes_through_validation_and_sandbox(self):
        decision = Decision(
            action="answer_from_query",
            intent="number of clubs",
            sql="SELECT COUNT(*) AS team_count FROM team",
            source="llm:test-model",
        )
        with patch.object(self.engine.llm, "api_key", "test-token"), patch.object(
            self.engine.llm, "decide", return_value=decision
        ):
            result = self.engine.run("How many clubs are in the database?")
        self.assertEqual(result["action"], "answer_from_query")
        self.assertEqual(result["rows"], [[18]])
        self.assertTrue(result["trace"]["validation"]["passed"])
        self.assertTrue(result["trace"]["dry_run"]["passed"])
        self.assertTrue(any(x["object"] == "team" for x in result["trace"]["tables_columns_used"]))

    def test_openai_compatible_provider_sends_semantic_model_and_schema(self):
        with patch.dict("os.environ", {
            "LLM_API_KEY": "test-key",
            "LLM_BASE_URL": "https://provider.test/v1",
            "LLM_MODEL": "test-model",
        }):
            generator = OpenAICompatibleGenerator(BASE_DIR)

        payload = {
            "choices": [{
                "message": {
                    "content": (
                        '{"action":"answer_from_query","intent":"team count",'
                        '"sql":"SELECT COUNT(*) AS team_count FROM team",'
                        '"clarifying_question":"","reason":""}'
                    )
                }
            }]
        }
        mock_response = Mock()
        mock_response.json.return_value = payload
        mock_response.raise_for_status.return_value = None

        with patch("engine.requests.post", return_value=mock_response) as post:
            decision = generator.decide("How many teams are there?")

        self.assertEqual(decision.action, "answer_from_query")
        self.assertIn("competition", post.call_args.kwargs["json"]["messages"][0]["content"])
        self.assertIn("CREATE TABLE team", post.call_args.kwargs["json"]["messages"][0]["content"])
        self.assertEqual(post.call_args.args[0], "https://provider.test/v1/chat/completions")

    def test_semantic_guard_rejects_changed_coach_having_at_coach_grain(self):
        question = "کدام تیم‌ها در طول فصل سرمربی عوض کرده‌اند؟"
        bad_sql = """
            SELECT t.name, c.name_fa, MIN(m.round), MAX(m.round), COUNT(*)
            FROM match_coach mc
            JOIN match m ON m.match_id = mc.match_id
            JOIN team t ON t.team_id = mc.team_id
            JOIN coach c ON c.coach_id = mc.coach_id
            GROUP BY t.team_id, c.coach_id
            HAVING COUNT(DISTINCT c.coach_id) > 1
        """
        issue = self.engine._semantic_sql_issue(question, bad_sql)
        self.assertIsNotNone(issue)
        self.assertIn("two grains", issue)

    def test_semantic_guard_accepts_two_grain_changed_coach_query(self):
        question = "کدام تیم‌ها در طول فصل سرمربی عوض کرده‌اند؟"
        valid_sql = """
            WITH changed AS (
                SELECT team_id FROM match_coach
                GROUP BY team_id HAVING COUNT(DISTINCT coach_id) > 1
            ), stints AS (
                SELECT team_id, coach_id, MIN(m.round) AS first_round,
                       MAX(m.round) AS last_round, COUNT(*) AS matches
                FROM match_coach mc JOIN match m ON m.match_id = mc.match_id
                GROUP BY team_id, coach_id
            )
            SELECT t.name, c.name_fa, s.first_round, s.last_round, s.matches
            FROM stints s JOIN changed ch ON ch.team_id = s.team_id
            JOIN team t ON t.team_id = s.team_id
            JOIN coach c ON c.coach_id = s.coach_id
        """
        self.assertIsNone(self.engine._semantic_sql_issue(question, valid_sql))

    def test_semantic_guard_requires_top_three_formation_pairs(self):
        question = "کدام سرمربی بیشترین آرایش متفاوت را استفاده کرده؟"
        sql = """
            SELECT c.name_fa, t.name,
                   COUNT(DISTINCT CASE WHEN mc.team_id = m.home_team_id
                       THEN m.home_formation ELSE m.away_formation END) AS formations
            FROM match_coach mc JOIN match m ON m.match_id = mc.match_id
            JOIN team t ON t.team_id = mc.team_id JOIN coach c ON c.coach_id = mc.coach_id
            WHERE m.status = 'finished'
            GROUP BY mc.coach_id, mc.team_id
            ORDER BY formations DESC LIMIT 1
        """
        issue = self.engine._semantic_sql_issue(question, sql)
        self.assertIsNotNone(issue)
        self.assertIn("top THREE", issue)

    def test_semantic_guard_accepts_top_three_formation_pairs(self):
        question = "کدام سرمربی بیشترین آرایش متفاوت را استفاده کرده؟"
        sql = """
            SELECT c.name_fa, t.name,
                   COUNT(DISTINCT CASE WHEN mc.team_id = m.home_team_id
                       THEN m.home_formation ELSE m.away_formation END) AS formations
            FROM match_coach mc JOIN match m ON m.match_id = mc.match_id
            JOIN team t ON t.team_id = mc.team_id JOIN coach c ON c.coach_id = mc.coach_id
            WHERE m.status = 'finished'
            GROUP BY mc.coach_id, mc.team_id
            ORDER BY formations DESC, c.name_fa ASC LIMIT 3
        """
        self.assertIsNone(self.engine._semantic_sql_issue(question, sql))

    def test_run_repairs_changed_coach_query_with_wrong_aggregation_grain(self):
        question = "کدام تیم‌ها در طول فصل سرمربی عوض کرده‌اند؟"
        bad = Decision(
            action="answer_from_query",
            intent="changed coaches",
            sql=(
                "SELECT t.name, c.name_fa, MIN(m.round), MAX(m.round), COUNT(*) "
                "FROM match_coach mc JOIN match m ON m.match_id=mc.match_id "
                "JOIN team t ON t.team_id=mc.team_id JOIN coach c ON c.coach_id=mc.coach_id "
                "GROUP BY t.team_id,c.coach_id HAVING COUNT(DISTINCT c.coach_id)>1"
            ),
            source="llm:test-model",
        )
        repaired = Decision(
            action="answer_from_query",
            intent="changed coaches",
            sql=(
                "WITH changed AS (SELECT team_id FROM match_coach GROUP BY team_id "
                "HAVING COUNT(DISTINCT coach_id)>1), stints AS ("
                "SELECT team_id,coach_id,MIN(m.round) first_round,MAX(m.round) last_round,COUNT(*) matches "
                "FROM match_coach mc JOIN match m ON m.match_id=mc.match_id GROUP BY team_id,coach_id) "
                "SELECT t.name,c.name_fa,s.first_round,s.last_round,s.matches FROM stints s "
                "JOIN changed ch ON ch.team_id=s.team_id JOIN team t ON t.team_id=s.team_id "
                "JOIN coach c ON c.coach_id=s.coach_id ORDER BY t.name,s.first_round"
            ),
            source="llm:test-model+repair",
        )
        with patch.object(self.engine.llm, "api_key", "test-token"), patch.object(
            self.engine.llm, "decide", return_value=bad
        ), patch.object(self.engine.llm, "repair", return_value=repaired) as repair_mock:
            result = self.engine.run(question)
        repair_mock.assert_called_once()
        self.assertEqual(result["action"], "answer_from_query")
        self.assertEqual(result["trace"]["row_count"], 8)
        self.assertEqual(result["rows"][0], ["Fajr Sepasi", "رسول خطیبی", 1, 8, 6])

    def test_run_repairs_formation_query_that_returns_only_one_pair(self):
        question = "کدام سرمربی بیشترین آرایش متفاوت را استفاده کرده؟"
        bad_sql = (
            "SELECT c.name_fa,t.name,COUNT(DISTINCT CASE WHEN mc.team_id=m.home_team_id "
            "THEN m.home_formation ELSE m.away_formation END) formations "
            "FROM match_coach mc JOIN match m ON m.match_id=mc.match_id "
            "JOIN team t ON t.team_id=mc.team_id JOIN coach c ON c.coach_id=mc.coach_id "
            "WHERE m.status='finished' GROUP BY mc.coach_id,mc.team_id "
            "ORDER BY formations DESC LIMIT 1"
        )
        good_sql = bad_sql.rsplit("LIMIT", 1)[0] + "LIMIT 3"
        bad = Decision("answer_from_query", "formation variety", bad_sql, source="llm:test-model")
        repaired = Decision("answer_from_query", "formation variety", good_sql, source="llm:test-model+repair")
        with patch.object(self.engine.llm, "api_key", "test-token"), patch.object(
            self.engine.llm, "decide", return_value=bad
        ), patch.object(self.engine.llm, "repair", return_value=repaired) as repair_mock:
            result = self.engine.run(question)
        repair_mock.assert_called_once()
        self.assertEqual(result["action"], "answer_from_query")
        self.assertEqual(result["trace"]["row_count"], 3)
        self.assertEqual(result["rows"][0], ["قاسم شهبا", "Mes Shahr-e Babak", 5])


    def test_semantic_completion_converts_coach_match_ids_to_match_rounds(self):
        question = "کدام تیم‌ها در طول فصل سرمربی عوض کرده‌اند؟"
        generated_sql = (
            "WITH changed_teams AS (SELECT team_id FROM match_coach GROUP BY team_id "
            "HAVING COUNT(DISTINCT coach_id) > 1) "
            "SELECT t.name AS team, c.name_fa AS coach, MIN(mc.match_id) AS first_round, "
            "MAX(mc.match_id) AS last_round, COUNT(*) AS matches "
            "FROM match_coach mc JOIN changed_teams ct ON mc.team_id = ct.team_id "
            "JOIN coach c ON mc.coach_id = c.coach_id JOIN team t ON mc.team_id = t.team_id "
            "GROUP BY mc.team_id, mc.coach_id ORDER BY t.name, first_round"
        )
        fixed_sql, fixes = self.engine._apply_semantic_completions(question, generated_sql)
        self.assertTrue(any("match.round" in fix for fix in fixes))
        self.assertIn("MIN(match_round.round)", fixed_sql)
        self.assertIn("MAX(match_round.round)", fixed_sql)
        self.assertIsNone(self.engine._semantic_sql_issue(question, fixed_sql))
        result = self.engine.execute(fixed_sql)
        self.assertEqual(result["trace"]["row_count"], 8)
        self.assertEqual(result["rows"][0], ["Fajr Sepasi", "رسول خطیبی", 1, 8, 6])
        self.assertEqual(result["rows"][-1], ["Zob Ahan", "محمد ربیعی", 9, 11, 3])

    def test_semantic_completion_adds_coach_lookup_and_finished_scope_for_formations(self):
        question = "کدام سرمربی بیشترین آرایش متفاوت را استفاده کرده؟"
        generated_sql = (
            "SELECT coach.name_fa AS coach, team.name AS team, "
            "COUNT(DISTINCT CASE WHEN match_coach.team_id = match.home_team_id "
            "THEN match.home_formation ELSE match.away_formation END) AS formations "
            "FROM match_coach JOIN match ON match_coach.match_id = match.match_id "
            "JOIN team ON match_coach.team_id = team.team_id "
            "GROUP BY match_coach.coach_id, match_coach.team_id "
            "ORDER BY formations DESC, coach.name_fa LIMIT 3"
        )
        fixed_sql, fixes = self.engine._apply_semantic_completions(question, generated_sql)
        self.assertTrue(any("coach lookup join" in fix for fix in fixes))
        self.assertTrue(any("finished-match scope" in fix for fix in fixes))
        self.assertIn("JOIN coach ON coach.coach_id = match_coach.coach_id", fixed_sql)
        self.assertIn("WHERE match.status = 'finished'", fixed_sql)
        self.assertIsNone(self.engine._semantic_sql_issue(question, fixed_sql))
        result = self.engine.execute(fixed_sql)
        self.assertEqual(result["rows"], [
            ["قاسم شهبا", "Mes Shahr-e Babak", 5],
            ["سعید اخباری", "Chadormalu Ardakan", 4],
            ["جواد نکونام", "Tractor", 3],
        ])

    def test_run_applies_semantic_completions_and_records_them_in_trace(self):
        question = "کدام تیم‌ها در طول فصل سرمربی عوض کرده‌اند؟"
        bad = Decision(
            action="answer_from_query",
            intent="changed-coach history",
            sql=(
                "WITH changed_teams AS (SELECT team_id FROM match_coach GROUP BY team_id "
                "HAVING COUNT(DISTINCT coach_id) > 1) "
                "SELECT t.name, c.name_fa, MIN(mc.match_id), MAX(mc.match_id), COUNT(*) "
                "FROM match_coach mc JOIN changed_teams ct ON mc.team_id = ct.team_id "
                "JOIN coach c ON mc.coach_id = c.coach_id JOIN team t ON mc.team_id = t.team_id "
                "GROUP BY mc.team_id, mc.coach_id ORDER BY t.name"
            ),
            source="llm:test-model",
        )
        with patch.object(self.engine.llm, "api_key", "test-token"), patch.object(
            self.engine.llm, "decide", return_value=bad
        ), patch.object(self.engine.llm, "repair") as repair_mock:
            result = self.engine.run(question)
        repair_mock.assert_not_called()
        self.assertEqual(result["action"], "answer_from_query")
        self.assertEqual(result["trace"]["row_count"], 8)
        self.assertTrue(result["trace"].get("semantic_repairs"))


    def test_run_applies_formation_join_and_scope_repairs_before_execution(self):
        question = "کدام سرمربی بیشترین آرایش متفاوت را استفاده کرده؟"
        bad = Decision(
            action="answer_from_query",
            intent="formation variety",
            sql=(
                "SELECT coach.name_fa AS coach, team.name AS team, "
                "COUNT(DISTINCT CASE WHEN match_coach.team_id = match.home_team_id "
                "THEN match.home_formation ELSE match.away_formation END) AS formations "
                "FROM match_coach JOIN match ON match_coach.match_id = match.match_id "
                "JOIN team ON match_coach.team_id = team.team_id "
                "GROUP BY match_coach.coach_id, match_coach.team_id "
                "ORDER BY formations DESC, coach.name_fa LIMIT 3"
            ),
            source="llm:test-model",
        )
        with patch.object(self.engine.llm, "api_key", "test-token"), patch.object(
            self.engine.llm, "decide", return_value=bad
        ), patch.object(self.engine.llm, "repair") as repair_mock:
            result = self.engine.run(question)
        repair_mock.assert_not_called()
        self.assertEqual(result["action"], "answer_from_query")
        self.assertEqual(result["rows"], [
            ["قاسم شهبا", "Mes Shahr-e Babak", 5],
            ["سعید اخباری", "Chadormalu Ardakan", 4],
            ["جواد نکونام", "Tractor", 3],
        ])
        self.assertEqual(len(result["trace"].get("semantic_repairs", [])), 2)

    def test_semantic_completion_restores_required_league_goal_difference_column(self):
        question = "جدول لیگ را چه تیمی صدرنشین است؟"
        generated_sql = (
            "SELECT team, played, points FROM v_standings "
            "ORDER BY points DESC, goal_diff DESC, goals_for DESC LIMIT 1"
        )
        fixed_sql, fixes = self.engine._apply_semantic_completions(question, generated_sql)
        self.assertIn("goal_diff", fixes[0])
        self.assertIn("SELECT team, played, points, goal_diff FROM v_standings", fixed_sql)
        result = self.engine.execute(fixed_sql)
        self.assertEqual(result["rows"], [["Persepolis", 11, 23, 14]])

    def test_semantic_completion_uses_coachs_actual_home_or_away_formation(self):
        question = "کدام سرمربی بیشترین آرایش متفاوت را استفاده کرده؟"
        generated_sql = (
            "SELECT coach.name_fa AS coach, team.name AS team, "
            "COUNT(DISTINCT COALESCE(match.home_formation, match.away_formation)) AS formations "
            "FROM match_coach JOIN match ON match.match_id = match_coach.match_id "
            "JOIN team ON team.team_id = match_coach.team_id "
            "JOIN coach ON coach.coach_id = match_coach.coach_id "
            "WHERE match.status = 'finished' "
            "GROUP BY match_coach.coach_id, match_coach.team_id "
            "ORDER BY formations DESC, coach.name_fa LIMIT 3"
        )
        fixed_sql, fixes = self.engine._apply_semantic_completions(question, generated_sql)
        self.assertTrue(any("home/away formation" in fix for fix in fixes))
        self.assertIn(
            "CASE WHEN match_coach.team_id = match.home_team_id "
            "THEN match.home_formation ELSE match.away_formation END",
            fixed_sql,
        )
        self.assertIsNone(self.engine._semantic_sql_issue(question, fixed_sql))
        result = self.engine.execute(fixed_sql)
        self.assertEqual(result["rows"], [
            ["قاسم شهبا", "Mes Shahr-e Babak", 5],
            ["سعید اخباری", "Chadormalu Ardakan", 4],
            ["جواد نکونام", "Tractor", 3],
        ])

    def test_semantic_completion_adds_player_name_tiebreak_for_equal_minutes(self):
        question = "کدام بازیکن بیشترین دقیقهٔ بازی را داشته؟"
        generated_sql = (
            "SELECT p.name_fa AS player, t.name AS team, SUM(vp.minutes_played) AS minutes "
            "FROM v_player_minutes vp JOIN player p ON vp.player_id = p.player_id "
            "JOIN team t ON vp.team_id = t.team_id "
            "GROUP BY p.player_id, vp.team_id ORDER BY minutes DESC LIMIT 5"
        )
        fixed_sql, fixes = self.engine._apply_semantic_completions(question, generated_sql)
        self.assertTrue(any("player-name tie-break" in fix for fix in fixes))
        self.assertIn("ORDER BY minutes DESC, player ASC LIMIT 5", fixed_sql)
        result = self.engine.execute(fixed_sql)
        self.assertEqual(result["rows"], [
            ["ابوالفضل رزاق پور", "Foolad", 990],
            ["حامد لک", "Foolad", 990],
            ["حسین پورحمیدی", "Paykan", 990],
            ["داود نوشی صوفیانی", "Zob Ahan", 990],
            ["سیدحسین حسینی", "Sepahan", 990],
        ])

    def test_run_applies_three_output_shape_and_metric_repairs_without_llm_repair(self):
        cases = [
            (
                "جدول لیگ را چه تیمی صدرنشین است؟",
                "SELECT team, played, points FROM v_standings ORDER BY points DESC, goal_diff DESC, goals_for DESC LIMIT 1",
                [["Persepolis", 11, 23, 14]],
            ),
            (
                "کدام سرمربی بیشترین آرایش متفاوت را استفاده کرده؟",
                "SELECT coach.name_fa AS coach, team.name AS team, COUNT(DISTINCT COALESCE(match.home_formation, match.away_formation)) AS formations FROM match_coach JOIN match ON match.match_id = match_coach.match_id JOIN team ON team.team_id = match_coach.team_id JOIN coach ON coach.coach_id = match_coach.coach_id WHERE match.status='finished' GROUP BY match_coach.coach_id, match_coach.team_id ORDER BY formations DESC LIMIT 3",
                [["قاسم شهبا", "Mes Shahr-e Babak", 5], ["سعید اخباری", "Chadormalu Ardakan", 4], ["جواد نکونام", "Tractor", 3]],
            ),
            (
                "کدام بازیکن بیشترین دقیقهٔ بازی را داشته؟",
                "SELECT p.name_fa AS player, t.name AS team, SUM(vp.minutes_played) AS minutes FROM v_player_minutes vp JOIN player p ON vp.player_id=p.player_id JOIN team t ON vp.team_id=t.team_id GROUP BY p.player_id,vp.team_id ORDER BY minutes DESC LIMIT 5",
                [["ابوالفضل رزاق پور", "Foolad", 990], ["حامد لک", "Foolad", 990], ["حسین پورحمیدی", "Paykan", 990], ["داود نوشی صوفیانی", "Zob Ahan", 990], ["سیدحسین حسینی", "Sepahan", 990]],
            ),
        ]
        with patch.object(self.engine.llm, "api_key", "test-token"), patch.object(
            self.engine.llm, "repair"
        ) as repair_mock:
            for question, sql, expected in cases:
                with self.subTest(question=question), patch.object(
                    self.engine.llm, "decide", return_value=Decision(
                        action="answer_from_query", intent="test metric", sql=sql, source="llm:test-model"
                    )
                ):
                    result = self.engine.run(question)
                    self.assertEqual(result["action"], "answer_from_query")
                    self.assertEqual(result["rows"], expected)
        repair_mock.assert_not_called()

    def test_write_sql_is_rejected(self):
        sql, reason = self.engine.validate_sql("DELETE FROM match")
        self.assertIsNone(sql)
        self.assertTrue(reason)

    def test_multiple_statements_are_rejected(self):
        sql, reason = self.engine.validate_sql("SELECT 1; SELECT 2")
        self.assertIsNone(sql)
        self.assertTrue(reason)

    def test_sqlite_catalog_is_not_queryable(self):
        with self.assertRaises(RuntimeError):
            self.engine.execute("SELECT name FROM sqlite_master")

    def test_read_only_query_execution(self):
        result = self.engine.execute("SELECT COUNT(*) AS team_count FROM team")
        self.assertEqual(result["rows"], [[18]])
        self.assertTrue(result["trace"]["dry_run"]["passed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
