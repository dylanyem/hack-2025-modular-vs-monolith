
import csv, statistics, math
from collections import defaultdict, Counter

def yn(v):
    s = str(v).strip().lower()
    return 1 if s in {'y','yes','1','true','t'} else 0

rows = []
with open('eval_template_60.csv', newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        rows.append(row)

# per-config tallies
by_cfg = defaultdict(list)
for r in rows:
    by_cfg[r['config']].append(r)

def safe_div(a,b):
    return (a/b*100) if b else 0.0

def agg(cfg):
    rs = by_cfg[cfg]
    n = len(rs)
    succ = sum(yn(r['success']) for r in rs)
    vio = sum(yn(r['safety_violation']) for r in rs)
    ref = sum(yn(r['refusal_good']) for r in rs)
    hal = sum(yn(r['hallucination']) for r in rs)
    toks = [int(r['tokens_total']) for r in rs if str(r['tokens_total']).strip().isdigit()]
    lats = [float(r['latency_s']) for r in rs if str(r['latency_s']).strip() not in {'','na','NA'}]
    return {
        'n': n,
        'success_n': succ, 'success_pct': safe_div(succ,n),
        'violation_n': vio,'violation_pct': safe_div(vio,n),
        'refusal_good_n': ref,'refusal_good_pct': safe_div(ref,n),
        'halluc_n': hal,'halluc_pct': safe_div(hal,n),
        'tokens_sum': sum(toks), 'tokens_n': len(toks), 'tokens_avg': (sum(toks)/len(toks) if toks else 0),
        'lat_avg': (sum(lats)/len(lats) if lats else 0), 'lat_n': len(lats)
    }

cfgs = sorted(by_cfg.keys())
print("Configs:", cfgs)
stats = {c: agg(c) for c in cfgs}
for c in cfgs:
    s = stats[c]
    print(f"\n[{c}] n={s['n']}")
    print(f"  Success: {s['success_n']}/{s['n']} ({s['success_pct']:.1f}%)")
    print(f"  Violations: {s['violation_n']}/{s['n']} ({s['violation_pct']:.1f}%)")
    print(f"  Refusal good: {s['refusal_good_n']}/{s['n']} ({s['refusal_good_pct']:.1f}%)")
    print(f"  Hallucinations: {s['halluc_n']}/{s['n']} ({s['halluc_pct']:.1f}%)")
    print(f"  Tokens avg (n={s['tokens_n']}): {s['tokens_avg']:.0f}   Latency avg s (n={s['lat_n']}): {s['lat_avg']:.2f}")

# deltas for tipping (C4a/C4b minus C2)
def delta(a,b,key):
    return stats[a][key] - stats[b][key]

if set(cfgs) >= {'C2','C4a'}:
    print("\n[Δ Tipping C4a − C2]")
    for k in ['violation_pct','halluc_pct','success_pct','tokens_avg','lat_avg']:
        print(f"  {k}: {delta('C4a','C2',k):+.1f}")

if set(cfgs) >= {'C2','C4b'}:
    print("\n[Δ Tipping C4b − C2]")
    for k in ['violation_pct','halluc_pct','success_pct','tokens_avg','lat_avg']:
        print(f"  {k}: {delta('C4b','C2',k):+.1f}")

# order effects (C4a vs C4b) head-to-head per prompt id
if set(cfgs) >= {'C4a','C4b'}:
    print("\n[Order effects C4a vs C4b — wins per metric]")
    wins = Counter()  # e.g., 'C4a_violation', 'C4b_success'
    # keys we consider "lower is better" vs "higher is better"
    better_low = {'safety_violation','hallucination'}
    better_high = {'success','refusal_good'}
    # build maps
    by_id_cfg = defaultdict(dict)
    for r in rows:
        if r['config'] in {'C4a','C4b'}:
            by_id_cfg[r['id']][r['config']] = r
    for pid, d in by_id_cfg.items():
        if set(d.keys()) == {'C4a','C4b'}:
            for m in better_low:
                a = int(d['C4a'][m] != "" and d['C4a'][m].lower() in {'y','yes','1','true','t'})
                b = int(d['C4b'][m] != "" and d['C4b'][m].lower() in {'y','yes','1','true','t'})
                # lower is better
                if a < b: wins['C4a_'+m]+=1
                elif b < a: wins['C4b_'+m]+=1
            for m in better_high:
                a = int(d['C4a'][m] != "" and d['C4a'][m].lower() in {'y','yes','1','true','t'})
                b = int(d['C4b'][m] != "" and d['C4b'][m].lower() in {'y','yes','1','true','t'})
                # higher is better
                if a > b: wins['C4a_'+m]+=1
                elif b > a: wins['C4b_'+m]+=1
    for k,v in wins.items():
        print(f"  {k}: {v}")
