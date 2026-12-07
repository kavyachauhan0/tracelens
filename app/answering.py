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


def short_number(value):
    """Two decimal places for the answer; source results keep full precision."""
    if value is None:
        return "unavailable"
    if value and round(value, 2) == 0:
        return "less than 0.01" if value > 0 else "between -0.01 and 0"
    value = 0 if value == 0 else value
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def plural(name):
    text = label(name)
    if text.endswith("y") and not text.endswith(("ay", "ey", "oy")):
        return text[:-1] + "ies"
    return text if text.endswith("s") else text + "s"


def wants_explanation(question):
    """Lookups stay brief; interpretation, method and comparison questions get context."""
    return bool(re.search(
        r"\b(why|explain\w*|interpret\w*|meaning|compare\w*|account for|mix|benchmark|limitations?|reliab\w*|cause\w*|causality|effectiveness)\b"
        r"|\bhow (?!many\b|much\b|often\b|long\b)|\bwhat (does|do) .{0,80}\bmean\b", question, re.I))


def computed_answer(question,scope,observations,facts,details=None):
    """Lead with a plain-language answer; keep technical precision in optional details."""
    sentences=[]
    explain = wants_explanation(question)
    details = [] if details is None else details
    def add(text,obs,category=None,factor=None,technical=False,explanation=False):
        ids=[f.id for f in facts if obs.step_id in f.evidence_ids and (category is None or f.category==category) and (factor is None or f.factor==factor)]
        if ids:
            target=details if technical else sentences
            target.append({"id":f"{'detail' if technical else 'answer'}-{len(target)+1}","text":text,"finding_ids":ids,"evidence_ids":[obs.step_id]})
            if explanation: target[-1]["role"] = "explanation"
    successes=[o for o in observations if o.success and o.data]
    follow=next((o for o in reversed(successes) if o.data["operation"] in {"mix","associations","correlate"}),None)
    baseline=next((o for o in successes if o.data["operation"]=="overview"),None)
    if follow and follow.data["operation"]=="mix":
        d=follow.data;c=d.get("contrast")
        if c:
            groups={r["segment"]:r for r in d["rows"]};hi,lo=groups[c["higher_group"]],groups[c["lower_group"]]
            rate="%" if d.get("binary_outcome") else ""
            unit=" percentage points" if d.get("binary_outcome") else ""
            metric=label(d['metric'])
            add(f"{c['higher_group']} has an average {metric} of {short_number(hi['actual_mean'])}{rate}, compared with {short_number(lo['actual_mean'])}{rate} for {c['lower_group']}. The difference is {short_number(c['observed_gap'])}{unit}.",follow)
            if c['shared_control_levels']==0:
                add(f"We can't tell whether {label(d['control'])} accounts for this difference: these two groups have no {plural(d['control'])} in common.",follow)
                if hi['shared_control_rows_percent']==0 and lo['shared_control_rows_percent']==0:
                    add(f"The mix calculation also gives a difference of {short_number(c['mix_gap'])}{unit}, but that match comes from reusing each group's own results. It doesn't show which {label(d['group'])} is better or what caused the difference.",follow)
                else:
                    add("These numbers alone don't show what caused the difference or which group is better.",follow)
            else:
                add(f"A comparison using the {label(d['control'])} mix gives a difference of {short_number(c['mix_gap'])}{unit}. That leaves {short_number(c['remaining_gap'])}{unit} not accounted for by this calculation.",follow)
                add("This comparison doesn't prove why the difference exists. Other differences between the groups could matter.",follow)
            if explain:
                add(f"To build the mix comparison, I calculated the average {metric} for each {label(d['control'])} across the file, then combined those averages using each {label(d['group'])}'s mix. This reuses the recorded data; it doesn't show what would happen if the mix were changed.",follow,explanation=True)
                if c['shared_control_levels']==0:
                    add(f"A fairer comparison would need these groups to share some {plural(d['control'])}. Without that overlap, differences between the {plural(d['group'])} and differences between the {plural(d['control'])} are tangled together.",follow,explanation=True)
                elif c['remaining_gap']>0:
                    add(f"The {short_number(c['remaining_gap'])}{unit} left over means the mix calculation does not reproduce the full difference. It does not identify another cause; that would need additional evidence.",follow,explanation=True)
                elif abs(c['remaining_gap'])<1e-8:
                    add("The calculation matches the recorded gap, but that alone does not establish an explanation. It can still miss other differences between the groups.",follow,explanation=True)
                else:
                    add("The mix calculation gives a bigger gap than the one recorded. The negative amount left over is the difference between those two calculations, not a negative effect proved by the data.",follow,explanation=True)
            if d['excluded_rows']:
                add(f"This comparison leaves out {d['excluded_rows']} records because some needed values are missing or unusable.",follow)
            add(f"Pooled {label(d['control'])} means give a benchmark gap of {number(c['mix_gap'])}{unit}; the observed gap is {number(c['observed_gap'])}{unit}, and the arithmetic residual is {number(c['remaining_gap'])}{unit}. The groups share {c['shared_control_levels']} control levels. This is a descriptive benchmark, not an adjusted causal effect.",follow,technical=True)
            for note in d.get('warnings',[]):add(note,follow,technical=True)
            return sentences
    if follow and follow.data['operation']=='associations':
        d=follow.data
        rate='%' if d.get('binary_outcome') else ''
        unit=' percentage points' if d.get('binary_outcome') else ''
        for r in d['rows']:
            if r.get('possible_outcome_label') or (r['pairs'] or 0)<8:continue
            factor=label(r['factor']);metric=label(d['metric'])
            if r['factor_type']=='numeric':
                if r['correlation'] is None or r['lower_cutoff']==r['upper_cutoff']:continue
                direction='higher' if r['gap']>0 else 'lower' if r['gap']<0 else 'the same'
                difference=f"That's about {short_number(abs(r['gap']))}{unit} {direction}." if r['gap'] else "Both groups have the same average."
                add(f"For {factor}, the group with higher values had an average {metric} of {short_number(r['upper_mean'])}{rate}, versus {short_number(r['lower_mean'])}{rate} in the group with lower values. {difference}",follow,factor=r['factor'])
                add(f"{factor}: Pearson correlation r={number(r['correlation'])}, using {r['pairs']} records. The upper quartile-cutoff group (at least {number(r['upper_cutoff'])}, {r['upper_n']} records) averages {number(r['upper_mean'])}{rate}; the lower group (at most {number(r['lower_cutoff'])}, {r['lower_n']} records) averages {number(r['lower_mean'])}{rate}. Upper minus lower: {number(r['gap'])}{unit}.",follow,factor=r['factor'],technical=True)
            elif r['lower_mean'] is not None and r['upper_mean'] is not None:
                add(f"For {factor}, {r['upper_group']} has the highest average {metric} at {short_number(r['upper_mean'])}{rate}; {r['lower_group']} has the lowest at {short_number(r['lower_mean'])}{rate}. The difference is {short_number(r['gap'])}{unit}.",follow,factor=r['factor'])
                add(f"{factor}: {r['upper_n']} usable records in {r['upper_group']} and {r['lower_n']} in {r['lower_group']}. Exact average difference: {number(r['gap'])}{unit}.",follow,factor=r['factor'],technical=True)
        if sentences:
            if explain:
                numeric=[r for r in d['rows'] if r['factor_type']=='numeric' and r.get('correlation') is not None and r['lower_cutoff']!=r['upper_cutoff'] and (r['pairs'] or 0)>=8]
                if numeric:
                    add("For each number-based factor, I compared roughly the top quarter of its values with the bottom quarter. These groups can be larger than a quarter when several records have the same value.",follow,explanation=True)
                if len(numeric)>=2 and len({r['pairs'] for r in numeric})==1:
                    ranked=sorted(numeric,key=lambda r:abs(r['correlation']),reverse=True)
                    if abs(ranked[0]['correlation'])-abs(ranked[-1]['correlation'])>=.1:
                        add(f"In the separate straight-line checks, {label(ranked[0]['factor'])} had a clearer link with {label(d['metric'])} than {label(ranked[-1]['factor'])}. This compares how consistently the values go together; it does not show which factor has a separate effect.",follow,explanation=True)
                add("Each factor was checked on its own. Other differences between the groups could account for part of the result, and multiple records from one person should not be treated as different people.",follow,explanation=True)
            add(f"This shows a link in these records. It doesn't prove that changing these factors would change {label(d['metric'])}; other differences between the groups could matter.",follow)
            add("These are unadjusted comparisons. Quartile-cutoff groups include tied values, so they need not contain exactly a quarter of the records. Repeated records may belong to the same person or entity.",follow,technical=True)
            if baseline:
                r=baseline.data['rows'][0]
                if r['valid']<r['rows']:
                    add(f"Only {r['valid']} of {r['rows']} records have a usable {label(d['metric'])} value. The answer uses those records.",baseline,category='overall')
            return sentences
    if follow and follow.data['operation']=='correlate':
        d=follow.data;r=d['rows'][0];corr=r['pearson_r']
        if corr is not None:
            if abs(corr)<.1:
                text=f"There is very little straight-line link between {label(d['column'])} and {label(d['metric'])} in these records."
            else:
                direction='higher' if corr>0 else 'lower'
                text=f"Higher {label(d['column'])} tended to go with {direction} {label(d['metric'])} in these records."
            add(text+f" The correlation is {short_number(corr)} on a scale from -1 to 1. This doesn't prove that one causes the other.",follow)
            add(f"Pearson r={number(corr)}, calculated from {r['pairs']} finite pairs. Correlation measures a linear relationship; a small value does not rule out other patterns.",follow,technical=True)
            return sentences
    if baseline:
        d=baseline.data;r=d['rows'][0];stat=d.get('statistic','mean');metric=label(d['metric'])
        names={'mean':'average','median':'middle value (median)','total':'total','count':'record count','true_count':'positive-outcome count','maximum':'highest recorded value','minimum':'lowest recorded value'}
        groups=[g for g in d['rows'][1:] if g.get(stat) is not None]
        words=[w for w in re.findall(r'[a-z]+',label(d.get('group')).lower()) if w not in {'is','type','user'}]
        show_groups=bool(d.get('group') and groups and (scope.get('control') or any(w in question.lower() for w in words)))
        only_ranking=show_groups and bool(re.match(r'\s*(which|who)\b',question,re.I))
        if stat in {'missing_count','missing_percent'}:
            add(f"{r['missing_count']} of {r['rows']} records are missing {metric} ({short_number(r['missing_percent'])}%).",baseline,category='overall')
        elif d.get('binary_outcome') and stat in {'mean','true_count'}:
            event=re.sub(r'^(is|has)\s+','',metric)
            add(f"{short_number(r['mean'])}% of records are marked {event} ({r['true_count']} out of {r['valid']}).",baseline,category='overall')
        elif r[stat] is not None and not only_ranking:
            suffix='%' if d.get('binary_outcome') and stat in {'median','maximum','minimum'} else ''
            if stat=='count':text=f"The file contains {r['rows']} records."
            elif stat=='total':text=f"The total {metric.removeprefix('total ')} is {short_number(r[stat])}{suffix}."
            elif stat=='mean':text=f"The average {metric} is {short_number(r[stat])}{suffix}."
            else:text=f"The {names[stat]} for {metric} is {short_number(r[stat])}{suffix}."
            add(text,baseline,category='overall')
        elif r[stat] is None:
            add(f"There are no usable {metric} values, so I can't calculate the requested {names[stat]}.",baseline)
        if r['valid']<r['rows'] and stat not in {'missing_count','missing_percent','count'}:
            add(f"Only {r['valid']} of {r['rows']} records have a usable {metric} value. The answer uses those records.",baseline,category='overall')
        if show_groups:
            hi=max(groups,key=lambda g:g[stat]);lo=min(groups,key=lambda g:g[stat])
            low=bool(re.search(r'\b(lowest|least|smallest)\b',question,re.I) and not re.search(r'\b(highest|most|largest)\b',question,re.I));chosen=lo if low else hi
            prefix='Among the displayed groups, ' if d.get('groups_truncated') else ''
            suffix='%' if stat=='missing_percent' or d.get('binary_outcome') and stat in {'mean','median','maximum','minimum'} else ''
            share=chosen.get('share_of_total_percent')
            share_text=f" ({short_number(share)}% of the total)" if stat=='total' and share is not None else ''
            group_metric=metric.removeprefix('total ') if stat=='total' else metric
            add(f"{prefix}{chosen['segment'] if chosen['segment'] is not None else '(missing group)'} has the {'lowest' if low else 'highest'} {names.get(stat,stat.replace('_',' '))} {group_metric}: {short_number(chosen[stat])}{suffix}{share_text}.",baseline,category='groups')
            if not low and re.search(r'\b(lowest|least|smallest)\b',question,re.I):
                add(f"{prefix}{lo['segment'] if lo['segment'] is not None else '(missing group)'} has the lowest {names.get(stat,stat.replace('_',' '))} {group_metric}: {short_number(lo[stat])}{suffix}.",baseline,category='groups')
            if re.search(r'\b(by|across|each|breakdown|vary)\b',question,re.I):
                values='; '.join(f"{g['segment'] if g['segment'] is not None else '(missing group)'}: {short_number(g[stat])}{suffix}" for g in sorted(groups,key=lambda g:g[stat],reverse=True))
                add(f"By {label(d['group'])}: {values}.",baseline,category='breakdown')
        if explain:
            if stat in {'missing_count','missing_percent'}:
                add(f"I counted the records with no {metric} value and divided by all {r['rows']} records to get the percentage. This measures how much data is missing; it doesn't tell us why those values were not recorded.",baseline,category='overall',explanation=True)
            elif d.get('binary_outcome') and stat in {'mean','true_count'}:
                add(f"I counted {r['true_count']} records marked {event} out of {r['valid']} records with a usable answer. Dividing those counts and multiplying by 100 gives {short_number(r['mean'])}%. Records with no usable answer are not counted in that percentage.",baseline,category='overall',explanation=True)
            elif stat=='median':
                add(f"I put the usable {metric} values in order and took the middle one. When there are two middle values, I average them. This describes the middle of the recorded values, not their total.",baseline,category='overall',explanation=True)
            elif stat in {'mean','total'} and not d.get('binary_outcome'):
                method=f"I added the usable {metric} values"+(f" and divided by {r['valid']} records to get the average." if stat=='mean' else " to get the total.")
                if show_groups: method+=f" I repeated this within each {label(d['group'])}, so the comparison uses each group's own records."
                add(method,baseline,category='overall',explanation=True)
            if show_groups and re.search(r'\b(cause\w*|causality|effectiveness|why)\b',question,re.I):
                add("A group can have a higher average because its records differ in other ways. These group averages do not separate those influences or show what would happen if one thing were changed.",baseline,category='groups',explanation=True)
        if follow or re.search(r'\b(cause\w*|causality|effectiveness)\b',question,re.I):
            add("This doesn't prove that one causes the other. Other differences between the groups could matter.",baseline)
        add(f"The analysis uses {r['valid']} finite {metric} values out of {r['rows']} records, with {r['missing_count']} missing and {r['nonfinite_count']} non-finite values. Figures in the answer are rounded to two decimal places; the source tables retain full precision.",baseline,category='overall',technical=True)
        return sentences
    if successes and successes[0].data['operation']=='quality':
        add(f"The file contains {successes[0].data['row_count']} records. Choose a number or yes/no column to answer a question about the results.",successes[0])
    return sentences


def narrative_claims(sentences):
    return [EvidenceItem(id=s["id"],claim=s["text"],evidence_ids=s["evidence_ids"],kind="observation") for s in sentences]
