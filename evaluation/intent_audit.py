"""Offline diagnostic for explicit single-drill requests. Does not contact a model."""
from collections import Counter
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gateway.academy import people, recommend
from gateway.nearby import locations

roster = people(locations())
for minutes in (15,45,90):
    for phrase, expected in (("今天只练高远球","高远球深度"), ("今天只练接杀回位","接杀回位")):
        cnt = Counter(total=0, first=0, only=0)
        for p in roster:
            plan = recommend(phrase, p, minutes=minutes, solo=True)
            titles = [s["title"] for s in plan["steps"][1:-1]]
            cnt["total"] += 1
            cnt["first"] += titles[0] == expected
            cnt["only"] += all(t == expected for t in titles)
        print(minutes, phrase, dict(cnt))
