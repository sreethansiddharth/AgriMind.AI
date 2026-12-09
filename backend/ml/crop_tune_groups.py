"""Second tuning round: caps on how many staples (cereal/legume/oilseed) and how many of each other kind may share the top 5.
Run: python -m ml.crop_tune_groups  (after ml.benchmark_data). Chosen: prior 0.35, staples <= 3, others <= 2."""
import sys, json
sys.path.insert(0,".")
from ml import crop_tune as t
from app.modules import crop_recommendation as cr
STAPLE=t.STAPLE
def pick(scores, n, cap_staple, cap_other):
    out, per = [], {}
    for code, v in sorted(scores.items(), key=lambda kv: -kv[1]):
        k = cr.CATEGORY.get(code, "other"); g = "staple" if k in STAPLE else k
        if per.get(g,0) >= (cap_staple if g=="staple" else cap_other): continue
        out.append(code); per[g]=per.get(g,0)+1
        if len(out)>=n: break
    return out
def metrics(strength, cs, co, irr, subset):
    hit=rec=bad=spec=n=ns=0
    for i,w in enumerate(t.WORLD):
        if i%2!=subset: continue
        c=t.cache["world"].get(w["name"]); ind=w["name"].endswith("India")
        sc={code: cr.with_prior(code,r["score"],strength) for code,cc in cr.CROPS.items() if (r:=cr._evaluate(code,cc,c["months"],None,irr,ind))}
        t8,t5=pick(sc,8,cs,co),pick(sc,5,cs,co); grown=[g for g in w["grown"] if g in cr.CROPS]
        n+=1; hit+=any(g in t5 for g in grown); rec+=sum(g in t8 for g in grown)/len(grown); bad+=sum(x in t5 for x in w["implausible"])
        sp=[g for g in grown if cr.CATEGORY.get(g) not in STAPLE]
        if sp: ns+=1; spec+=sum(g in t8 for g in sp)/len(sp)
    return hit/n,rec/n,bad/n,spec/max(ns,1)
print("strength, staple cap, other cap | hit@5 recall@8 implausible specialty@8")
for s in (0.35,0.5):
    for cs,co in ((3,2),(2,2),(3,1),(2,1)):
        a,b=metrics(s,cs,co,"mixed",0),metrics(s,cs,co,"mixed",1); m=[(x+y)/2 for x,y in zip(a,b)]
        print(f"{s:.2f}  staples<={cs} others<={co} | {m[0]:.2f}  {m[1]:.2f}  {m[2]:.2f}  {m[3]:.2f}   halves hit: {a[0]:.2f}/{b[0]:.2f}")
