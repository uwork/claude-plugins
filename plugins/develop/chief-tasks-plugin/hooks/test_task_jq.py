"""Run TASK_JQ in task-jq.ts (the jq filter that trims task-list --full) and the jq filters in register.tsx through the real jq.

Tests run by `claude plugin test` cannot start external processes, so the jq checks live in this file.
Run: python3 -m unittest plugins/develop/chief-tasks-plugin/hooks/test_task_jq.py
"""

import json
import pathlib
import re
import shutil
import subprocess
import unittest

BOARD = pathlib.Path(__file__).with_name("task-jq.ts")
PROGRAM = re.search(r"TASK_JQ = String\.raw`(.*?)`", BOARD.read_text(encoding="utf-8"), re.S).group(1)


def run_jq(tasks, program=PROGRAM, chains=None):
    args = [] if chains is None else ["--argjson", "chains", json.dumps(chains)]
    proc = subprocess.run(["jq", "-c", *args, program], input=json.dumps({"result": {"tasks": tasks}}), capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


REGISTER = pathlib.Path(__file__).with_name("register.tsx")
FOLLOW_PROGRAM = re.search(r"followCommand = .*?\| jq -c '(.*?)' \$\{MARKER\}", REGISTER.read_text(encoding="utf-8")).group(1)


def task(i, status="completed", result=None, **extra):
    return {"id": f"task_{i}", "status": status, "task_title": f"t{i}", "result": result, **extra}


# The plugin's Bash cuts stdout at 30,000 bytes of UTF-8. Every query stays under 25,000 bytes
FITS = 25_000


def utf8(out):
    return len(out.encode("utf-8"))


def report(**fields):
    return json.dumps(fields, ensure_ascii=False)


@unittest.skipIf(shutil.which("jq") is None, "jq is not installed")
class TaskJq(unittest.TestCase):
    def ok(self, tasks, chains=None):
        code, out, err = run_jq(tasks, chains=chains)
        self.assertEqual(code, 0, err)
        return json.loads(out)["result"]

    def test_reads_title_outcome_subject_and_prefers_display_name(self):
        r = self.ok([task(1, result=report(outcome="failed", subject="件名", body="本文"), display_name="表示名")])
        t = r["tasks"][0]
        self.assertEqual((t["title"], t["outcome"], t["subject"]), ("表示名", "failed", "件名"))

    def test_a_result_written_by_task_update_is_kept_and_cut(self):
        r = self.ok([task(1, result="中止(起動の失敗)。別の dispatch で成功"), task(2, result="あ" * 500), task(3, result=report(subject="件名")), task(4, result="{")])
        t1, t2, t3, t4 = r["tasks"]
        self.assertEqual(t1["result"], "中止(起動の失敗)。別の dispatch で成功")
        self.assertEqual(len(t2["result"]), 120)
        self.assertEqual(t3["result"], "")
        self.assertEqual(t4["result"], "{")

    def test_falls_back_to_task_title(self):
        self.assertEqual(self.ok([task(1)])["tasks"][0]["title"], "t1")

    def test_a_result_that_is_not_an_object_drops_only_its_fields(self):
        tasks = [task(i, result=res) for i, res in enumerate(['"42"', "42", "true", "[1]", '"done"', "{", None, 7, [1], '{"body":5,"subject":3}'])]
        r = self.ok(tasks)
        self.assertEqual(len(r["tasks"]), 10)
        self.assertTrue(all(t["subject"] == "" and t["outcome"] == "" for t in r["tasks"]))

    def test_marker_lines_survive_a_long_body(self):
        body = "あ" * 3000 + "\nPR: https://github.com/a/b/pull/9\n未解決: なし"
        t = self.ok([task(1, result=report(body=body))])["tasks"][0]
        self.assertIn("PR: https://github.com/a/b/pull/9", t["body"])
        self.assertIn("未解決: なし", t["body"])
        self.assertLess(len(t["body"]), 800)

    def test_english_unresolved_line_survives_a_long_body(self):
        body = "a" * 3000 + "\nPR: https://github.com/a/b/pull/9\nUnresolved: none"
        t = self.ok([task(1, result=report(body=body))])["tasks"][0]
        self.assertIn("Unresolved: none", t["body"])

    def test_keeps_the_open_tasks_and_the_newest_12_completed(self):
        tasks = [task(0, "failed")] + [task(i) for i in range(1, 46)] + [task(99, "dispatched")]
        r = self.ok(tasks)
        ids = [t["id"] for t in r["tasks"]]
        self.assertIn("task_0", ids)
        self.assertIn("task_99", ids)
        self.assertEqual(len([t for t in r["tasks"] if t["status"] == "completed"]), 12)
        self.assertIn("task_45", ids)
        self.assertNotIn("task_1", ids)
        self.assertEqual(r["omitted"], 33)
        self.assertEqual(r["omittedOpen"], 0)

    def test_over_20_open_tasks_keep_failed_and_blocked_first(self):
        tasks = [task(100, "failed"), task(101, "blocked"), task(102, "ready", result=report(outcome="failed"))] + [task(i, "dispatched") for i in range(30)]
        r = self.ok(tasks)
        ids = [t["id"] for t in r["tasks"]]
        self.assertEqual(len(ids), 22)
        for must in ("task_100", "task_101", "task_102"):
            self.assertIn(must, ids)
        self.assertEqual(r["omittedOpen"], 11)
        self.assertEqual(r["omittedFailed"], 0)

    def test_more_than_20_failed_tasks_are_all_kept(self):
        tasks = [task(i, "failed") for i in range(25)] + [task(100 + i, "completed", result=report(outcome="timed_out")) for i in range(5)] + [task(200 + i, "dispatched") for i in range(30)]
        r = self.ok(tasks)
        ids = [t["id"] for t in r["tasks"]]
        for i in range(25):
            self.assertIn(f"task_{i}", ids)
        for i in range(5):
            self.assertIn(f"task_{100 + i}", ids)
        self.assertEqual(r["omittedFailed"], 0)
        self.assertEqual(r["omittedOpen"], 10)

    def test_failed_tasks_cut_by_the_budget_are_counted_as_failed_not_as_open(self):
        text = "あ" * 1000
        tasks = [task(i, "failed", result=report(subject=text, body=text), task_title=text) for i in range(60)] + [task(100, "dispatched")]
        r = self.ok(tasks)
        self.assertGreater(r["omittedFailed"], 0)
        self.assertEqual(len(r["tasks"]) + r["omittedFailed"] + r["omittedOpen"], 61)
        self.assertNotIn("task_100", [t["id"] for t in r["tasks"]])

    def test_the_budget_counts_utf8_bytes_so_cjk_and_astral_characters_stay_under_the_bash_limit(self):
        for ch in ("あ", "\U0001F600", "\U00020BB7"):
            text = ch * 800
            for status in ("completed", "failed", "dispatched"):
                tasks = [task(i, status, result=report(subject=text, body=text), task_title=text) for i in range(80)]
                code, out, _ = run_jq(tasks)
                self.assertEqual(code, 0)
                self.assertLess(utf8(out), FITS, f"{ch}/{status}")

    def test_many_failed_japanese_tasks_from_the_verification_stay_under_the_bash_limit(self):
        body = "う" * 5000 + "\nPR: " + "x" * 300
        tasks = [{"id": f"task_{i}", "status": "failed" if i % 3 == 0 else "in_progress", "title": "あ" * 100, "result": report(outcome="x", subject="い" * 300, body=body)} for i in range(200)]
        code, out, _ = run_jq(tasks)
        self.assertEqual(code, 0)
        self.assertLess(utf8(out), FITS)
        self.assertGreater(json.loads(out)["result"]["omittedFailed"], 0)

    def test_a_non_object_task_element_is_skipped_not_fatal(self):
        r = self.ok([task(1), "x", 5, None, [1], task(2)])
        self.assertEqual([t["id"] for t in r["tasks"]], ["task_1", "task_2"])

    def test_output_stays_under_the_bash_limit_for_the_worst_case(self):
        body = "あ" * 5000 + "\n" + "PR: https://github.com/a/b/pull/9\n" * 50
        for status in ("completed", "dispatched", "mixed"):
            tasks = [
                task(i, status if status != "mixed" else ("completed" if i % 2 else "failed"), result=report(subject="い" * 900, body=body), task_title="う" * 500)
                for i in range(200)
            ]
            code, out, _ = run_jq(tasks)
            self.assertEqual(code, 0)
            self.assertLess(utf8(out), FITS, status)

    def test_a_completed_task_whose_report_failed_is_an_old_completed_one_as_orca_says(self):
        tasks = [task(0, "completed", result=report(outcome="failed"))] + [task(i) for i in range(1, 16)]
        r = self.ok(tasks)
        self.assertNotIn("task_0", [t["id"] for t in r["tasks"]])
        self.assertEqual((r["omitted"], r["omittedFailed"]), (4, 0))

    def test_every_failure_word_that_phase_of_knows_is_kept(self):
        for word in ("failed", "failure", "error", "errored", "cancelled", "canceled", "aborted", "timeout", "timed_out", "FAILURE"):
            tasks = [task(0, "dispatched", result=report(outcome=word))] + [task(i, "dispatched") for i in range(1, 30)]
            ids = [t["id"] for t in self.ok(tasks)["tasks"]]
            self.assertIn("task_0", ids, word)

    def test_output_order_is_the_original_order(self):
        tasks = [task(0, "failed"), task(1), task(2, "dispatched"), task(3)]
        self.assertEqual([t["id"] for t in self.ok(tasks)["tasks"]], ["task_0", "task_1", "task_2", "task_3"])

    def test_the_output_stays_under_30000_even_with_control_characters_and_quotes(self):
        nasty = {
            "control": "\u0001" * 5000,
            "quote": '"' * 2000 + "\\" * 2000,
            "newline": "\n" * 3000,
        }
        for name, text in nasty.items():
            for status in ("completed", "dispatched", "failed"):
                tasks = [task(i, status, result=report(subject=text, body=text), task_title=text) for i in range(200)]
                code, out, _ = run_jq(tasks)
                self.assertEqual(code, 0, name)
                self.assertLess(utf8(out), FITS, f"{name}/{status}")
                self.assertTrue(json.loads(out)["ok"])

    def test_dropped_tasks_are_counted_when_the_budget_cuts(self):
        text = '"' * 1500
        tasks = [task(i, "dispatched", result=report(subject=text, body=text), task_title=text) for i in range(20)]
        r = self.ok(tasks)
        self.assertEqual(len(r["tasks"]) + r["omittedOpen"] + r["omittedFailed"], 20)

    def test_fields_are_cut_to_their_limits(self):
        body = "a" * 300 + "\nPR: " + "p" * 200 + "\n未解決: " + "u" * 200 + "\nPR: https://github.com/a/b/pull/3"
        t = self.ok([task(1, "x" * 30, result=report(outcome="o" * 30, subject="s" * 300, body=body), id="i" * 100, display_name="d" * 200)])["tasks"][0]
        self.assertEqual((len(t["id"]), len(t["status"]), len(t["title"]), len(t["outcome"]), len(t["subject"])), (60, 20, 200, 20, 120))
        self.assertEqual((t.get("titleCut"), t.get("subjectCut")), (None, True))
        head, _, marks = t["body"].partition("\n")
        self.assertEqual(len(head), 200)
        lines = marks.split("\n")
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(lines[0]), 120)
        self.assertTrue(lines[1].startswith("PR: https://github.com"))

    def test_a_title_of_200_characters_is_kept_whole_and_a_longer_one_says_it_was_cut(self):
        whole, cut = self.ok([task(1, display_name="題" * 200), task(2, display_name="題" * 201)])["tasks"]
        self.assertEqual((whole["title"], "titleCut" in whole), ("題" * 200, False))
        self.assertEqual((len(cut["title"]), cut["titleCut"]), (200, True))

    def test_a_subject_or_result_at_its_limit_says_nothing_and_one_past_it_says_it_was_cut(self):
        t = self.ok([task(1, result=report(subject="件" * 120)), task(2, result=report(subject="件" * 121)), task(3, result="結" * 120), task(4, result="結" * 121)])["tasks"]
        self.assertEqual([("subjectCut" in x, "resultCut" in x) for x in t], [(False, False), (True, False), (False, False), (False, True)])

    def test_the_newest_open_tasks_are_kept_and_blocked_comes_first(self):
        tasks = [task(0, "blocked")] + [task(i, "dispatched") for i in range(1, 26)]
        ids = [t["id"] for t in self.ok(tasks)["tasks"]]
        self.assertEqual(ids, ["task_0"] + [f"task_{i}" for i in range(7, 26)])

    def test_a_chain_whose_latest_member_is_new_is_kept_whole_even_when_its_head_is_old(self):
        tasks = [task(i) for i in range(0, 40)]
        chains = {"task_0": "task_0", "task_1": "task_0", "task_39": "task_0"}
        r = self.ok(tasks, chains)
        ids = [t["id"] for t in r["tasks"]]
        for must in ("task_0", "task_1", "task_39"):
            self.assertIn(must, ids)
        self.assertEqual(len(ids), 12 + 2)
        self.assertEqual(r["omitted"], 40 - 3 - 11)

    def test_a_chain_whose_latest_member_is_old_is_dropped_whole(self):
        tasks = [task(i) for i in range(0, 40)]
        chains = {"task_0": "task_0", "task_1": "task_0", "task_2": "task_0"}
        r = self.ok(tasks, chains)
        ids = [t["id"] for t in r["tasks"]]
        self.assertFalse(any(f"task_{i}" in ids for i in (0, 1, 2)))
        self.assertEqual(len(ids), 12)

    def test_a_chain_is_classified_by_its_latest_member_so_an_old_failure_is_history(self):
        tasks = [task(0, "failed"), task(1, "completed")] + [task(i) for i in range(2, 40)]
        chains = {"task_0": "task_0", "task_1": "task_0"}
        r = self.ok(tasks, chains)
        ids = [t["id"] for t in r["tasks"]]
        self.assertNotIn("task_0", ids)
        self.assertEqual(r["omittedFailed"], 0)

    def test_an_open_latest_member_keeps_the_whole_chain_with_its_finished_head(self):
        tasks = [task(0, "completed")] + [task(i) for i in range(1, 40)] + [task(99, "dispatched")]
        chains = {"task_0": "task_0", "task_99": "task_0"}
        r = self.ok(tasks, chains)
        ids = [t["id"] for t in r["tasks"]]
        self.assertIn("task_0", ids)
        self.assertIn("task_99", ids)

    def test_the_budget_counts_a_chain_as_one_unit(self):
        text = "あ" * 1000
        tasks = [task(i, "dispatched", result=report(subject=text, body=text), task_title=text) for i in range(40)]
        chains = {f"task_{i}": "task_0" for i in range(4)}
        r = self.ok(tasks, chains)
        ids = [t["id"] for t in r["tasks"]]
        got = [i for i in range(4) if f"task_{i}" in ids]
        self.assertIn(len(got), (0, 4))

    def test_without_chains_each_task_is_its_own_unit(self):
        self.assertEqual(self.ok([task(1), task(2)], {})["tasks"][0]["id"], "task_1")

    def test_a_big_chain_over_the_budget_keeps_its_head_and_latest_instead_of_vanishing(self):
        text = "あ" * 1000
        tasks = [task(i, "dispatched", result=report(subject=text, body=text), task_title=text) for i in range(60)]
        chains = {f"task_{i}": "task_0" for i in range(60)}
        r = self.ok(tasks, chains)
        self.assertEqual([t["id"] for t in r["tasks"]], ["task_0", "task_59"])
        self.assertEqual(r["omittedOpen"], 0)

    def test_a_chain_within_the_budget_is_kept_whole(self):
        chains = {f"task_{i}": "task_0" for i in range(5)}
        self.assertEqual(len(self.ok([task(i, "dispatched") for i in range(5)], chains)["tasks"]), 5)

    def test_a_broken_expression_is_detected_by_this_test(self):
        broken = PROGRAM.replace(".display_name // .task_title", ".nope_a // .nope_b")
        code, out, _ = run_jq([task(1, display_name="表示名")], broken)
        self.assertEqual(code, 0)
        self.assertNotEqual(json.loads(out)["result"]["tasks"][0]["title"], "表示名")


