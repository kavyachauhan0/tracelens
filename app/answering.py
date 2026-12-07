"""Complete, readable answers from calculation results; models never write published numbers."""
import math
import re
from app.llm_schemas import EvidenceItem


def number(value):
    if value is None:
        return "unavailable"
    return f"{0 if round(value,3)==0 else value:,.3f}".rstrip("0").rstrip(".")


def label(name):
    return str(name).replace("_", " ")


def _calculation_issues(data):
    """Arithmetic/denominator checks; independent CSV evaluation checks correctness too."""
    issues=[]
    def check(condition,message):
        if not condition: issues.append(message)
    def same(a,b):
        return a is not None and b is not None and math.isclose(a,b,rel_tol=1e-8,abs_tol=1e-7)
    rows=data.get("rows",[])
    for row in rows:
        check(all(math.isfinite(v) for v in row.values() if isinstance(v,(int,float))),"non-finite calculated value")
    if data["operation"]=="overview":
        check(bool(rows) and rows[0].get("overall") is True,"missing overall summary")
        for r in rows:
            n,v=r["rows"],r["valid"]
            check(0<=v<=n and r["missing_count"]+r["nonfinite_count"]+v==n,"inconsistent counts")
            check(n>0 and same(r["missing_percent"],100*r["missing_count"]/n),"missing percentage mismatch")
            if v:
                check(same(r["mean"]*v,r["total"]),"mean/total mismatch")
                check(r["minimum"]-1e-8<=r["mean"]<=r["maximum"]+1e-8,"mean outside range")
                check(r["minimum"]<=r["median"]<=r["maximum"],"median outside range")
            if data.get("binary_outcome"):
                check(0<=r["true_count"]<=v,"invalid positive count")
                if v: check(same(r["mean"],100*r["true_count"]/v),"rate/count mismatch")
        if len(rows)>1 and not data.get("groups_truncated"):
            check(sum(r["rows"] for r in rows[1:])==rows[0]["rows"],"group record count mismatch")
            check(sum(r["valid"] for r in rows[1:])==rows[0]["valid"],"group valid count mismatch")
            if rows[0]["valid"]: check(same(sum(r["total"] or 0 for r in rows[1:]),rows[0]["total"]),"group total mismatch")
    elif data["operation"]=="associations":
        for r in rows:
            if r["correlation"] is not None: check(-1.00000001<=r["correlation"]<=1.00000001,"invalid correlation")
            if r["lower_mean"] is not None and r["upper_mean"] is not None:
                check(same(r["upper_mean"]-r["lower_mean"],r["gap"]),"factor gap mismatch")
            check(0<=(r["lower_n"] or 0)<=(r["pairs"] or 0) and 0<=(r["upper_n"] or 0)<=(r["pairs"] or 0),"invalid factor counts")
    elif data["operation"]=="mix" and data.get("contrast"):
        c=data["contrast"]; groups={r["segment"]:r for r in rows}
        hi,lo=groups[c["higher_group"]],groups[c["lower_group"]]
        check(same(hi["actual_mean"]-lo["actual_mean"],c["observed_gap"]),"observed gap mismatch")
        check(same(hi["mix_expected_mean"]-lo["mix_expected_mean"],c["mix_gap"]),"benchmark gap mismatch")
        check(same(c["observed_gap"]-c["mix_gap"],c["remaining_gap"]),"residual mismatch")
        check(sum(r["valid"] for r in rows)==data["included_rows"],"composition count mismatch")
    return list(dict.fromkeys(issues))


def calculation_issues(data):
    try:
        return _calculation_issues(data)
    except (KeyError,TypeError,ValueError,ArithmeticError):
        return ["malformed calculation result"]


