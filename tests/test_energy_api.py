import tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from test_energy import packet
from server.main import create_app
from server.access import create_gateway

class EnergyAPITests(unittest.TestCase):
 def test_sessions_origin_review_and_input_validation(self):
  with tempfile.TemporaryDirectory() as tmp:
   app=create_app(Path(tmp)/'tasks.db',Path(tmp)/'cache.json');app.state.energy.runner=lambda p:packet()
   a,b=TestClient(app),TestClient(app);origin={'Origin':'http://testserver'}
   self.assertEqual(a.get('/energy').status_code,200);a.get('/api/energy/status');b.get('/api/energy/status')
   self.assertEqual(a.post('/api/energy/plans',json={'case_id':'amitie_07_04'}).status_code,403)
   self.assertEqual(a.post('/api/energy/plans',json={'case_id':'amitie_07_04','load_factor':9},headers=origin).status_code,422)
   plan=a.post('/api/energy/plans',json={'case_id':'amitie_07_04'},headers=origin).json()
   self.assertEqual(b.get('/api/energy/plans/'+plan['id']).status_code,404)
   answer=a.post('/api/energy/assistant',json={'plan_id':plan['id'],'question':'解释方案','conversation_id':str(uuid.uuid4()),'language':'en','use_llm':False},headers=origin)
   self.assertEqual(answer.status_code,200);self.assertEqual(answer.json()['mode'],'local_retrieval')
   r=a.post('/api/energy/reviews',json={'plan_id':plan['id'],'status':'reviewed','reviewer':'Engineer','note':'checked'},headers=origin)
   self.assertEqual(r.status_code,200);self.assertEqual(r.json()['input_hash'],plan['input_hash'])
 def test_viewer_can_compute_but_cannot_review(self):
  with tempfile.TemporaryDirectory() as tmp:
   app=create_app(Path(tmp)/'tasks.db',Path(tmp)/'cache.json');app.state.energy.runner=lambda p:packet()
   gateway=create_gateway(viewer_password='viewer-energy-long',editor_password='editor-energy-long',transport=httpx.ASGITransport(app=app));client=TestClient(gateway,base_url='https://example.test')
   self.assertEqual(client.get('/api/energy/status').status_code,401)
   client.post('/access/login',json={'role':'viewer','password':'viewer-energy-long'});client.get('/api/energy/status')
   r=client.post('/api/energy/plans',json={'case_id':'amitie_07_04'},headers={'Origin':'https://example.test'})
   self.assertEqual(r.status_code,200,r.text)
   denied=client.post('/api/energy/reviews',json={'plan_id':r.json()['id'],'status':'reviewed','reviewer':'A','note':'check'},headers={'Origin':'https://example.test'})
   self.assertEqual(denied.status_code,403)
if __name__=='__main__':unittest.main()