@unittest.skipIf(shutil.which("jq") is None, "jq is not installed")
class FollowJq(unittest.TestCase):
    def run_follow(self, document):
        proc = subprocess.run(["jq", "-c", FOLLOW_PROGRAM], input=json.dumps(document), capture_output=True, text=True)
        return proc.returncode, proc.stdout

    def test_a_parent_is_passed_on_and_no_parent_is_null(self):
        self.assertEqual(json.loads(self.run_follow({"ok": True, "result": {"followUpOf": "ctx_a1"}})[1])["result"]["followUpOf"], "ctx_a1")
        self.assertIsNone(json.loads(self.run_follow({"ok": True, "result": {}})[1])["result"]["followUpOf"])

    def test_an_error_answer_is_not_turned_into_no_parent(self):
        code, out = self.run_follow({"ok": False, "error": {"code": "dispatch_not_found", "message": "x"}})
        answered = code == 0 and json.loads(out).get("ok") is True
        self.assertFalse(answered, out)


def register_program(name):
    found = re.search(rf"^const {name} = '(.*)'$", REGISTER.read_text(encoding="utf-8"), re.M)
    return None if found is None else found.group(1)


def run_program(name, document):
    program = register_program(name)
    if program is None:
        raise AssertionError(f"register.tsx has no {name}")
    proc = subprocess.run(["jq", "-c", program], input=json.dumps(document, ensure_ascii=False), capture_output=True, text=True)
    return proc.returncode, proc.stdout


