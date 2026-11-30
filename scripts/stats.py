#!/usr/bin/env python3
"""Refresh the GitHub numbers in profile.json, then run build.py yourself.

Needs the GitHub CLI (`gh auth login`). Your own token sees your private repos,
so the language shares include them. Run from the repo root:
    python3 scripts/stats.py && python3 scripts/build.py
"""
import collections
import datetime
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_LANGS = {"Jupyter Notebook"}  # notebooks store outputs, so their bytes are not code


def gql(query):
    out = subprocess.run(["gh", "api", "graphql", "-f", f"query={query}"],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)["data"]


def main():
    P = json.loads((ROOT / "profile.json").read_text())
    login = gql("{ viewer { login createdAt } }")["viewer"]
    user, start = login["login"], int(login["createdAt"][:4])
    now = datetime.date.today().year
    years = []
    for y in range(start, now + 1):
        q = (f'{{ user(login:"{user}") {{ contributionsCollection(from:"{y}-01-01T00:00:00Z", '
             f'to:"{y}-12-31T23:59:59Z") {{ contributionCalendar {{ totalContributions }} }} }} }}')
        years.append([y, gql(q)["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]])
    q = (f'{{ user(login:"{user}") {{ public: repositories(privacy:PUBLIC, ownerAffiliations:OWNER) {{ totalCount }} '
         f'all: repositories(first:100, ownerAffiliations:OWNER) {{ nodes {{ languages(first:10) '
         f'{{ edges {{ size node {{ name }} }} }} }} }} }} }}')
    d = gql(q)["user"]
    sizes = collections.Counter()
    for n in d["all"]["nodes"]:
        for e in n["languages"]["edges"]:
            if e["node"]["name"] not in SKIP_LANGS:
                sizes[e["node"]["name"]] += e["size"]
    total = sum(sizes.values()) or 1
    T = P["telemetry"]
    T["languages"] = [[k, round(100 * v / total)] for k, v in sizes.most_common(6)]
    T["years"] = years
    T["years_note"] = f"{now} to date · " + T["years_note"].split(" · ", 1)[-1]
    totals = dict((label, num) for num, label in T["totals"])
    totals["public repositories"] = str(d["public"]["totalCount"])
    totals["GitHub contributions"] = f"{sum(v for _, v in years):,}"
    T["totals"] = [[num, label] for label, num in totals.items()]
    (ROOT / "profile.json").write_text(json.dumps(P, ensure_ascii=False, indent=2) + "\n")
    print("languages", T["languages"])
    print("years", years)
    print("totals", T["totals"])


if __name__ == "__main__":
    main()
