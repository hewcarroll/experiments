#!/usr/bin/env python3
"""Draw a seeded GSM8K test sample and write chat tasks.

Source: openai/grade-school-math test.jsonl (1,319 problems).
Usage: prepare_gsm8k.py TEST.jsonl OUT.jsonl --n 150 --seed 20261205
"""
import argparse
import json
import random

PROMPT = ("Solve this math word problem. Show your working briefly, then give the final answer "
          "on its own last line in the form \"#### <number>\".\n\n{q}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("test")
    ap.add_argument("out")
    ap.add_argument("--n", type=int, default=150)
    ap.add_argument("--seed", type=int, default=20261205)
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.test)]
    pick = sorted(random.Random(a.seed).sample(range(len(rows)), a.n))
    with open(a.out, "w") as out:
        for i in pick:
            r = rows[i]
            gold = r["answer"].split("####")[-1].strip().replace(",", "")
            out.write(json.dumps({"id": f"gsm8k_{i}", "messages": [
                {"role": "user", "content": PROMPT.format(q=r["question"])}], "gold": gold}) + "\n")
    print(f"wrote {a.n} tasks")


if __name__ == "__main__":
    main()
