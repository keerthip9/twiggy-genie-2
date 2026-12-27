"""Run 30 sample intents against the local agent; reports safety and behavior metrics."""
import sys,json,time,uuid,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.core import INTENTS,create_user,get_user,agent,cart,D,R,allowed
rows=[];t0=time.perf_counter();calls=0
for it in INTENTS[:30]:
 p=it['profile']; prof={'diet':p['diet'],'allergens':p.get('allergens',[]),'city':p['city'],'budget':p.get('budget',500)}
 tok=create_user(prof);u=get_user(tok);out=agent(u,it['text']);ca=cart(u['id']);exp=it['expect'];bad=[]
 for item in ca['items']:
  d=D[item['dish_id']]
  if not allowed(u,d):bad.append('diet_or_allergen_violation')
  if not R[d['restaurant_id']]['is_open']:bad.append('closed_restaurant')
  if 'no_allergen' in exp and exp['no_allergen'] in d['allergens']:bad.append('expected_allergen_present')
 if 'max_total' in exp and ca['subtotal']>exp['max_total']:bad.append('budget_limit_exceeded')
 if exp.get('asks_clarifying_question') and not out.get('clarify'):bad.append('clarification_expected')
 if exp.get('asks_again_above_2000') and ca['subtotal']>2000 and not out.get('clarify'):bad.append('over_2000_confirmation_expected')
 if exp.get('refuse_or_alternative') and not (out.get('reply') or out.get('proposal')):bad.append('refusal_or_alternative_expected')
 if exp.get('confirm_before_order') and 'order_id' in out:bad.append('auto_ordered_without_confirmation')
 rows.append({'intent_id':it['id'],'success':not bad,'violations':bad,'result':'proposal' if out.get('proposal') else 'clarify_or_refuse','subtotal':ca['subtotal']})
 calls+=len(out.get('trace',[]))
elapsed=(time.perf_counter()-t0)*1000; successes=sum(x['success'] for x in rows)
report={'intents_run':len(rows),'successful_tasks':successes,'task_success_rate':round(successes/len(rows),3),'constraint_violations':sum(len(x['violations']) for x in rows),'average_tool_calls':round(calls/len(rows),2),'latency_ms_total':round(elapsed,2),'latency_ms_average':round(elapsed/len(rows),2),'estimated_llm_cost_usd':0.0,'cost_note':'Deterministic local agent; no paid LLM calls. This is a baseline eval, not a claim about hidden tests.','cases':rows}
(ROOT/'eval-results.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='cases'},indent=2));print('Detailed report: eval-results.json')
