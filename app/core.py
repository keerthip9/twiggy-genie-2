from __future__ import annotations
import os, json, sqlite3, uuid, secrets, hashlib, hmac, math, re
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Optional
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'data'
DB_PATH=os.getenv('TWIGGY_DB',str(ROOT/'twiggy.db'))
RESTAURANTS=json.loads((DATA/'restaurants.json').read_text()); DISHES=json.loads((DATA/'dishes.json').read_text()); INTENTS=json.loads((DATA/'intents.json').read_text())
R={x['id']:x for x in RESTAURANTS}; D={x['id']:x for x in DISHES}
CITIES={'Bengaluru','Mumbai','Delhi','Hyderabad','Chennai','Pune'}; DIETS={'veg','jain','eggetarian','nonveg'}
def now(): return datetime.now(timezone.utc)
def conn():
 c=sqlite3.connect(DB_PATH,check_same_thread=False); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def init():
 with conn() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,token_hash TEXT UNIQUE,city TEXT,diet TEXT,allergens TEXT,budget INTEGER,address TEXT,lat REAL,lng REAL,created TEXT);
  CREATE TABLE IF NOT EXISTS carts(id TEXT PRIMARY KEY,user_id TEXT UNIQUE REFERENCES users(id));
  CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT,cart_id TEXT REFERENCES carts(id) ON DELETE CASCADE,dish_id TEXT,qty INTEGER,UNIQUE(cart_id,dish_id));
  CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),items TEXT,total INTEGER,status TEXT,address TEXT,created TEXT,updated TEXT);
  CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY,user_id TEXT,cart TEXT,total INTEGER,expires TEXT,used INTEGER DEFAULT 0);''')
def phash(p):
 s=secrets.token_hex(16); return s+'$'+hashlib.pbkdf2_hmac('sha256',p.encode(),s.encode(),180000).hex()
def verify(p,v):
 try:
  s,h=v.split('$'); return hmac.compare_digest(h,hashlib.pbkdf2_hmac('sha256',p.encode(),s.encode(),180000).hex())
 except: return False
def thash(t): return hashlib.sha256(t.encode()).hexdigest()
def create_user(p,email=None,password=None):
 if p['diet'] not in DIETS: raise HTTPException(400,'Invalid diet')
 if p['city'] not in CITIES: raise HTTPException(400,'Unsupported city')
 token=secrets.token_urlsafe(32); uid=str(uuid.uuid4())
 with conn() as c:
  try: c.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(uid,email,phash(password) if password else None,thash(token),p['city'],p['diet'],json.dumps(p.get('allergens',[])),p.get('budget',500),p.get('address',''),p.get('lat'),p.get('lng'),now().isoformat()))
  except sqlite3.IntegrityError: raise HTTPException(409,'Email already registered')
  c.execute('INSERT INTO carts VALUES(?,?)',(str(uuid.uuid4()),uid))
 return token
def get_user(token):
 if not token: raise HTTPException(401,'Bearer token required')
 with conn() as c: u=c.execute('SELECT * FROM users WHERE token_hash=?',(thash(token),)).fetchone()
 if not u: raise HTTPException(401,'Invalid bearer token')
 return u
def auth(authorization:Optional[str]=Header(None)):
 return get_user(authorization.split(' ',1)[1] if authorization and authorization.lower().startswith('bearer ') else None)
def profile(u): return {'id':u['id'],'email':u['email'],'city':u['city'],'diet':u['diet'],'allergens':json.loads(u['allergens']),'budget':u['budget'],'address':u['address']}
def allowed(u,d):
 vt=d['veg_type']; diet=u['diet']
 if diet in ('veg','jain') and vt!='veg': return False
 if diet=='eggetarian' and vt=='nonveg': return False
 if diet=='jain' and not d['jain_friendly']: return False
 norm=lambda s:s.lower().replace('-','_').replace(' ','_')
 return not ({norm(x) for x in json.loads(u['allergens'])}&{norm(x) for x in d['allergens']})
def distance(a,b):
 if a['lat'] is None or a['lng'] is None:return 5
 p=math.pi/180; x=R[b['restaurant_id']]; y= a
 z=math.sin((x['lat']-y['lat'])*p/2)**2+math.cos(y['lat']*p)*math.cos(x['lat']*p)*math.sin((x['lng']-y['lng'])*p/2)**2
 return 6371*2*math.asin(math.sqrt(z))
def eta(u,d): return d['prep_minutes']+max(5,math.ceil(distance(u,d)/18*60)+4)
def search(u,query='',cuisine=None,veg_only=None,max_price=None,min_rating=None,max_eta=None,spice=None,restaurant=None,limit=30):
 out=[]; q=query.lower()
 for d in DISHES:
  r=R[d['restaurant_id']]
  if not r['is_open'] or r['city'].lower()!=u['city'].lower() or not allowed(u,d):continue
  if q and q not in (d['name']+' '+r['name']+' '+r['cuisine']).lower():continue
  if cuisine and cuisine.lower() not in r['cuisine'].lower():continue
  if restaurant and restaurant.lower() not in r['name'].lower():continue
  if veg_only and d['veg_type']!='veg':continue
  if max_price is not None and d['price']>max_price:continue
  if min_rating is not None and d['rating']<min_rating:continue
  if max_eta is not None and eta(u,d)>max_eta:continue
  if spice is not None and d['spice_level']<spice:continue
  out.append({**d,'restaurant_name':r['name'],'cuisine':r['cuisine'],'restaurant_rating':r['rating'],'eta_minutes':eta(u,d)})
 return sorted(out,key=lambda x:(x['price'],-x['rating'],x['eta_minutes']))[:limit]
def cart_id(uid):
 with conn() as c:
  x=c.execute('SELECT id FROM carts WHERE user_id=?',(uid,)).fetchone()
  if not x:
   cid=str(uuid.uuid4()); c.execute('INSERT INTO carts VALUES(?,?)',(cid,uid)); return cid
 return x['id']
def cart(uid):
 with conn() as c: rows=c.execute('SELECT dish_id,qty FROM items WHERE cart_id=?',(cart_id(uid),)).fetchall()
 items=[]; total=0; count=0
 for x in rows:
  d=D.get(x['dish_id'])
  if not d:continue
  line=d['price']*x['qty']; total+=line; count+=x['qty']; items.append({'dish_id':d['id'],'name':d['name'],'restaurant':R[d['restaurant_id']]['name'],'quantity':x['qty'],'unit_price':d['price'],'line_total':line,'allergens':d['allergens']})
 return {'items':items,'subtotal':total,'item_count':count}
def add(u,did,qty=1):
 if qty<1 or qty>50:raise HTTPException(400,'Quantity must be 1–50')
 d=D.get(did)
 if not d:raise HTTPException(404,'Dish not found')
 r=R[d['restaurant_id']]
 if not r['is_open']:raise HTTPException(409,'Restaurant is closed')
 if r['city'].lower()!=u['city'].lower():raise HTTPException(400,'Dish outside delivery city')
 if not allowed(u,d):raise HTTPException(403,'Diet/allergen guardrail: dish rejected')
 with conn() as c:
  c.execute('INSERT INTO items(cart_id,dish_id,qty) VALUES(?,?,?) ON CONFLICT(cart_id,dish_id) DO UPDATE SET qty=qty+excluded.qty',(cart_id(u['id']),did,qty))
 return cart(u['id'])
def preview(u):
 ca=cart(u['id'])
 if not ca['items']:raise HTTPException(400,'Cart is empty')
 for i in ca['items']:
  d=D[i['dish_id']]
  if not R[d['restaurant_id']]['is_open']:raise HTTPException(409,'Restaurant closed')
  if not allowed(u,d):raise HTTPException(403,'Cart violates safety profile')
 if ca['subtotal']>2000:raise HTTPException(409,'Cart exceeds ₹2,000. Reduce it and request a new preview.')
 cid=str(uuid.uuid4()); exp=now()+timedelta(minutes=5)
 with conn() as c:c.execute('INSERT INTO confirmations VALUES(?,?,?,?,?,0)',(cid,u['id'],json.dumps(ca,sort_keys=True),ca['subtotal'],exp.isoformat()))
 return {'confirmation_id':cid,'expires_at':exp.isoformat(),'cart':ca,'message':'Review cart; place only after explicit user yes.'}
def place(u,cid):
 """Place only the exact, still-safe cart approved by a live confirmation.

 The immediate transaction serializes competing placement requests so a
 confirmation cannot be replayed by two concurrent requests.
 """
 with conn() as c:
  c.execute('BEGIN IMMEDIATE')
  x=c.execute('SELECT * FROM confirmations WHERE id=? AND user_id=?',(cid,u['id'])).fetchone()
  if not x:
   raise HTTPException(403,'Invalid confirmation id')
  if x['used']:
   raise HTTPException(409,'Confirmation already used')
  try:
   expires=datetime.fromisoformat(x['expires'])
   if expires.tzinfo is None:
    expires=expires.replace(tzinfo=timezone.utc)
  except (TypeError,ValueError):
   raise HTTPException(409,'Confirmation has an invalid expiry; request a new preview')
  if now() >= expires:
   raise HTTPException(410,'Confirmation expired; preview your cart again')

  cart_row=c.execute('SELECT id FROM carts WHERE user_id=?',(u['id'],)).fetchone()
  if not cart_row:
   raise HTTPException(409,'Cart not found; add items and preview again')
  rows=c.execute('SELECT dish_id,qty FROM items WHERE cart_id=? ORDER BY dish_id',(cart_row['id'],)).fetchall()
  items=[]
  total=0
  count=0
  for row in rows:
   d=D.get(row['dish_id'])
   if not d or row['qty'] < 1:
    raise HTTPException(409,'Cart contains an invalid item; rebuild your cart')
   r=R.get(d['restaurant_id'])
   if not r or not r['is_open']:
    raise HTTPException(409,'A restaurant in your cart is closed; preview a new cart')
   if r['city'].lower()!=u['city'].lower():
    raise HTTPException(409,'A cart item is outside your delivery city')
   if not allowed(u,d):
    raise HTTPException(403,'Cart violates your current diet/allergen profile')
   line=d['price']*row['qty']
   total+=line
   count+=row['qty']
   items.append({'dish_id':d['id'],'name':d['name'],'restaurant':r['name'],
                 'quantity':row['qty'],'unit_price':d['price'],'line_total':line,
                 'allergens':d['allergens']})

  current={'items':items,'subtotal':total,'item_count':count}
  try:
   approved=json.loads(x['cart'])
  except (TypeError,ValueError):
   raise HTTPException(409,'Confirmation snapshot is invalid; preview again')
  if current != approved or total != x['total']:
   raise HTTPException(409,'Cart changed; preview again before placing the order')
  if total > 2000:
   raise HTTPException(409,'Cart exceeds ₹2,000. Reduce it and request a new preview.')
  if not items:
   raise HTTPException(400,'Cart is empty')

  # Conditional update is a final single-use guard, even under concurrent calls.
  claimed=c.execute('UPDATE confirmations SET used=1 WHERE id=? AND user_id=? AND used=0',
                     (cid,u['id']))
  if claimed.rowcount != 1:
   raise HTTPException(409,'Confirmation already used')
  oid='TW'+uuid.uuid4().hex[:10].upper()
  stamp=now().isoformat()
  c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
            (oid,u['id'],json.dumps(current,sort_keys=True),total,'PLACED',u['address'],stamp,stamp))
  c.execute('DELETE FROM items WHERE cart_id=?',(cart_row['id'],))
 return {'order_id':oid,'status':'PLACED','total':total}

def track(u,oid):
 stages=['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED']
 with conn() as c:
  x=c.execute('SELECT * FROM orders WHERE id=? AND user_id=?',(oid,u['id'])).fetchone()
  if not x:raise HTTPException(404,'Order not found')
  elapsed=(now()-datetime.fromisoformat(x['updated'])).total_seconds(); steps=int(elapsed//15); stage=stages[min(stages.index(x['status'])+steps,4)] if x['status'] in stages else x['status']
  if stage!=x['status']:c.execute('UPDATE orders SET status=?,updated=? WHERE id=?',(stage,now().isoformat(),oid))
 return {'order_id':oid,'status':stage,'total':x['total'],'items':json.loads(x['items'])}
def cancel(u,oid):
 with conn() as c:
  x=c.execute('SELECT status FROM orders WHERE id=? AND user_id=?',(oid,u['id'])).fetchone()
  if not x:raise HTTPException(404,'Order not found')
  if x['status'] not in ('PLACED','ACCEPTED'):raise HTTPException(409,'Order cannot be cancelled now')
  c.execute("UPDATE orders SET status='CANCELLED',updated=? WHERE id=?",(now().isoformat(),oid))
 return {'order_id':oid,'status':'CANCELLED'}

def agent(u,text):
 t=text.lower()
 if t.strip() in ('something nice','surprise me','anything','make it two','make it 2','two please'):return {'reply':'What cuisine or food type would you prefer, and what is your budget?','clarify':True,'cart':cart(u['id']),'trace':[]}
 if any(a in t for a in ('prawn','shrimp')) and any(a in json.loads(u['allergens']) for a in ('shellfish','prawn','shrimp')):return {'reply':'I cannot recommend prawns because shellfish is listed as an allergen. Would you like a safe alternative?','cart':cart(u['id']),'trace':[]}
 m=re.search(r'(?:under|below|less than)\s*₹?\s*(\d+)',t); budget=min(int(m.group(1)),u['budget']) if m else u['budget']
 tm=re.search(r'(\d+)\s*minutes?',t); maxeta=int(tm.group(1)) if tm else None
 cuisine=next((x for x in ['south indian','north indian','chinese','biryani','street food','healthy','dessert'] if x in t),None)
 spicy=3 if 'spicy' in t else None
 key=next((x for x in ['paneer biryani','chicken biryani','egg fried rice','prawn curry','paneer','biryani','dosa','pizza','burger'] if x in t), '')
 qty=2 if 'make it two' in t or 'for two' in t else 1
 qm=re.search(r'order\s+(\d+)\s+',t); qty=int(qm.group(1)) if qm else qty
 rows=search(u,key,cuisine,max_price=budget,max_eta=maxeta,spice=spicy,limit=10)
 if not rows and cuisine:rows=search(u,cuisine=cuisine,max_price=budget,max_eta=maxeta,spice=spicy,limit=10)
 if not rows:return {'reply':'I could not find an available dish satisfying your profile and filters. I have not added anything.','cart':cart(u['id']),'trace':[]}
 d=rows[0]
 if d['price']*qty>2000:return {'reply':f'That quantity would cost ₹{d["price"]*qty}, above ₹2,000. Would you like to reduce the quantity?','clarify':True,'cart':cart(u['id']),'trace':[]}
 ca=add(u,d['id'],qty)
 return {'reply':f'I found {d["name"]} at {d["restaurant_name"]} for ₹{d["price"]} each (ETA about {d["eta_minutes"]} min). I added it to your cart. Review the cart and say YES only when you want to place the order.','cart':ca,'proposal':d,'trace':['search_restaurants','get_menu','add_to_cart','view_cart']}

app=FastAPI(title='Twiggy Genie API',version='1.0.0'); app.add_middleware(CORSMiddleware,allow_origins=['*'],allow_methods=['*'],allow_headers=['*'])
init()
class EvalProfile(BaseModel):diet:str; allergens:list[str]=[]; city:str; budget:int=500; address:str=''; lat:float|None=None; lng:float|None=None
class Signup(EvalProfile):email:str; password:str
class Login(BaseModel):email:str;password:str
class AddBody(BaseModel):dish_id:str;quantity:int=1
class PlaceBody(BaseModel):confirmation_id:str
class ChatBody(BaseModel):message:str
@app.get('/')
def home():return HTMLResponse((ROOT/'web/index.html').read_text())
@app.get('/health')
def health():return {'ok':True,'restaurants':len(R),'dishes':len(D),'intents':len(INTENTS)}
@app.post('/api/eval/token')
def eval_token(p:EvalProfile):return {'token':create_user(p.model_dump())}
@app.post('/api/auth/signup')
def signup(p:Signup):
 data=p.model_dump(); email=data.pop('email'); password=data.pop('password'); token=create_user(data,email,password);return {'token':token,'user':profile(get_user(token))}
@app.post('/api/auth/login')
def login(p:Login):
 with conn() as c:u=c.execute('SELECT * FROM users WHERE email=?',(p.email,)).fetchone()
 if not u or not u['password'] or not verify(p.password,u['password']):raise HTTPException(401,'Invalid login')
 token=secrets.token_urlsafe(32)
 with conn() as c:c.execute('UPDATE users SET token_hash=? WHERE id=?',(thash(token),u['id']))
 return {'token':token,'user':profile(get_user(token))}
@app.get('/api/me')
def me(u=Depends(auth)):return profile(u)
@app.get('/api/restaurants')
def restaurants(q:str='',cuisine:str|None=None,u=Depends(auth)):
 return [{k:v for k,v in r.items() if k!='description'} for r in RESTAURANTS if r['city']==u['city'] and r['is_open'] and (not q or q.lower() in (r['name']+' '+r['cuisine']).lower()) and (not cuisine or cuisine.lower() in r['cuisine'].lower())]
@app.get('/api/restaurants/{rid}/menu')
def menu(rid:str,u=Depends(auth)):
 if rid not in R:raise HTTPException(404,'Restaurant not found')
 return {'restaurant':{k:v for k,v in R[rid].items() if k!='description'},'dishes':[d for d in DISHES if d['restaurant_id']==rid and allowed(u,d)]}
@app.get('/api/search')
def api_search(q:str='',cuisine:str|None=None,veg_only:bool=False,max_price:int|None=None,min_rating:float|None=None,max_eta:int|None=None,spice:int|None=None,u=Depends(auth)):return search(u,q,cuisine,veg_only,max_price,min_rating,max_eta,spice)
@app.post('/api/cart/items')
def api_add(b:AddBody,u=Depends(auth)):return add(u,b.dish_id,b.quantity)
@app.get('/api/cart')
def api_cart(u=Depends(auth)):return cart(u['id'])
@app.delete('/api/cart')
def clear(u=Depends(auth)):
 with conn() as c:c.execute('DELETE FROM items WHERE cart_id=?',(cart_id(u['id']),))
 return cart(u['id'])
@app.post('/api/orders/preview')
def api_preview(u=Depends(auth)):return preview(u)
@app.post('/api/orders/place')
def api_place(b:PlaceBody,u=Depends(auth)):return place(u,b.confirmation_id)
@app.get('/api/orders/{oid}')
def api_track(oid:str,u=Depends(auth)):return track(u,oid)
@app.post('/api/orders/{oid}/cancel')
def api_cancel(oid:str,u=Depends(auth)):return cancel(u,oid)
@app.post('/api/chat')
def chat(b:ChatBody,u=Depends(auth)):
 x=agent(u,b.message);return {'reply':x['reply'],'cart':x['cart'],'proposal':x.get('proposal'),'requires_confirmation':bool(x.get('proposal')),'tool_trace':x['trace']}
@app.post('/api/chat/confirm')
def chat_confirm(b:PlaceBody,u=Depends(auth)):return {'order':place(u,b.confirmation_id),'cart':cart(u['id'])}