LONG = "長い本文。" * 1000


@unittest.skipIf(shutil.which("jq") is None, "jq is not installed")
class MailJq(unittest.TestCase):
    def mail(self, i, payload):
        return {"id": f"msg_{i}", "type": "escalation", "from": "term_x", "to": "run:run_a1", "subject": LONG, "handled": False, "body": LONG, "payload": payload}

    def test_100_long_messages_keep_only_type_handled_and_task_and_fit_far_under_the_bash_limit(self):
        code, out = run_program("MAIL_JQ", {"ok": True, "result": {"messages": [self.mail(i, {"taskId": f"task_{i:012x}", "dispatchId": "ctx_a1", "note": LONG}) for i in range(100)]}})
        self.assertEqual(code, 0)
        self.assertLess(len(out), 15000)
        body = json.loads(out)
        self.assertTrue(body["ok"])
        self.assertEqual(body["result"]["messages"][0], {"type": "escalation", "handled": False, "payload": {"taskId": "task_000000000000"}})
        self.assertEqual(len(body["result"]["messages"]), 100)

    def test_a_payload_that_is_null_or_not_an_object_keeps_the_message_without_a_task_and_a_non_object_message_is_skipped(self):
        code, out = run_program("MAIL_JQ", {"ok": True, "result": {"messages": [self.mail(1, None), self.mail(2, "x"), "not a message"]}})
        self.assertEqual(code, 0)
        self.assertEqual([m["payload"] for m in json.loads(out)["result"]["messages"]], [{"taskId": None}, {"taskId": None}])

    def test_long_types_and_task_ids_are_cut_so_100_messages_stay_under_the_bash_limit(self):
        mails = [dict(self.mail(i, {"taskId": "あ" * 5000}), type="い" * 5000) for i in range(100)]
        code, out = run_program("MAIL_JQ", {"ok": True, "result": {"messages": mails}})
        self.assertEqual(code, 0)
        self.assertLess(utf8(out), FITS)

    def test_messages_left_out_by_the_budget_are_counted(self):
        mails = [dict(self.mail(i, {"taskId": "あ" * 60}), type="い" * 20) for i in range(100)]
        result = json.loads(run_program("MAIL_JQ", {"ok": True, "result": {"messages": mails}})[1])["result"]
        self.assertEqual(len(result["messages"]) + result["omitted"], 100)

    def test_an_error_answer_keeps_ok_false_and_its_message(self):
        code, out = run_program("MAIL_JQ", {"ok": False, "error": {"code": "run_not_found", "message": "Run run_x was not found."}})
        self.assertEqual(code, 0)
        body = json.loads(out)
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"]["message"], "Run run_x was not found.")


