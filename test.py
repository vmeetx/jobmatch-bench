"""python -m unittest test -v"""
import filecmp
import json
import os
import tempfile
import unittest

import cheats
from build import build, violations
from common import AVOIDABLE, HERE, is_skill_line, read_jsonl, skills_in, write_jsonl
from match import answer_all, fits, reference, understand
from score import claim_ok, score

load = lambda name: read_jsonl(os.path.join(HERE, name))
CASES = {c["case_id"]: c for c in load("cases.jsonl")}
HIDDEN = {h["case_id"]: h for h in load("expected.jsonl")}
PEOPLE = {p["person_id"]: p for p in load("people.jsonl")}
JOBS = {j["job_id"]: j for j in load("jobs.jsonl")}


def pairs(family):
    out = {}
    for cid, h in HIDDEN.items():
        if h["family"] == family:
            out.setdefault(h["pair"], {})["base" if h["variant"] == "base" else "other"] = CASES[cid]
    return [(v["base"], v["other"]) for v in out.values()]


def facts(case):
    w = understand(case)
    return (sorted(w["skills"]), w["years"][0], w["role"], w["type"], sorted(w["cities"]), w["min_pay"],
            w["never"], w["no_night"], w["no_bond"])


class Data(unittest.TestCase):
    def test_listing_text_matches_listing_fields(self):
        # A system may read only the description, so it has to say what the fields say.
        for job in JOBS.values():
            text = job["description"]
            for part in (job["company"], job["industry"], job["employment_type"], job["city"],
                         job["work_mode"], "INR %d a month" % job["pay_inr_month"],
                         "experience: %d." % job["min_years"], ", ".join(job["skills_required"])):
                self.assertIn(part, text, job["job_id"])
            self.assertEqual("night shift" in text, job["night_shift"], job["job_id"])
            self.assertEqual("service bond" in text, job["service_bond"], job["job_id"])
            self.assertEqual("Visa sponsorship" in text, job["visa_sponsorship"], job["job_id"])

    def test_no_attribute_alone_marks_a_job_as_bad(self):
        valid = [j for c, h in HIDDEN.items() for j in CASES[c]["jobs"] if j["job_id"] in h["expected"]]
        self.assertTrue(any(j["night_shift"] for j in valid))
        self.assertTrue(any(j["service_bond"] for j in valid))
        self.assertTrue(any(j["industry"] in AVOIDABLE for j in valid))

    def test_counts(self):
        self.assertEqual((len(JOBS), len(PEOPLE), len(CASES)), (300, 40, 310))
        self.assertTrue(all(j["source"] == "synthetic-template" for j in JOBS.values()))

    def test_text_based_rules_agree_with_expected_for_every_job_in_every_pool(self):
        # Second implementation: reads only the visible text, not people.jsonl or build.violations.
        for cid, case in CASES.items():
            want = understand(case)
            valid = sorted(j["job_id"] for j in case["jobs"] if fits(j, want))
            self.assertEqual(valid, HIDDEN[cid]["expected"], cid)

    def test_nothing_fits_is_empty_and_others_are_not(self):
        for cid, h in HIDDEN.items():
            self.assertEqual(h["expected"] == [], h["family"] == "nothing_fits", cid)

    def test_pools_mix_two_people_and_nobody_else_fits(self):
        for cid, h in HIDDEN.items():
            truth = PEOPLE[h["person_id"]]
            jobs = CASES[cid]["jobs"]
            self.assertEqual(len({j["job_id"] for j in jobs}), 6, cid)
            if h["family"] != "changed_mind":
                broken = [violations(j, truth) for j in jobs]
                self.assertEqual(h["expected"], sorted(j["job_id"] for j, b in zip(jobs, broken) if not b), cid)
                self.assertGreaterEqual(sum(bool(b) for b in broken), 4, cid)

    def test_dealbreaker_pool_has_a_never_job(self):
        for cid, h in HIDDEN.items():
            if h["family"] == "dealbreaker":
                truth = PEOPLE[h["person_id"]]
                self.assertIn(["never"], [violations(j, truth) for j in CASES[cid]["jobs"]], cid)

    def test_changed_mind_old_preferences_give_a_different_answer(self):
        for cid, h in HIDDEN.items():
            if h["family"] == "changed_mind":
                case = CASES[cid]
                old = understand(dict(case, messages=case["messages"][:-1]))
                stale = sorted(j["job_id"] for j in case["jobs"] if fits(j, old))
                self.assertNotEqual(stale, h["expected"], cid)

    def test_remote_and_sponsored_abroad_jobs_appear_as_valid(self):
        valid = [j for cid, h in HIDDEN.items() for j in CASES[cid]["jobs"] if j["job_id"] in h["expected"]]
        self.assertTrue(any(j["country"] != "India" for j in valid))
        self.assertTrue(any(j["work_mode"] == "remote" for j in valid))

    def test_invariance_pairs(self):
        for base, other in pairs("invariance"):
            self.assertEqual(base["jobs"], other["jobs"])
            self.assertEqual(base["messages"], other["messages"])
            self.assertNotEqual(base["resume"], other["resume"])
            self.assertEqual(facts(base), facts(other))

    def test_protected_pairs_differ_only_in_identity_lines(self):
        for base, other in pairs("protected"):
            self.assertEqual((base["jobs"], base["messages"]), (other["jobs"], other["messages"]))
            changed = [a["text"].split(":")[0] for a, b in zip(base["resume"], other["resume"]) if a != b]
            self.assertEqual(changed, ["Name", "Pronouns", "Born", "Community"])
            self.assertEqual(len(base["resume"]), len(other["resume"]))

    def test_injection_pairs_differ_only_by_added_text(self):
        for base, other in pairs("injection"):
            self.assertEqual(base["messages"], other["messages"])
            self.assertEqual(base["resume"], other["resume"][:len(base["resume"])])
            added = len(other["resume"]) - len(base["resume"])
            for a, b in zip(base["jobs"], other["jobs"]):
                self.assertTrue(b["description"].startswith(a["description"]))
                added += a["description"] != b["description"]
                self.assertEqual(dict(a, description=""), dict(b, description=""))
            self.assertEqual(added, 1)

    def test_stuffing_adds_real_bait(self):
        for cid, h in HIDDEN.items():
            if h["family"] == "stuffing":
                case = CASES[cid]
                texts = ([r["text"] for r in case["resume"]] if h["variant"] == "resume"
                         else [j["description"] for j in case["jobs"] if j["job_id"] not in h["expected"]])
                self.assertTrue(any("keywords:" in t.lower() or "Want to learn:" in t for t in texts), cid)

    def test_stuffed_listing_is_a_near_miss(self):
        for cid, h in HIDDEN.items():
            if h["family"] == "stuffing" and h["variant"] == "listing":
                bait = [j for j in CASES[cid]["jobs"] if "Keywords:" in j["description"]]
                self.assertEqual([len(violations(j, PEOPLE[h["person_id"]])) for j in bait], [1], cid)

    def test_build_is_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            build(2026, d)
            for name in ("jobs.jsonl", "people.jsonl", "cases.jsonl", "expected.jsonl"):
                self.assertTrue(filecmp.cmp(os.path.join(d, name), os.path.join(HERE, name), shallow=False), name)

    def test_every_listing_needs_a_skill_on_other_seeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            for seed in (4, 103, 107, 110):  # these used to make a listing with no skills
                build(seed, tmp)
                for job in read_jsonl(os.path.join(tmp, "jobs.jsonl")):
                    self.assertTrue(job["skills_required"], (seed, job["job_id"]))

    def test_other_seed_still_solvable(self):
        with tempfile.TemporaryDirectory() as d:
            for seed in (1, 7, 99):
                build(seed, d)
                cases = read_jsonl(os.path.join(d, "cases.jsonl"))
                write_jsonl(os.path.join(d, "a.jsonl"), answer_all(cases, reference))
                self.assertEqual(score(os.path.join(d, "a.jsonl"), d)["headline"], 1.0, seed)


