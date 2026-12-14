import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from server.energy import EnergyService

def packet():
 return {'scope':'historical_reference','feasible':True,'quality':'converged','forecast':{'pv_kwh_48h':1200,'source':'GFS'},'plan':{'cost_usd_48h':100,'min_soc':.35,'mip_gap':.01},'input':{'case_id':'amitie_07_04','method':'nwp_corrected','load_factor':1.,'initial_soc':.6}}

class EnergyTests(unittest.TestCase):
 def build(self,temp):return EnergyService(Path(temp)/'energy.sqlite3',runner=lambda p:packet())
 def test_selected_hour_explanation_uses_matching_historical_row(self):
  from server.energy_assistant import EnergyAssistant
  with tempfile.TemporaryDirectory() as tmp:
   svc=self.build(tmp);snapshot=packet()
   snapshot['plan']['hourly']=[
    {'time':'2026-07-04T00:00:00+04:00','pv_kw':0.,'fixed_load_kw':70.,'water_kw':0.,'diesel_kw':0.,'charge_kw':0.,'discharge_kw':70.,'soc':.5832535885167464},
    {'time':'2026-07-04T12:00:00+04:00','pv_kw':255.49130062583785,'fixed_load_kw':90.,'water_kw':20.,'diesel_kw':0.,'charge_kw':145.49130062583785,'discharge_kw':0.,'soc':.7479184337862201}]
   svc.runner=lambda payload:snapshot
   plan=svc.calculate('alice',{'case_id':'amitie_07_04'})
   for language,question in [('zh','为什么在2026-07-04 12:00这样安排充放电、柴油和水处理？'),('en','Why schedule charging, diesel and water at 2026-07-04 12:00?')]:
    answer=EnergyAssistant(svc).ask('alice',plan['id'],question,'selected-hour',language)['answer']
    for expected in ['2026-07-04 12:00','255.49 kW','110.00 kW','20.00 kW','145.49 kW','0.00 kW','74.79%']:
     self.assertIn(expected,answer)
    self.assertNotIn('00:00',answer)
    self.assertNotIn('first',answer)
    self.assertIn('当地时间' if language=='zh' else 'local time',answer)
 def test_parameter_limits_and_nonfinite_rejected_before_computation(self):
  with tempfile.TemporaryDirectory() as tmp:
   svc=self.build(tmp)
   for values in [{'load_factor':float('nan')},{'load_factor':.8},{'initial_soc':1.2},{'method':'__import__'},{'case_id':'../../private'}]:
    with self.assertRaises(ValueError):svc.calculate('alice',{'case_id':'amitie_07_04',**values})
 def test_plan_and_conversation_isolation_and_review_binding(self):
  with tempfile.TemporaryDirectory() as tmp:
   svc=self.build(tmp);plan=svc.calculate('alice',{'case_id':'amitie_07_04'})
   with self.assertRaises(KeyError):svc.get_plan('bob',plan['id'])
   svc.add_message('alice',plan['id'],'conversation-1','问题','回答',[],'local')
   self.assertEqual(len(svc.history('alice',plan['id'],'conversation-1')),1)
   self.assertEqual(svc.history('alice',plan['id'],'conversation-2'),[])
   with self.assertRaises(KeyError):svc.history('bob',plan['id'],'conversation-1')
   review=svc.review('alice',plan['id'],'reviewed','Engineer','核对设备约束')
   self.assertEqual(review['input_hash'],plan['input_hash'])
   self.assertEqual(review['plan_id'],plan['id'])
 def test_numerical_packets_immutable_after_review(self):
  with tempfile.TemporaryDirectory() as tmp:
   svc=self.build(tmp);plan=svc.calculate('alice',{'case_id':'amitie_07_04'})
   before=svc.get_plan('alice',plan['id'])['packet']
   svc.review('alice',plan['id'],'needs_data','Engineer','补现场数据')
   self.assertEqual(before,svc.get_plan('alice',plan['id'])['packet'])
 def test_provider_failure_does_not_leak_credentials(self):
  from server.energy_assistant import EnergyAssistant
  with tempfile.TemporaryDirectory() as tmp:
   svc=self.build(tmp);p=svc.calculate('alice',{'case_id':'amitie_07_04'})
   with patch('server.energy_assistant.requests.post',side_effect=RuntimeError('private-secret-should-not-appear')):
    answer=EnergyAssistant(svc).ask('alice',p['id'],'解释方案','conversation-1','zh','private-secret-should-not-appear','deepseek-chat')
   self.assertEqual(answer['mode'],'fallback');self.assertNotIn('private-secret',json.dumps(answer))
   self.assertNotIn('private-secret',json.dumps(svc.history('alice',p['id'],'conversation-1')))
 def test_llm_tool_loop_and_no_shared_key_fallback(self):
  from server.energy_assistant import EnergyAssistant
  with tempfile.TemporaryDirectory() as tmp:
   svc=self.build(tmp);p=svc.calculate('alice',{'case_id':'amitie_07_04'});assistant=EnergyAssistant(svc)
   first=Mock();first.json.return_value={'choices':[{'message':{'content':None,'tool_calls':[{'id':'c1','type':'function','function':{'name':'energy_plan','arguments':'{}'}}]}}]}
   second=Mock();second.json.return_value={'choices':[{'message':{'content':'The verified plan costs $100 under the reference assumptions.'}}]}
   with patch('server.energy_assistant.requests.post',side_effect=[first,second]) as request:
    response=assistant.ask('alice',p['id'],'Explain','conversation-1','en','test-personal-key','deepseek-chat')
    self.assertEqual(response['mode'],'llm_tools');self.assertEqual(request.call_count,2)
    self.assertEqual(request.call_args.kwargs['headers']['Authorization'],'Bearer test-personal-key')
    self.assertNotIn('test-personal-key',json.dumps(response))
   with patch('server.energy_assistant.requests.post') as request:
    assistant.ask('alice',p['id'],'Sources?','conversation-1','en')
    request.assert_not_called()
 def test_unapproved_llm_tool_falls_back_without_review(self):
  from server.energy_assistant import EnergyAssistant
  with tempfile.TemporaryDirectory() as tmp:
   svc=self.build(tmp);p=svc.calculate('alice',{'case_id':'amitie_07_04'})
   result=Mock();result.json.return_value={'choices':[{'message':{'tool_calls':[{'id':'x','function':{'name':'approve_plan','arguments':'{}'}}]}}]}
   with patch('server.energy_assistant.requests.post',return_value=result):
    answer=EnergyAssistant(svc).ask('alice',p['id'],'Approve it','conversation-1','en','test-personal-key','deepseek-chat')
   self.assertEqual(answer['mode'],'fallback');self.assertEqual(svc.get_plan('alice',p['id'])['reviews'],[])
if __name__=='__main__':unittest.main()