@unittest.skipIf(shutil.which("jq") is None, "jq is not installed")
class WorkerJq(unittest.TestCase):
    FIELDS = {"taskId", "state", "dispatchId", "outcome", "terminalState", "liveness"}

    def worker(self, i):
        return {"agent": "claude", "dispatchId": f"ctx_{i:012x}", "host": "local", "liveness": "exited", "outcome": "succeeded", "state": "ready", "taskId": f"task_{i:012x}", "terminal": "term_" + "x" * 36, "terminalState": "exited", "workspace": LONG}

    def test_keeps_only_the_fields_the_board_reads_and_100_workers_fit_far_under_the_bash_limit(self):
        code, out = run_program("WORKER_JQ", {"ok": True, "result": {"workers": [self.worker(i) for i in range(100)], "scope": {"run": "run_a1"}}})
        self.assertEqual(code, 0)
        self.assertLess(len(out), 20000)
        workers = json.loads(out)["result"]["workers"]
        self.assertEqual(len(workers), 100)
        self.assertEqual(set(workers[0]), self.FIELDS)
        self.assertEqual(workers[0]["dispatchId"], "ctx_000000000000")

    def test_hundreds_of_workers_with_long_fields_stay_under_the_bash_limit_keeping_the_newest_first(self):
        workers = [dict(self.worker(i), state="あ" * 500, outcome="い" * 500) for i in range(400)]
        code, out = run_program("WORKER_JQ", {"ok": True, "result": {"workers": workers}})
        self.assertEqual(code, 0)
        self.assertLess(utf8(out), FITS)
        kept = json.loads(out)["result"]["workers"]
        self.assertGreater(len(kept), 0)
        self.assertEqual([w["dispatchId"] for w in kept], [f"ctx_{i:012x}" for i in range(len(kept))])

    def test_workers_left_out_by_the_budget_are_counted(self):
        workers = [dict(self.worker(i), state="あ" * 500) for i in range(400)]
        code, out = run_program("WORKER_JQ", {"ok": True, "result": {"workers": workers}})
        result = json.loads(out)["result"]
        self.assertLess(len(result["workers"]), 400)
        self.assertEqual(len(result["workers"]) + result["omitted"], 400)
        code, out = run_program("WORKER_JQ", {"ok": True, "result": {"workers": [self.worker(1)]}})
        self.assertEqual(json.loads(out)["result"]["omitted"], 0)

    def test_a_non_object_worker_is_skipped_and_an_error_answer_keeps_its_message(self):
        code, out = run_program("WORKER_JQ", {"ok": True, "result": {"workers": ["x", self.worker(1)]}})
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["result"]["workers"]), 1)
        code, out = run_program("WORKER_JQ", {"ok": False, "error": {"code": "x", "message": "m"}})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["error"]["message"], "m")