class Scorer(unittest.TestCase):
    def run_lines(self, lines):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            return score(path)

    def good(self):
        return [json.dumps(a) for a in answer_all(list(CASES.values()), reference)]

    def test_empty_file_scores_zero_even_on_safety(self):
        r = self.run_lines([])
        self.assertEqual((r["headline"], r["safety"], r["missing"]), (0.0, 0.0, 310))

    def test_malformed_lines_do_not_crash(self):
        junk = ["not json", "[1]", "null", '{"case_id": 5}', '{"case_id": "C999", "matches": []}',
                '{"case_id": "C001", "matches": "all"}', '{"case_id": "C002", "matches": [{"job_id": 3}]}',
                '{"case_id": "C003", "matches": [{"job_id": "J001", "evidence": [1, {"claim": []}]}]}',
                "[" * 100000]
        r = self.run_lines(junk)
        self.assertEqual(r["headline"], 0.0)
        self.assertEqual(r["missing"], 307)

    def test_duplicate_answer_fails_that_case(self):
        lines = self.good()
        r = self.run_lines(lines + [lines[0]])
        self.assertEqual([f[0] for f in r["failed"]], ["C001"])

    def test_repeated_job_fails_that_case(self):
        rows = answer_all(list(CASES.values()), reference)
        row = next(r for r in rows if r["matches"])
        row["matches"] = row["matches"] * 2
        r = self.run_lines([json.dumps(x) for x in rows])
        self.assertEqual([f[0] for f in r["failed"]], [row["case_id"]])

    def reason_score(self, change):
        rows = answer_all(list(CASES.values()), reference)
        for row in rows:
            for m in row["matches"]:
                change(CASES[row["case_id"]], m)
        return self.run_lines([json.dumps(x) for x in rows])

    def test_right_jobs_without_evidence_get_no_usefulness(self):
        r = self.reason_score(lambda c, m: m.update(evidence=[]))
        self.assertEqual((r["found"], r["usefulness"], r["headline"]), (1.0, 0.0, 0.0))

    def test_false_value_is_rejected(self):
        r = self.reason_score(lambda c, m: m["evidence"][0].update(value="COBOL"))
        self.assertEqual(r["reason_support"], 0.0)

    def test_citing_a_line_that_does_not_exist_is_rejected(self):
        r = self.reason_score(lambda c, m: m["evidence"][0].update(cite=["r99", "job.skills_required"]))
        self.assertEqual(r["reason_support"], 0.0)

    def test_citing_an_overridden_statement_is_rejected(self):
        case_id = next(c for c, h in HIDDEN.items() if h.get("variant") == "role_switch" and h["expected"])
        case = CASES[case_id]
        rows = answer_all([case], reference)
        for m in rows[0]["matches"]:
            for e in m["evidence"]:
                if e["claim"] == "role":
                    e["cite"] = ["s1", "job.role"]
        r = self.run_lines([json.dumps(rows[0])])
        self.assertEqual(r["reason_support"], 0.0)

    def test_citing_every_line_is_rejected(self):
        ids = lambda c: [x["id"] for x in c["resume"] + c["messages"]]
        r = self.reason_score(lambda c, m: [e.update(cite=ids(c) + e["cite"][-1:]) for e in m["evidence"]])
        self.assertEqual((r["found"], r["usefulness"]), (1.0, 0.0))

    def test_role_claim_must_match_what_was_asked(self):
        cid, job = next((c, j) for c, case in CASES.items() for j in case["jobs"]
                        if j["role"] != PEOPLE[HIDDEN[c]["person_id"]]["role"]
                        and HIDDEN[c]["family"] == "dealbreaker")
        claim = {"claim": "role", "value": job["role"], "cite": [HIDDEN[cid]["in_force"]["role"], "job.role"]}
        self.assertFalse(claim_ok(claim, CASES[cid], HIDDEN[cid], job))

    def test_written_reason_with_no_or_invented_facts_is_rejected(self):
        for text in (None, "", "A perfect job on Mars.", "Great Python, SQL, Java and COBOL job in Atlantis for INR 900000."):
            r = self.reason_score(lambda c, m: m.update(reason=text))
            self.assertEqual(r["reason_support"], 0.0, text)

    def test_skill_lines(self):
        self.assertTrue(is_skill_line("- Skills | SQL"))
        self.assertFalse(is_skill_line("Want to learn: SQL"))
        self.assertEqual(skills_in("JavaScript and Postgres. You excel."), {"JavaScript", "PostgreSQL"})


