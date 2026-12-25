"""Small eval set for the LLM tasks, to compare cheap models before trusting them.

    cd back-end
    python -m evals.run                                  # all tasks, model from .env
    python -m evals.run --only replies --price-in 0.10 --price-out 0.40
    LLM_MODEL=gemini-2.5-flash-lite python -m evals.run  # try another model

It measures, per task: accuracy against hand labels, how often the model's
answer was unusable (invalid JSON or schema even after one repair), latency,
tokens and an estimated cost (pass the model's $/1M token prices).

Data (evals/data/, all fictional people and companies):
  replies.jsonl   30 reply emails labelled with one of 8 categories
  snippets.jsonl  40 search results for two ICPs, labelled relevant or not
  websites.jsonl  10 website texts with keywords the brief should mention

A full run makes about 46 model calls (10 briefs, 30 replies, ~6 judge
batches, plus any repair retries): cents on the cheap models in docs/11.
Results are also written to evals/results/<timestamp>.json.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

try:
    from dotenv import load_dotenv
    load_dotenv(HERE.parent / ".env")
except ImportError:
    pass

from app.services.llm_client import llm_settings, usage_totals, reset_usage  # noqa: E402


def _load_jsonl(name):
    with open(HERE / "data" / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def eval_replies():
    from app.services.reply_classifier import classify_reply
    rows = _load_jsonl("replies.jsonl")
    original = "Hi, we help teams like yours with event photography and video. Open to a quick chat?"
    correct, unusable, misses = 0, 0, []
    for r in rows:
        out = classify_reply(original, r["reply"])
        if out["category"] == "error":
            unusable += 1
        elif out["category"] == r["label"]:
            correct += 1
        else:
            misses.append({"reply": r["reply"], "expected": r["label"], "got": out["category"]})
    return {"n": len(rows), "accuracy": correct / len(rows), "unusable": unusable, "misses": misses}


def eval_leads():
    from app.services.lead_judge import judge_candidates
    icps = json.loads((HERE / "data" / "icps.json").read_text(encoding="utf-8"))
    rows = _load_jsonl("snippets.jsonl")
    tp = fp = fn = tn = unusable = with_evidence = 0
    misses = []
    for icp, brief in icps.items():
        group = [r for r in rows if r["icp"] == icp]
        cands = [{"title": r["title"], "snippet": r["snippet"], "url": f"https://example.com/{icp}/{i}"}
                 for i, r in enumerate(group)]
        verdicts = judge_candidates(brief, cands)
        for r, v in zip(group, verdicts):
            if v is None:
                unusable += 1
                continue
            said = bool(v["relevant"]) and v["intent_score"] >= 50
            if said and r["relevant"]:
                tp += 1
                with_evidence += bool(v["evidence"])
            elif said:
                fp += 1
            elif r["relevant"]:
                fn += 1
            else:
                tn += 1
            if said != r["relevant"]:
                misses.append({"icp": icp, "title": r["title"], "expected": r["relevant"], "got": said,
                               "score": v["intent_score"], "reason": v["reason"]})
    judged = tp + fp + fn + tn
    return {
        "n": len(rows),
        "accuracy": (tp + tn) / judged if judged else 0.0,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "evidence_rate": with_evidence / tp if tp else 0.0,
        "unusable": unusable,
        "misses": misses,
    }


def eval_briefs():
    from app.services.company_analyzer import analyze_company_brief
    from app.services.llm import LLMOutputError
    from app.services.llm_client import LLMHTTPError
    rows = _load_jsonl("websites.jsonl")
    ok, unusable, misses = 0, 0, []
    for r in rows:
        try:
            b = analyze_company_brief(r["text"], website=f"https://{r['name'].lower().replace(' ', '')}.example.com")
        except (LLMOutputError, LLMHTTPError) as e:
            unusable += 1
            misses.append({"site": r["name"], "error": str(e)[:120]})
            continue
        text = json.dumps({k: b.get(k) for k in ("services", "icp_summary")}).lower()
        has_kw = any(k in text for k in r["expect_keywords"])
        good = has_kw and len(b.get("search_queries") or []) >= 3 and b.get("_validation_passed")
        ok += bool(good)
        if not good:
            misses.append({"site": r["name"], "keyword_found": has_kw,
                           "queries": len(b.get("search_queries") or []), "validation": b.get("_validation_reason")})
    return {"n": len(rows), "accuracy": ok / len(rows), "unusable": unusable, "misses": misses}


TASKS = {"replies": eval_replies, "leads": eval_leads, "briefs": eval_briefs}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default=",".join(TASKS), help="comma-separated: " + ", ".join(TASKS))
    ap.add_argument("--price-in", type=float, default=float(os.getenv("EVAL_PRICE_IN", "0")),
                    help="$ per 1M input tokens (for the cost estimate)")
    ap.add_argument("--price-out", type=float, default=float(os.getenv("EVAL_PRICE_OUT", "0")),
                    help="$ per 1M output tokens")
    args = ap.parse_args()

    dry = os.getenv("LLM_DRY_RUN", "0").lower() in ("1", "true", "yes", "on")
    model = "dry-run fixtures" if dry else f"{llm_settings()['provider']}:{llm_settings()['model']}"
    print(f"Model: {model}\n")

    report = {"model": model, "tasks": {}}
    for name in [t.strip() for t in args.only.split(",") if t.strip()]:
        reset_usage()
        t0 = time.time()
        res = TASKS[name]()
        res["seconds"] = round(time.time() - t0, 1)
        u = usage_totals()
        res["calls"] = sum(v["calls"] for v in u.values())
        res["input_tokens"] = sum(v["input_tokens"] for v in u.values())
        res["output_tokens"] = sum(v["output_tokens"] for v in u.values())
        res["cost_usd"] = round(res["input_tokens"] / 1e6 * args.price_in + res["output_tokens"] / 1e6 * args.price_out, 4)
        report["tasks"][name] = res

        extra = ""
        if name == "leads":
            extra = f"  precision {res['precision']:.0%}  recall {res['recall']:.0%}  evidence {res['evidence_rate']:.0%}"
        print(f"{name:8} accuracy {res['accuracy']:.0%}{extra}  unusable {res['unusable']}/{res['n']}  "
              f"{res['seconds']}s  {res['calls']} calls  {res['input_tokens']}+{res['output_tokens']} tok  "
              f"${res['cost_usd']}")
        for m in res["misses"][:8]:
            print("    miss:", json.dumps(m, ensure_ascii=False)[:200])

    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved {out.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