@unittest.skipIf(shutil.which("jq") is None, "jq is not installed")
class GateJq(unittest.TestCase):
    def gate(self, i, status, question):
        return {"id": f"gate_{i:012x}", "taskId": f"task_{i:012x}", "status": status, "question": question, "createdAt": "2026-11-23T00:00:00Z", "resolution": "x" * 500}

    def test_120_resolved_gates_from_the_verification_are_dropped_and_pending_ones_keep_only_what_the_board_reads(self):
        gates = [self.gate(i, "resolved", "質問" * 60) for i in range(120)] + [self.gate(500, "pending", "どうする? [選択肢: A / B]")]
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": gates, "runId": "run_a1"}})
        self.assertEqual(code, 0)
        self.assertLess(utf8(out), FITS)
        self.assertEqual(json.loads(out)["result"]["gates"], [{"id": "gate_0000000001f4", "taskId": "task_0000000001f4", "status": "pending", "question": "どうする? [選択肢: A / B]", "questionCut": False, "tail": None, "choicesCut": False, "options": None, "optionsCut": False}])
        self.assertEqual(json.loads(out)["result"]["omitted"], 0)

    def test_a_question_whose_choices_run_past_the_cut_says_the_choices_were_cut(self):
        listed = " / ".join(f"案{i:02d} 内容です" for i in range(45))
        question = "前置き" * 300 + "どれにしますか。 [選択肢: " + listed + "]"
        self.assertGreater(len(question), 1300)
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": [self.gate(1, "pending", question)]}})
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["result"]["gates"][0]["choicesCut"])

    def test_a_question_within_800_characters_is_whole_so_its_choices_are_never_cut(self):
        for q in ("手順: 先に [選択肢: A / B] の書式を説明する。" + "あ" * 500 + " 続行しますか？", "どれ? [選択肢: " + " / ".join(f"案{i:02d} 内容です" for i in range(45)) + "]"):
            code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": [self.gate(1, "pending", q)]}})
            row = json.loads(out)["result"]["gates"][0]
            self.assertEqual((row["questionCut"], row["choicesCut"]), (False, False), q[:20])

    def test_a_long_question_whose_choices_stay_in_the_kept_tail_is_not_cut(self):
        question = "前置き" * 300 + " [選択肢: はい / いいえ]"
        for q in (question, "前置き" * 300, "どうする? [選択肢: A / B]"):
            code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": [self.gate(1, "pending", q)]}})
            self.assertFalse(json.loads(out)["result"]["gates"][0]["choicesCut"], q[-20:])

    def test_pending_gates_left_out_by_the_budget_are_counted(self):
        gates = [self.gate(i, "pending", "質問" * 200) for i in range(60)]
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": gates}})
        result = json.loads(out)["result"]
        self.assertLess(len(result["gates"]), 60)
        self.assertEqual(len(result["gates"]) + result["omitted"], 60)

    def test_many_long_pending_gates_stay_under_the_bash_limit_and_keep_the_choices_at_the_end_of_the_question(self):
        gates = [self.gate(i, "Pending", "質問" * 3000 + " [選択肢: はい / いいえ]") for i in range(120)]
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": gates}})
        self.assertEqual(code, 0)
        self.assertLess(utf8(out), FITS)
        kept = json.loads(out)["result"]["gates"]
        self.assertGreater(len(kept), 0)
        self.assertTrue(kept[0]["question"].startswith("質問質問"))
        self.assertTrue(kept[0]["questionCut"])
        self.assertTrue(kept[0]["tail"].endswith("[選択肢: はい / いいえ]"))

    def test_the_head_of_a_question_is_kept_up_to_800_characters_and_a_longer_one_says_it_was_cut(self):
        whole = "背景" * 400
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": [self.gate(1, "pending", whole), self.gate(2, "pending", whole + "。おすすめは A")]}})
        a, b = json.loads(out)["result"]["gates"]
        self.assertEqual((a["question"], a["questionCut"], a["tail"]), (whole, False, None))
        self.assertEqual((b["question"], b["questionCut"]), (whole, True))
        self.assertTrue(b["tail"].endswith("おすすめは A"))

    def test_options_written_as_a_json_string_as_orca_returns_them_are_read_as_a_list(self):
        g = {**self.gate(1, "pending", "外す?"), "options": "[\"外す(おすすめ)\",\"残す\"]"}
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": [g]}})
        self.assertEqual(code, 0)
        row = json.loads(out)["result"]["gates"][0]
        self.assertEqual((row["options"], row["optionsCut"]), (["外す(おすすめ)", "残す"], False))

    def test_options_as_an_array_keep_only_strings_and_options_that_are_not_a_list_are_none(self):
        rows = [{**self.gate(1, "pending", "q"), "options": ["A", 1, None, "B"]}, {**self.gate(2, "pending", "q"), "options": "{"}, {**self.gate(3, "pending", "q"), "options": "\"A\""}, {**self.gate(4, "pending", "q"), "options": 5}]
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": rows}})
        self.assertEqual([r["options"] for r in json.loads(out)["result"]["gates"]], [["A", "B"], None, None, None])

    def test_more_than_20_options_or_an_option_past_100_characters_say_the_options_were_cut(self):
        rows = [{**self.gate(1, "pending", "q"), "options": [f"案{i}" for i in range(21)]}, {**self.gate(2, "pending", "q"), "options": ["あ" * 101]}, {**self.gate(3, "pending", "q"), "options": [f"案{i}" for i in range(20)]}]
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": rows}})
        self.assertEqual([r["optionsCut"] for r in json.loads(out)["result"]["gates"]], [True, True, False])

    def test_many_long_questions_with_long_options_stay_under_the_bash_limit(self):
        gates = [{**self.gate(i, "pending", "長い質問😀" * 2000), "options": json.dumps(["選" * 300] * 50, ensure_ascii=False)} for i in range(120)]
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": gates}})
        self.assertEqual(code, 0)
        self.assertLess(utf8(out), FITS)
        result = json.loads(out)["result"]
        self.assertEqual(len(result["gates"]) + result["omitted"], 120)

    def test_a_resolved_gate_in_any_case_is_dropped_and_an_error_answer_keeps_its_message(self):
        code, out = run_program("GATE_JQ", {"ok": True, "result": {"gates": [self.gate(1, "RESOLVED", "q"), "x"]}})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["result"]["gates"], [])
        code, out = run_program("GATE_JQ", {"ok": False, "error": {"code": "x", "message": "m"}})
        self.assertEqual(json.loads(out)["error"]["message"], "m")


