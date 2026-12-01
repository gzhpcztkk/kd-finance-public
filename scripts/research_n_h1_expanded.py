"""2026 Jan-Sep frozen H1 expansion; historical reuse is disclosed."""
from pathlib import Path
import hashlib
import research_n_confirm_hold as h
base=h.base
ROOT=base.ROOT
TEN=ROOT/'data/research/n-course-ten-20261007'
RECENT=ROOT/'data/research/n-baseline-retest-20261007'
OUT=ROOT/'data/research/n-h1-expanded-20261007'
MONTHS=tuple(f'2026{m:02}' for m in range(1,10))

def event_set(older,newer):
    events=[dict(e,source=str(TEN),cohort='expanded') for e in older if e.get('reason')=='candidate' and '202601'<=e['date'][:6]<='202606']
    events += [dict(e,source=str(RECENT),cohort='development') for e in newer if e.get('reason')=='candidate' and '202607'<=e['date'][:6]<='202609']
    ids=[e['id'] for e in events]
    if len(set(ids))!=len(ids):raise ValueError('duplicate_event')
    return sorted(events,key=lambda e:e['id'])

def paired_diagnostics(rs):
    skipped=[r for r in rs if r['H1']['status']=='no_trade' and r['A']['status']=='closed']
    pairs=[r for r in rs if r['H1']['status']=='closed' and r['A']['status']=='closed']
    vals=[r['H1']['net_return'] for r in rs if r['H1']['status']=='closed']
    return dict(skipped_A_wins=sum(r['A']['net_return']>0 for r in skipped),skipped_A_losses=sum(r['A']['net_return']<0 for r in skipped),
                paired_count=len(pairs),paired_A_mean=sum(r['A']['net_return'] for r in pairs)/len(pairs) if pairs else None,
                paired_H1_mean=sum(r['H1']['net_return'] for r in pairs)/len(pairs) if pairs else None,
                H1_mean_without_best=(sum(vals)-max(vals))/(len(vals)-1) if len(vals)>1 else None)

def run():
    events=event_set(base.load(TEN/'events.json'),base.load(RECENT/'events.json'))
    coverage={m:base.load(TEN/'summary.json')[m]['coverage'] for m in MONTHS[:6]}
    coverage['recent']=base.load(RECENT/'selection_coverage.json')
    if not all(x['complete'] for x in coverage.values()):raise ValueError('source_selection_incomplete')
    base.save(OUT/'events.json',events);base.save(OUT/'selection_coverage.json',coverage)
    results=[]
    for e in events:
        source=Path(e['source']);base.OUT=source;h.SOURCE=source
        bars,issue=base.check_minutes(e)
        lm={x['trade_date']:x for x in base.load(source/'stk_limit'/f"{e['code']}.json")['rows']}
        if source==RECENT:
            h.retest.recent.OUT=source
            a,issue=h.retest.recent.execute_path(e)
        else:
            a=base.simulate(e,bars,lm,'A')
            if a['status']=='censored':raise ValueError('older_A_requires_extension')
        result=h.execute(e)
        if result['status']=='unverified':raise ValueError('H1_unverified:'+e['id']+':'+result['reason'])
        results.append(dict(id=e['id'],name=e['name'],date=e['date'],cohort=e['cohort'],A=a,H1=result,path_issue=issue))
    base.save(OUT/'results.json',results)
    # Former returns are comparisons only, never signal inputs.
    prior={r['id']:r['trade'] for src in (TEN,RECENT) for r in base.load(src/'results.json')}
    mismatches=[r['id'] for r in results if r['A']!=prior[r['id']]]
    old_h={r['id']:r['H1'] for r in base.load(ROOT/'data/research/n-confirm-hold-20261007/results.json')}
    hm=[r['id'] for r in results if r['cohort']=='development' and r['H1']!=old_h[r['id']]]
    base.save(OUT/'comparison.json',dict(A_mismatches=mismatches,H1_development_mismatches=hm))
    summary={};diag={}
    for group in (*MONTHS,'expanded','development','all'):
        rs=[r for r in results if group=='all' or r['date'][:6]==group or r['cohort']==group]
        summary[group]={k:h.summarize(rs,k) for k in ('A','H1')};diag[group]=paired_diagnostics(rs)
    base.save(OUT/'summary.json',summary);base.save(OUT/'diagnosis.json',diag)
    paths=[Path(__file__),ROOT/'scripts/research_n_confirm_hold.py',ROOT/'scripts/research_n_course_v2.py',ROOT/'docs/trading-models/2026-10-07-n-h1-expanded-protocol.md']
    base.save(OUT/'manifest.json',dict(asof='20260930',hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},event_count=len(events)))
    print('comparisons',mismatches,hm)
    for g in ('expanded','development','all'):print(g,summary[g],diag[g])
if __name__=='__main__':run()