def computed_answer(question,scope,observations,facts):
    """One renderer per supported operation, with citations and complete comparisons."""
    sentences=[]
    def add(text,obs,category=None,factor=None):
        ids=[f.id for f in facts if obs.step_id in f.evidence_ids and (category is None or f.category==category) and (factor is None or f.factor==factor)]
        if ids: sentences.append({"id":f"answer-{len(sentences)+1}","text":text,"finding_ids":ids,"evidence_ids":[obs.step_id]})
    successes=[o for o in observations if o.success and o.data]
    follow=next((o for o in reversed(successes) if o.data["operation"] in {"mix","associations","correlate"}),None)
    baseline=next((o for o in successes if o.data["operation"]=="overview"),None)
    if follow and follow.data["operation"]=="mix":
        d=follow.data;c=d.get("contrast")
        if c:
            groups={r["segment"]:r for r in d["rows"]};hi,lo=groups[c["higher_group"]],groups[c["lower_group"]]
            rate="%" if d.get("binary_outcome") else "";unit=" percentage points" if d.get("binary_outcome") else ""
            add(f"{c['higher_group']} averages {number(hi['actual_mean'])}{rate} for {label(d['metric'])}, compared with {number(lo['actual_mean'])}{rate} for {c['lower_group']}. The observed gap is {number(c['observed_gap'])}{unit}.",follow)
            add(f"The {label(d['control'])} mix benchmark gives a gap of {number(c['mix_gap'])}{unit}, leaving an arithmetic residual of {number(c['remaining_gap'])}{unit}.",follow)
            if c["shared_control_levels"]==0:
                circular=hi["shared_control_rows_percent"]==0 and lo["shared_control_rows_percent"]==0
                add(f"These groups share no {label(d['control'])} levels, so their group and control differences cannot be separated. "+("The matching benchmark is circular because each group supplies its own control-level mean. " if circular else "")+"This cannot establish effectiveness or the cause of the difference.",follow)
            else: add("This is a descriptive composition benchmark. It does not establish why the difference exists or rule out other influences.",follow)
            if d["excluded_rows"]: add(f"This comparison excludes {d['excluded_rows']} records with a missing group/control or non-finite outcome.",follow)
            return sentences
    if follow and follow.data["operation"]=="associations":
        d=follow.data
        rate="%" if d.get("binary_outcome") else ""
        unit=" percentage points" if d.get("binary_outcome") else ""
        for r in d["rows"]:
            if r.get("possible_outcome_label") or (r["pairs"] or 0)<8: continue
            factor=label(r["factor"])
            if r["factor_type"]=="numeric":
                corr=r["correlation"]
                if corr is None or r["lower_cutoff"]==r["upper_cutoff"]: continue
                direction="positive" if corr>0 else "negative"
                strength="little linear association" if abs(corr)<.1 else f"a {'weak ' if abs(corr)<.3 else ''}{direction} linear association"
                add(f"{factor.capitalize()} has {strength} with {label(d['metric'])} (Pearson r={number(corr)}). Records at or above {number(r['upper_cutoff'])} average {number(r['upper_mean'])}{rate}, versus {number(r['lower_mean'])}{rate} at or below {number(r['lower_cutoff'])}; the upper-minus-lower difference is {number(r['gap'])}{unit}. These groups contain {r['upper_n']} and {r['lower_n']} records respectively.",follow,factor=r['factor'])
            elif r["lower_mean"] is not None and r["upper_mean"] is not None:
                add(f"By {factor}, {r['upper_group']} averages {number(r['upper_mean'])}{rate} for {label(d['metric'])}, compared with {number(r['lower_mean'])}{rate} for {r['lower_group']} (a difference of {number(r['gap'])}{unit}; valid records: {r['upper_n']} and {r['lower_n']}).",follow,factor=r['factor'])
        if sentences:
            add("These are unadjusted associations, not causal effects. Quartile-cutoff groups include tied values, so they need not contain exactly a quarter of the records. Repeated records may belong to the same person or entity.",follow)
            if baseline:
                r=baseline.data["rows"][0]
                if r["valid"]<r["rows"]: add(f"The outcome is recorded for {r['valid']} of {r['rows']} records; {r['missing_count']} are missing. The comparisons apply to observed records.",baseline,category='overall')
            return sentences
    if follow and follow.data["operation"]=="correlate":
        d=follow.data;r=d["rows"][0]
        if r["pearson_r"] is not None:
            add(f"The Pearson correlation between {label(d['metric'])} and {label(d['column'])} is {number(r['pearson_r'])} across {r['pairs']} finite pairs. This describes a linear association, not causation.",follow)
            return sentences
    if baseline:
        d=baseline.data;r=d["rows"][0];stat=d.get("statistic","mean");metric=label(d["metric"])
        names={"mean":"average","median":"median","total":"total","count":"record count","true_count":"positive-outcome count","maximum":"maximum","minimum":"minimum"}
        if stat in {"missing_count","missing_percent"}: add(f"There are {r['missing_count']} records with missing {metric}, representing {number(r['missing_percent'])}% of all {r['rows']} records.",baseline,category='overall')
        elif d.get("binary_outcome") and stat in {"mean","true_count"}: add(f"The overall rate is {number(r['mean'])}%: {r['true_count']} of {r['valid']} valid records have a true outcome for {metric}.",baseline,category='overall')
        elif r[stat] is not None: add(f"The overall {names[stat]} for {metric} is {number(r[stat])}{'%' if d.get('binary_outcome') and stat in {'median','maximum','minimum'} else ''} across {r['rows'] if stat=='count' else r['valid']} {'records' if stat=='count' else 'valid records'}.",baseline,category='overall')
        else: add(f"There are no finite {metric} values in the {r['rows']} records, so the requested {names[stat]} cannot be computed.",baseline)
        group=d.get("group");words=[w for w in re.findall(r"[a-z]+",label(group).lower()) if w not in {"is","type","user"}]
        groups=[g for g in d["rows"][1:] if g.get(stat) is not None]
        if group and groups and (scope.get("control") or any(w in question.lower() for w in words)):
            hi=max(groups,key=lambda g:g[stat]);lo=min(groups,key=lambda g:g[stat])
            low=bool(re.search(r"\b(lowest|least|smallest)\b",question,re.I) and not re.search(r"\b(highest|most|largest)\b",question,re.I));chosen=lo if low else hi
            prefix="Among the displayed groups, " if d.get("groups_truncated") else ""
            suffix="%" if stat=="missing_percent" or d.get("binary_outcome") and stat in {"mean","median","maximum","minimum"} else ""
            share=chosen.get("share_of_total_percent");share_text=f", representing {number(share)}% of the overall total" if stat=="total" and share is not None else ""
            add(f"{prefix}{chosen['segment'] if chosen['segment'] is not None else '(missing group)'} has the {'lowest' if low else 'highest'} {names.get(stat,stat.replace('_',' '))} at {number(chosen[stat])}{suffix}{share_text}.",baseline,category='groups')
            if not low and re.search(r"\b(lowest|least|smallest)\b",question,re.I):
                add(f"{prefix}{lo['segment'] if lo['segment'] is not None else '(missing group)'} has the lowest {names.get(stat,stat.replace('_',' '))} at {number(lo[stat])}{suffix}.",baseline,category='groups')
            if re.search(r"\b(by|across|each|breakdown|vary)\b",question,re.I):
                values="; ".join(f"{g['segment'] if g['segment'] is not None else '(missing group)'}: {number(g[stat])}{suffix}" for g in sorted(groups,key=lambda g:g[stat],reverse=True))
                add(f"The {label(group)} breakdown is {values}.",baseline,category='breakdown')
        if follow or re.search(r"\b(cause\w*|causality|effectiveness)\b",question,re.I): add("These descriptive results do not establish causation or independent effectiveness.",baseline)
        return sentences
    if successes and successes[0].data["operation"]=="quality":
        add(f"The dataset contains {successes[0].data['row_count']} records. No numeric or boolean outcome was selected, so only a data-quality overview is available.",successes[0])
    return sentences


def narrative_claims(sentences):
    return [EvidenceItem(id=s["id"],claim=s["text"],evidence_ids=s["evidence_ids"],kind="observation") for s in sentences]
