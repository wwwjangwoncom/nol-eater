"""Explicit scenario economics; not measured labor or subscription billing."""
from __future__ import annotations
import argparse,json,statistics

def scenario(n:int, holds:int, groups:int, review_sec:float, wage_krw_hour:float, displaced_krw:float, fixed_krw:float=0):
    if not (type(n) is int and type(holds) is int and type(groups) is int and n>0 and 0<=groups<=holds<=n): raise ValueError('invalid denominator')
    if any(not isinstance(x,(int,float)) or not __import__('math').isfinite(x) or x<0 for x in (review_sec,wage_krw_hour,displaced_krw,fixed_krw)): raise ValueError('invalid economics input')
    if not wage_krw_hour or not displaced_krw: raise ValueError('wage and comparator must be positive')
    result={'status':'SCENARIO_NOT_MEASUREMENT','n':n,'held':holds,'groups':groups,'wage_krw_hour':wage_krw_hour,'review_seconds_per_touch':review_sec,'displaced_cost_krw':displaced_krw,'fixed_cost_krw':fixed_krw,'actual_human_time':None}
    available=max(0,displaced_krw-fixed_krw); rate=wage_krw_hour/3600
    for name,touches in [('before_individual',holds),('after_grouped',groups)]:
        labor=touches*review_sec*rate; total=labor+fixed_krw
        result[name]={'touches':touches,'scenario_total_human_seconds':touches*review_sec,'scenario_h_per_record_seconds':touches*review_sec/n,'h_max_seconds_per_touch':available/rate/touches if touches else None,'scenario_review_cost_krw':labor,'scenario_net_savings_percent':100*(displaced_krw-total)/displaced_krw}
    result['limitations']='Batch approval can triage patterns; unresolved row corrections may still require individual review. This is a best-case grouped-touch scenario; existing scripts can implement grouping too. No model fallback cost, deployment, maintenance or production validity measured. Displaced comparator cost is a scenario input, not actual bill.'
    result['pessimistic_if_individual_review_remains']=result['before_individual']
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--n',type=int,required=True);p.add_argument('--holds',type=int,required=True);p.add_argument('--groups',type=int,required=True);p.add_argument('--review-sec',type=float,default=6);p.add_argument('--wage',type=float,default=30000);p.add_argument('--displaced',type=float,required=True);p.add_argument('--fixed',type=float,default=0);a=p.parse_args();print(json.dumps(scenario(a.n,a.holds,a.groups,a.review_sec,a.wage,a.displaced,a.fixed),sort_keys=True))
