"""Official MCP Python SDK server; Streamable HTTP at /mcp (port 8001 by default)."""
from mcp.server.fastmcp import FastMCP, Context
try:
    from mcp.server.fastmcp.utilities import get_http_request
except ImportError:
    get_http_request = None
from app.core import get_user, search, R, D, allowed, add, cart, preview, place, track, cancel
mcp=FastMCP('Twiggy Genie',stateless_http=True,json_response=True,host='0.0.0.0',port=8001)
def user(ctx:Context):
    auth=''
    # Prefer the SDK's request-context helper; fallback supports SDK builds that
    # expose the Starlette Request directly on Context.request_context.
    try:
        request=get_http_request() if get_http_request else None
        if request is not None: auth=request.headers.get('authorization','')
    except Exception: pass
    if not auth:
        try: auth=ctx.request_context.request.headers.get('authorization','')
        except Exception: pass
    token=auth.split(' ',1)[1] if auth.lower().startswith('bearer ') else None
    if not token: raise ValueError('Bearer token required')
    try:return get_user(token)
    except Exception:raise ValueError('Invalid bearer token')
@mcp.tool()
def search_restaurants(ctx:Context,query:str='',cuisine:str='',min_rating:float=0,max_price:int=500,max_eta:int=90)->list[dict]:
    """Search open restaurants in the authenticated user's city; results respect diet and allergens."""
    u=user(ctx); rows=search(u,query,cuisine or None,max_price=max_price,min_rating=min_rating or None,max_eta=max_eta)
    groups={}
    for d in rows:
        rid=d['restaurant_id']; groups.setdefault(rid,{'id':rid,'name':R[rid]['name'],'city':R[rid]['city'],'cuisine':R[rid]['cuisine'],'rating':R[rid]['rating'],'matching_dishes':[]})
        groups[rid]['matching_dishes'].append({'id':d['id'],'name':d['name'],'price':d['price'],'eta_minutes':d['eta_minutes'],'spice_level':d['spice_level']})
    return list(groups.values())
@mcp.tool()
def get_menu(ctx:Context,restaurant_id:str)->dict:
    """Get the selected restaurant's menu, filtered by the user's profile."""
    u=user(ctx)
    if restaurant_id not in R:raise ValueError('Restaurant not found')
    return {'restaurant':{k:v for k,v in R[restaurant_id].items() if k!='description'},'dishes':[d for d in D.values() if d['restaurant_id']==restaurant_id and allowed(u,d)]}
@mcp.tool()
def add_to_cart(ctx:Context,dish_id:str,quantity:int=1)->dict:
    """Add a dish; the backend enforces diet, allergen, city and open-restaurant rules."""
    return add(user(ctx),dish_id,quantity)
@mcp.tool()
def view_cart(ctx:Context)->dict:
    """View the authenticated user's cart."""
    return cart(user(ctx)['id'])
@mcp.tool()
def preview_order(ctx:Context)->dict:
    """Validate cart and return a single-use confirmation id, expiring in five minutes."""
    return preview(user(ctx))
@mcp.tool()
def place_order(ctx:Context,confirmation_id:str)->dict:
    """Place only the exact unchanged cart linked to a valid, unexpired preview confirmation."""
    return place(user(ctx),confirmation_id)
@mcp.tool()
def track_order(ctx:Context,order_id:str)->dict:
    """Track an order owned by the authenticated user."""
    return track(user(ctx),order_id)
@mcp.tool()
def cancel_order(ctx:Context,order_id:str)->dict:
    """Cancel an owned order only while PLACED or ACCEPTED."""
    return cancel(user(ctx),order_id)
if __name__=='__main__':
    import uvicorn
    uvicorn.run(mcp.streamable_http_app(),host='0.0.0.0',port=8001)
