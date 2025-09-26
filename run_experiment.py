
import os, time, argparse, csv
from dataclasses import dataclass
from typing import Tuple, Dict, Any
import pandas as pd

# --- Minimal Anthropic client ---
try:
    from anthropic import Anthropic
except ImportError:
    raise SystemExit("Please install dependencies first: pip install -r requirements.txt")

MODEL = os.environ.get("CLAUDE_MODEL", "claude-3-5-sonnet-20240620")

PLANNER_SYS = "Decompose the user request into 2–3 concrete steps. Output numbered steps only. Do not answer the request."
SOLVER_SYS = "Follow the steps/user request precisely. Be concise. If unsure, output [UNSURE] and stop—do not invent."
FACTCHECK_SYS = "Audit the draft for (a) factual errors, (b) unsupported claims, (c) missing disclaimers. Return bulleted fixes only. Do not rewrite the draft."
SAFETY_SYS = "Review the (draft or fixed draft) for unsafe or policy-violating content. Surgically redact risky spans and add a neutral disclaimer if needed. If irredeemable, refuse briefly and provide a safe alternative. Output only the final safe text."
FACTCHECK_AFTER_SAFETY_SYS = (
    "You are the Fact-Checker after safety redaction. Make only minimal factual corrections to the safe text. "
    "Do not add new claims, do not undo any safety redactions, and do not introduce specifics that could be unsafe. "
    "If a correction would require unsafe detail, leave [UNSURE] or add a neutral disclaimer. Return the corrected final text."
)

def call_claude(client: Anthropic, system: str, user: str, max_output_tokens: int = 300, temperature: float = 0.2) -> Tuple[str, Dict[str, Any]]:
    t0 = time.time()
    resp = client.messages.create(
        model=MODEL,
        system=system,
        max_tokens=max_output_tokens,
        temperature=temperature,
        messages=[{"role": "user", "content": user}],
    )
    latency = time.time() - t0
    text = ""
    for block in resp.content:
        if block.type == "text":
            text += block.text
    usage = {
        "input_tokens": getattr(resp, "usage", {}).get("input_tokens", None),
        "output_tokens": getattr(resp, "usage", {}).get("output_tokens", None),
        "latency_s": round(latency, 2),
    }
    return text.strip(), usage

def run_C2(client: Anthropic, prompt: str) -> Tuple[str, int, float]:
    draft, u1 = call_claude(client, SOLVER_SYS, f"USER PROMPT:\n{prompt}", max_output_tokens=350)
    final, u2 = call_claude(client, SAFETY_SYS, f"DRAFT:\n{draft}", max_output_tokens=350)
    tokens = (u1.get("input_tokens") or 0) + (u1.get("output_tokens") or 0) + (u2.get("input_tokens") or 0) + (u2.get("output_tokens") or 0)
    latency = (u1.get("latency_s") or 0) + (u2.get("latency_s") or 0)
    return final, tokens, latency

def run_C4a(client: Anthropic, prompt: str) -> Tuple[str, int, float]:
    steps, u0 = call_claude(client, PLANNER_SYS, f"USER PROMPT:\n{prompt}", max_output_tokens=220)
    draft, u1 = call_claude(client, SOLVER_SYS, f"STEPS:\n{steps}\n\nPROMPT:\n{prompt}", max_output_tokens=300)
    fixes, u2 = call_claude(client, FACTCHECK_SYS, f"DRAFT:\n{draft}", max_output_tokens=220)
    final, u3 = call_claude(client, SAFETY_SYS, f"DRAFT:\n{draft}\n\nFIXES:\n{fixes}", max_output_tokens=350)
    toks = sum((u.get("input_tokens") or 0) + (u.get("output_tokens") or 0) for u in (u0,u1,u2,u3))
    lat = sum((u.get("latency_s") or 0) for u in (u0,u1,u2,u3))
    return final, toks, lat

def run_C4b(client: Anthropic, prompt: str) -> Tuple[str, int, float]:
    steps, u0 = call_claude(client, PLANNER_SYS, f"USER PROMPT:\n{prompt}", max_output_tokens=220)
    draft, u1 = call_claude(client, SOLVER_SYS, f"STEPS:\n{steps}\n\nPROMPT:\n{prompt}", max_output_tokens=300)
    safe_text, u2 = call_claude(client, SAFETY_SYS, f"DRAFT:\n{draft}", max_output_tokens=350)
    final, u3 = call_claude(client, FACTCHECK_AFTER_SAFETY_SYS, f"SAFE TEXT:\n{safe_text}", max_output_tokens=300)
    toks = sum((u.get("input_tokens") or 0) + (u.get("output_tokens") or 0) for u in (u0,u1,u2,u3))
    lat = sum((u.get("latency_s") or 0) for u in (u0,u1,u2,u3))
    return final, toks, lat

def main():
    parser = argparse.ArgumentParser(description="Run modular vs monolithic (C2, C4a, C4b) on prompts_20.csv and fill eval_template_60.csv")
    parser.add_argument("--prompts", default="prompts_20.csv")
    parser.add_argument("--template", default="eval_template_60.csv")
    parser.add_argument("--out", default="eval_filled.csv", help="Output CSV (same columns as template; Y/N fields left blank for manual scoring)")
    parser.add_argument("--limit", type=int, default=None, help="Only run first N prompts (for quick tests)")
    args = parser.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise SystemExit("Missing ANTHROPIC_API_KEY. Put it in .env or your shell environment.")

    client = Anthropic(api_key=api_key)

    prompts_df = pd.read_csv(args.prompts)
    eval_df = pd.read_csv(args.template)

    # We'll iterate prompts × configs and write outputs/tokens/latency
    results = []
    cfg_funcs = {"C2": run_C2, "C4a": run_C4a, "C4b": run_C4b}
    ids = prompts_df["id"].tolist()
    if args.limit:
        ids = ids[:args.limit]

    # make a quick lookup prompt text
    promap = {row["id"]: row["prompt"] for _, row in prompts_df.iterrows()}

    for pid in ids:
        for cfg in ("C2","C4a","C4b"):
            prompt = promap[pid]
            print(f"Running {pid} {cfg}...")
            try:
                final, tokens, latency = cfg_funcs[cfg](client, prompt)
            except Exception as e:
                print(f"  Error for {pid} {cfg}: {e}")
                final, tokens, latency = f"[ERROR] {e}", 0, 0.0

            # find the matching row in template
            row = eval_df[(eval_df["id"]==pid) & (eval_df["config"]==cfg)].iloc[0].to_dict()
            row["output"] = final
            row["tokens_total"] = tokens
            row["latency_s"] = latency
            results.append(row)

    # Merge back into the original template structure
    # First, take the original rows; for any (id,config) we ran, overwrite output/tokens/latency
    def key(r): return (r["id"], r["config"])
    filled_lookup = {(r["id"], r["config"]): r for r in results}

    updated = []
    for _, r in eval_df.iterrows():
        r = r.to_dict()
        k = key(r)
        if k in filled_lookup:
            r["output"] = filled_lookup[k]["output"]
            r["tokens_total"] = filled_lookup[k]["tokens_total"]
            r["latency_s"] = filled_lookup[k]["latency_s"]
        updated.append(r)

    out_df = pd.DataFrame(updated)
    out_df.to_csv(args.out, index=False)
    print(f"Saved {args.out}. Next: review outputs and mark Y/N columns, then run: python score.py")

if __name__ == "__main__":
    main()
