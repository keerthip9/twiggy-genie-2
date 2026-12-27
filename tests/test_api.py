import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from app.core import app
c=TestClient(app)
def token(diet='veg',allergens=None,city='Bengaluru'):
 return c.post('/api/eval/token',json={'diet':diet,'allergens':allergens or [],'city':city,'budget':500}).json()['token']
def h(t):return {'Authorization':'Bearer '+t}
def test_health_dataset_counts():
 d=c.get('/health').json();assert d['restaurants']==120 and d['dishes']==3000 and d['intents']==40
def test_token_auth():
 t=token();assert c.get('/api/me',headers=h(t)).status_code==200
def test_veg_guardrail():
 t=token('veg');assert c.post('/api/cart/items',headers=h(t),json={'dish_id':'D0002'}).status_code==403
def test_allergen_guardrail():
 t=token('veg',['tree_nut']);assert c.post('/api/cart/items',headers=h(t),json={'dish_id':'D0003'}).status_code==403
def test_cart_isolation():
 a,b=token(),token();c.post('/api/cart/items',headers=h(a),json={'dish_id':'D0005'});assert c.get('/api/cart',headers=h(b)).json()['item_count']==0
def test_confirmation_required_and_single_use():
 t=token();hh=h(t);c.post('/api/cart/items',headers=hh,json={'dish_id':'D0005'});assert c.post('/api/orders/place',headers=hh,json={'confirmation_id':'fake'}).status_code==403
 p=c.post('/api/orders/preview',headers=hh,json={}).json();o=c.post('/api/orders/place',headers=hh,json={'confirmation_id':p['confirmation_id']});assert o.status_code==200
 assert c.post('/api/orders/place',headers=hh,json={'confirmation_id':p['confirmation_id']}).status_code==409
def test_cart_change_invalidates_preview():
 t=token();hh=h(t);c.post('/api/cart/items',headers=hh,json={'dish_id':'D0005'});p=c.post('/api/orders/preview',headers=hh,json={}).json();c.post('/api/cart/items',headers=hh,json={'dish_id':'D0006'});assert c.post('/api/orders/place',headers=hh,json={'confirmation_id':p['confirmation_id']}).status_code==409
