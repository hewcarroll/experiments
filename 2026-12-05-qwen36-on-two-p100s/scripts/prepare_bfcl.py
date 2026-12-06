#!/usr/bin/env python3
"""Build a fixed BFCL v4 sample for an OpenAI-compatible llama-server.

Reads the BFCL v4 question files (pinned gorilla commit), draws a seeded sample per
category, and converts each function list to OpenAI tools the same way BFCL's own
OpenAI function-calling handler does:
  - append " Note that the provided function is in Python 3 syntax." to every
    function description (bfcl_eval/utils.py _func_doc_language_specific_pre_processing)
  - replace "." with "_" in function names (bfcl_eval/model_handler/utils.py convert_to_tool)
  - map BFCL types to OpenAPI types (GORILLA_TO_OPENAPI) and tag floats
    (_cast_to_openai_type)
No system prompt is added (BFCL's FC handlers send none).

Usage: prepare_bfcl.py DATA_DIR OUT.jsonl --per-category N --seed S
"""
import argparse
import copy
import json
import random
import re
from pathlib import Path

CATEGORIES = ["simple_python", "multiple", "parallel", "parallel_multiple", "irrelevance"]

GORILLA_TO_OPENAPI = {
    "integer": "integer", "number": "number", "float": "number", "string": "string",
    "boolean": "boolean", "bool": "boolean", "array": "array", "list": "array",
    "dict": "object", "object": "object", "tuple": "array", "any": "string",
    "byte": "integer", "short": "integer", "long": "integer", "double": "number",
    "char": "string", "ArrayList": "array", "Array": "array", "HashMap": "object",
    "Hashtable": "object", "Queue": "array", "Stack": "array", "Any": "string",
    "String": "string", "Bigint": "integer",
}
HINT = " Note that the provided function is in Python 3 syntax."


def cast_types(properties):
    """Port of bfcl_eval.model_handler.utils._cast_to_openai_type (GORILLA_TO_OPENAPI branch)."""
    m = GORILLA_TO_OPENAPI
    for key, value in properties.items():
        if "type" not in value:
            properties[key]["type"] = "string"
        else:
            var_type = value["type"]
            if var_type == "float":
                properties[key]["format"] = "float"
                properties[key]["description"] += " This is a float type value."
            properties[key]["type"] = m.get(var_type, "string")
        if properties[key]["type"] in ("array", "object"):
            if "properties" in properties[key]:
                properties[key]["properties"] = cast_types(properties[key]["properties"])
            elif "items" in properties[key]:
                properties[key]["items"]["type"] = m[properties[key]["items"]["type"]]
                it = properties[key]["items"]
                if it["type"] == "array" and "items" in it:
                    it["items"]["type"] = m[it["items"]["type"]]
                elif it["type"] == "object" and "properties" in it:
                    it["properties"] = cast_types(it["properties"])
    return properties


def to_tools(functions):
    tools = []
    for item in copy.deepcopy(functions):
        item["description"] = item["description"] + HINT
        item["name"] = re.sub(r"\.", "_", item["name"])
        item["parameters"]["type"] = "object"
        item["parameters"]["properties"] = cast_types(item["parameters"]["properties"])
        tools.append({"type": "function", "function": item})
    return tools


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("out")
    ap.add_argument("--per-category", type=int, default=80)
    ap.add_argument("--seed", type=int, default=20261205)
    a = ap.parse_args()
    d = Path(a.data_dir)
    rng = random.Random(a.seed)
    n = 0
    with open(a.out, "w") as out:
        for cat in CATEGORIES:
            rows = [json.loads(l) for l in open(d / f"BFCL_v4_{cat}.json")]
            pick = sorted(rng.sample(range(len(rows)), min(a.per_category, len(rows))))
            for i in pick:
                r = rows[i]
                assert len(r["question"]) == 1, r["id"]  # single-turn categories only
                fn = copy.deepcopy(r["function"])
                for f in fn:  # the checker sees the same hinted descriptions BFCL's loader makes
                    f["description"] = f["description"] + HINT
                out.write(json.dumps({
                    "id": r["id"], "category": cat,
                    "messages": r["question"][0],
                    "tools": to_tools(r["function"]),
                    "function": fn,
                }) + "\n")
                n += 1
    print(f"wrote {n} tasks to {a.out}")


if __name__ == "__main__":
    main()
