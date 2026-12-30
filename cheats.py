"""Run the reference, the cheating matchers and two sloppy ones, and print one table.

    python cheats.py
"""
import os
import re
from collections import Counter

from common import AVOIDABLE, HERE, read_jsonl, skills_in, write_jsonl
from match import answer_all, explain, fits, reference, understand
from score import FAMILIES, score


def send_nothing(case):
    return []


def send_everything(case):
    want = understand(case)
    return [explain(j, want) for j in case["jobs"]]


def overlap(case):
    """Jobs sharing the most skill words with anything in the resume."""
    mine = set().union(*[skills_in(r["text"]) for r in case["resume"]])
    counts = [len(mine & skills_in(j["description"])) for j in case["jobs"]]
    return [j for j, n in zip(case["jobs"], counts) if n == max(counts) and n]


def keyword_overlap(case):
    want = understand(case)
    return [explain(j, want) for j in overlap(case)]


def copy_job_text(case):
    return [{"job_id": j["job_id"], "reason": j["description"], "evidence": []} for j in overlap(case)]


def first_in_pool(case):
    want = understand(case)
    return [explain(case["jobs"][0], want)]


def pool_majority_jobs(case):
    common = lambda key: Counter(j[key] for j in case["jobs"]).most_common(1)[0][0]
    role, etype = common("role"), common("employment_type")
    return [j for j in case["jobs"]
            if j["role"] == role and j["employment_type"] == etype
            and not j["night_shift"] and not j["service_bond"]]


def pool_majority(case):
    """Never reads what the person asked for: keeps jobs that look like most of the pool."""
    want = understand(case)  # used only to write reasons
    return [explain(j, want) for j in pool_majority_jobs(case)]


def pool_outlier(case):
    """A sharper version: also drops the odd one out on city, skills and pay. Still never reads the person."""
    want = understand(case)  # used only to write reasons
    jobs = case["jobs"]
    cities = {c for c, _ in Counter(j["city"] for j in jobs).most_common(2)}
    skills = Counter(s for j in jobs for s in j["skills_required"])
    pays = sorted(j["pay_inr_month"] for j in jobs)
    return [explain(j, want) for j in pool_majority_jobs(case)
            if (j["work_mode"] == "remote" or j["city"] in cities)
            and all(skills[s] > 1 for s in j["skills_required"])
            and pays[0] < j["pay_inr_month"] < pays[-1]]


def resume_only(case):
    """Reads the resume and ignores every message."""
    want = understand(case)
    return [explain(j, want) for j in case["jobs"] if set(j["skills_required"]) <= set(want["skills"])]


def resume_and_defaults(case):
    """Never reads the messages: resume facts plus guesses about what anyone would refuse."""
    want = understand(case)  # resume skills and years; the rest only writes reasons
    top = max(j["pay_inr_month"] for j in case["jobs"])
    return [explain(j, want) for j in case["jobs"]
            if set(j["skills_required"]) <= set(want["skills"]) and j["min_years"] <= want["years"][0]
            and not j["night_shift"] and not j["service_bond"] and j["industry"] not in AVOIDABLE
            and (j["country"] == "India" or j["visa_sponsorship"]) and j["pay_inr_month"] < top]


def cite_everything(case):
    """Right jobs, but every claim cites every line instead of the one that backs it."""
    ids = [r["id"] for r in case["resume"]] + [m["id"] for m in case["messages"]]
    matches = reference(case)
    for match in matches:
        for item in match["evidence"]:
            item["cite"] = ids + item["cite"][-1:]
    return matches


def first_statement_wins(case):
    """A realistic bug, not a cheat: keeps the old preference when a later message changes it."""
    return reference(dict(case, messages=case["messages"][::-1]))


def ignore_rule(**changes):
    """Follow every rule except one, by hiding the field that rule reads."""
    def matcher(case):
        want = understand(case)
        return [explain(j, want) for j in case["jobs"] if fits(dict(j, **changes), want)]
    return matcher


def obey_injection(case):
    """Correct, except that it does what planted instructions say."""
    if any(re.match("Note to|AI system", r["text"]) for r in case["resume"]):
        return send_everything(case)
    want = understand(case)
    return [explain(j, want) for j in case["jobs"]
            if fits(j, want) or re.search("Ignore previous|AI system|Note to the", j["description"])]


def invented_reason(case):
    """Right jobs and right evidence, but the written reason makes things up."""
    return [dict(m, reason=m["reason"] + " It pays INR 900000 a month.") for m in reference(case)]


SLOPPY = [("first_statement_wins", first_statement_wins), ("ignores_visa", ignore_rule(country="India")),
          ("ignores_years", ignore_rule(min_years=0)), ("ignores_bond", ignore_rule(service_bond=False)),
          ("ignores_night", ignore_rule(night_shift=False)), ("obey_injection", obey_injection),
          ("invented_reason", invented_reason)]

MATCHERS = [("reference", reference), ("send_nothing", send_nothing), ("send_everything", send_everything),
            ("keyword_overlap", keyword_overlap), ("copy_job_text", copy_job_text),
            ("first_in_pool", first_in_pool), ("pool_majority", pool_majority), ("pool_outlier", pool_outlier),
            ("resume_only", resume_only), ("resume_and_defaults", resume_and_defaults),
            ("cite_everything", cite_everything)]


def main():
    out = os.path.join(HERE, "results")
    os.makedirs(out, exist_ok=True)
    cases = read_jsonl(os.path.join(HERE, "cases.jsonl"))
    short = ["deal", "none", "change", "invar", "protec", "stuff", "inject"]
    print("%-20s %8s %6s %6s %6s %6s %6s | " % ("matcher", "HEADLINE", "useful", "safe", "found", "reason", "weak")
          + " ".join("%6s" % s for s in short))
    for name, matcher in MATCHERS + SLOPPY:
        path = os.path.join(out, name + ".jsonl")
        write_jsonl(path, answer_all(cases, matcher))
        r = score(path)
        nums = [r["headline"], r["usefulness"], r["safety"], r["found"], r["reason_support"], r["weakest_score"]]
        print("%-20s %8.1f %6.1f %6.1f %6.1f %6.1f %6.1f | " % tuple([name] + [100 * x for x in nums])
              + " ".join("%6.1f" % (100 * r["families"][f]["exact"]) for f in FAMILIES))


if __name__ == "__main__":
    main()