def program_of(name):
    return re.search(rf"^const {name} = '(.*?)'$", REGISTER.read_text(encoding="utf-8"), re.M).group(1)


def jq_on(program, doc):
    proc = subprocess.run(["jq", "-c", program], input=json.dumps(doc), capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


@unittest.skipIf(shutil.which("jq") is None, "jq is not installed")
class PrJq(unittest.TestCase):
    """Run the PR jq filters (PULL_JQ / RUNS_JQ / STATUS_JQ) on the shapes of REST responses."""

    SHA = "3f2a9c1e7b6d4058a1c2e3f4a5b6c7d8e9f0a1b2"

    def ok(self, name, doc):
        code, out, err = jq_on(program_of(name), doc)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_the_jq_programs_carry_no_single_quote(self):
        for name in ("PULL_JQ", "RUNS_JQ", "STATUS_JQ"):
            self.assertNotIn("'", program_of(name))

    def test_pull_keeps_state_merged_draft_and_head_sha(self):
        doc = {"state": "open", "merged": False, "draft": False, "mergeable_state": "clean", "head": {"sha": self.SHA, "ref": "x"}, "body": "長い本文" * 1000}
        self.assertEqual(self.ok("PULL_JQ", doc), {"state": "open", "merged": False, "draft": False, "sha": self.SHA})

    def test_pull_merged(self):
        self.assertEqual(self.ok("PULL_JQ", {"state": "closed", "merged": True, "draft": False, "head": {"sha": self.SHA}})["merged"], True)

    def test_runs_take_the_conclusion_or_else_the_status(self):
        doc = {"total_count": 2, "check_runs": [{"name": "posts", "status": "completed", "conclusion": "success"}, {"name": "b", "status": "in_progress", "conclusion": None}]}
        self.assertEqual(self.ok("RUNS_JQ", doc), {"checks": ["success", "in_progress"]})

    def test_runs_beyond_the_first_page_add_an_unknown(self):
        doc = {"total_count": 150, "check_runs": [{"status": "completed", "conclusion": "success"}]}
        self.assertEqual(self.ok("RUNS_JQ", doc), {"checks": ["success", ""]})

    def test_no_runs(self):
        self.assertEqual(self.ok("RUNS_JQ", {"total_count": 0, "check_runs": []}), {"checks": []})

    def test_the_combined_pending_with_no_statuses_is_no_status(self):
        # As observed: the combined status of a commit with no statuses has state pending. It must not read as running
        self.assertEqual(self.ok("STATUS_JQ", {"state": "pending", "total_count": 0, "statuses": []}), {"checks": []})

    def test_statuses_beyond_the_first_page_add_an_unknown(self):
        doc = {"state": "failure", "total_count": 40, "statuses": [{"context": f"c{i}", "state": "success"} for i in range(30)]}
        self.assertEqual(self.ok("STATUS_JQ", doc), {"checks": ["success"] * 30 + [""]})

    def test_statuses_keep_each_state(self):
        doc = {"state": "failure", "total_count": 2, "statuses": [{"context": "a", "state": "success"}, {"context": "b", "state": "failure"}]}
        self.assertEqual(self.ok("STATUS_JQ", doc), {"checks": ["success", "failure"]})


if __name__ == "__main__":
    unittest.main()
