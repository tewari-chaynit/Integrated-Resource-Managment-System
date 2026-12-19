"""Summarize anonymous IRMS task observations and SUS responses from CSV."""
import argparse
import csv
from statistics import mean
from pathlib import Path


def sus_score(answers):
    if len(answers) != 10 or any(not 1 <= value <= 5 for value in answers):
        raise ValueError("SUS requires ten responses between 1 and 5")
    return 2.5 * sum(value - 1 if i % 2 == 0 else 5 - value
                     for i, value in enumerate(answers))


def summarize(path):
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig", newline="")))
    if not rows:
        return "No participant observations have been entered."
    scores, before, after, completed, roles = [], [], [], [], {}
    codes = set()
    for row in rows:
        code = row["participant_code"].strip()
        if not code or code in codes:
            raise ValueError("Participant codes must be present and unique")
        codes.add(code)
        role = row["role"].strip()
        if role not in {"student", "faculty", "staff"}:
            raise ValueError(f"{code}: role must be student, faculty or staff")
        roles[role] = roles.get(role, 0) + 1
        flag = row["completed"].strip().lower()
        if flag not in {"yes", "no"}:
            raise ValueError(f"{code}: completed must be yes or no")
        completed.append(flag == "yes")
        for field, values in (("before_seconds", before), ("irms_seconds", after)):
            if row[field].strip():
                value = float(row[field])
                if value <= 0:
                    raise ValueError(f"{code}: times must be positive")
                values.append(value)
        answers = [row[f"q{i}"].strip() for i in range(1, 11)]
        if any(answers):
            if not all(answers):
                raise ValueError(f"{code}: complete all ten SUS responses or leave all blank")
            scores.append(sus_score([int(value) for value in answers]))
    lines = ["IRMS PBL user study", f"Participants: {len(rows)}",
             "Roles: " + ", ".join(f"{role} {count}" for role, count in sorted(roles.items())),
             f"Task completion: {sum(completed)}/{len(completed)}"]
    for label, values in (("Before time (seconds)", before), ("IRMS time (seconds)", after),
                          ("SUS score (0–100)", scores)):
        lines.append(f"{label}: {mean(values):.2f} (n={len(values)})" if values else f"{label}: no data")
    lines.append("Interpret timing comparisons with the same tasks and matched participants.")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    print(summarize(args.csv))
