"""Shared vocabulary and file helpers. No matching logic and no answers here."""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))

ROLES = {
    "backend": ["Python", "Java", "Django", "FastAPI", "SQL", "PostgreSQL", "Node.js", "Docker"],
    "frontend": ["JavaScript", "TypeScript", "React", "HTML", "CSS", "Git", "Node.js"],
    "data analyst": ["SQL", "Excel", "Python", "Pandas", "PostgreSQL", "Git"],
    "machine learning": ["Python", "PyTorch", "Pandas", "SQL", "Linux", "Docker"],
    "DevOps": ["Linux", "Docker", "Kubernetes", "AWS", "Terraform", "Git", "Python"],
    "mobile": ["Kotlin", "Swift", "Flutter", "Java", "Git", "SQL"],
    "QA": ["Selenium", "Python", "Java", "SQL", "Git", "JavaScript"],
}
ALIASES = {"JavaScript": ["JS"], "PostgreSQL": ["Postgres"], "Kubernetes": ["K8s"],
           "Node.js": ["NodeJS"]}
SKILLS = sorted({s for v in ROLES.values() for s in v})
INDIA = ["Bengaluru", "Hyderabad", "Pune", "Chennai", "Mumbai", "Delhi", "Kolkata", "Jaipur"]
ABROAD = {"Singapore": "Singapore", "Dubai": "UAE"}
INDUSTRIES = ["gambling", "tobacco", "defence", "crypto lending", "advertising",
              "fintech", "health", "education", "logistics", "ecommerce"]
AVOIDABLE = INDUSTRIES[:5]


def skills_in(text):
    """Skills named in a piece of text (whole words, case sensitive)."""
    found = set()
    for skill in SKILLS:
        for name in [skill] + ALIASES.get(skill, []):
            if re.search(r"(?<![\w+#.])" + re.escape(name) + r"(?![\w+#])", text):
                found.add(skill)
    return found


def is_skill_line(text):
    """Only 'Skills' and 'Project' lines count as evidence of a skill."""
    return bool(re.match(r"\W*(skills|project)\b", text, re.I))


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
