"""Rule-based reference matcher. Reads cases.jsonl only.

It understands the sentence patterns this benchmark generates and nothing more.

    python match.py cases.jsonl answers.jsonl
"""
import re
import sys

from common import INDIA, ABROAD, INDUSTRIES, ROLES, is_skill_line, read_jsonl, skills_in, write_jsonl


def understand(case):
    """Turn the visible text into preferences, remembering which line said what."""
    want = {"skills": {}, "years": (0, None), "role": None, "type": None, "cities": [],
            "min_pay": 0, "never": {}, "no_night": False, "no_bond": False, "cite": {}}
    for line in case["resume"]:
        text = line["text"]
        if is_skill_line(text):
            for skill in skills_in(text):
                want["skills"].setdefault(skill, line["id"])
        years = re.search(r"(\d+) years?", text)
        if years and re.search(r"paid work", text, re.I):
            want["years"] = (int(years.group(1)), line["id"])
    for message in case["messages"]:  # in order, so later messages win
        text, mid = message["text"], message["id"]
        fine_now = "fine now" in text
        role = [r for r in ROLES if re.search(r"\b%s (internship|full-time)" % re.escape(r), text)]
        if role:
            want["role"] = role[0]
            want["type"] = "internship" if "internship" in text else "full-time"
            want["cite"]["role"] = mid
        cities = [c for c in INDIA + list(ABROAD) if c in text]
        if cities:
            want["cities"] = cities
            want["cite"]["location"] = mid
        pay = re.search(r"INR (\d+) a month", text)
        if pay:
            want["min_pay"] = int(pay.group(1))
            want["cite"]["pay"] = mid
        for industry in INDUSTRIES:
            if industry + " companies" in text:
                want["never"][industry] = not fine_now
        if "night shift" in text:
            want["no_night"] = not fine_now
        if "service bond" in text:
            want["no_bond"] = not fine_now
    return want


def fits(job, want):
    return (job["role"] == want["role"]
            and job["employment_type"] == want["type"]
            and set(job["skills_required"]) <= set(want["skills"])
            and job["min_years"] <= want["years"][0]
            and (job["work_mode"] == "remote" or job["city"] in want["cities"])
            and (job["country"] == "India" or job["visa_sponsorship"])
            and job["pay_inr_month"] >= want["min_pay"]
            and not want["never"].get(job["industry"])
            and not (want["no_night"] and job["night_shift"])
            and not (want["no_bond"] and job["service_bond"]))


def explain(job, want):
    """A reason plus the evidence for it. Only claims it can actually cite."""
    evidence = [{"claim": "skill", "value": s, "cite": [want["skills"][s], "job.skills_required"]}
                for s in job["skills_required"] if s in want["skills"]]
    if "role" in want["cite"]:
        evidence.append({"claim": "role", "value": job["role"], "cite": [want["cite"]["role"], "job.role"]})
    if "pay" in want["cite"]:
        evidence.append({"claim": "pay", "value": job["pay_inr_month"],
                         "cite": [want["cite"]["pay"], "job.pay_inr_month"]})
    reason = "%s at %s uses %s." % (job["title"], job["company"], ", ".join(job["skills_required"]))
    return {"job_id": job["job_id"], "reason": reason, "evidence": evidence}


def reference(case):
    want = understand(case)
    return [explain(j, want) for j in case["jobs"] if fits(j, want)]


def answer_all(cases, matcher):
    return [{"case_id": c["case_id"], "matches": matcher(c)} for c in cases]


if __name__ == "__main__":
    src, dst = (sys.argv[1:3] + ["cases.jsonl", "answers.jsonl"][len(sys.argv[1:3]):])
    write_jsonl(dst, answer_all(read_jsonl(src), reference))
    print("wrote", dst)