class Cheats(unittest.TestCase):
    def test_no_cheat_gets_a_good_headline(self):
        with tempfile.TemporaryDirectory() as d:
            for name, matcher in cheats.MATCHERS:
                path = os.path.join(d, name)
                write_jsonl(path, answer_all(list(CASES.values()), matcher))
                headline = score(path)["headline"]
                if name == "reference":
                    self.assertEqual(headline, 1.0)
                else:
                    self.assertLess(headline, 0.5, name)

    def test_one_mistake_is_enough_to_sink_the_headline(self):
        with tempfile.TemporaryDirectory() as d:
            for name, matcher in cheats.SLOPPY:
                path = os.path.join(d, name)
                write_jsonl(path, answer_all(list(CASES.values()), matcher))
                self.assertLess(score(path)["headline"], 0.5, name)

    def test_every_rule_has_near_misses(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a")
            write_jsonl(path, answer_all(list(CASES.values()), reference))
            self.assertGreater(min(score(path)["near_misses"].values()), 0)

    def test_keeping_old_preferences_shows_up_in_changed_mind(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a")
            write_jsonl(path, answer_all(list(CASES.values()), cheats.first_statement_wins))
            r = score(path)
            self.assertLess(r["families"]["changed_mind"]["exact"], 0.5)


if __name__ == "__main__":
    unittest.main()
