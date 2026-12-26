"""PaySig server-side checkout SDK. Uses only Python's standard library."""
import hashlib,hmac,json,re,secrets,time,urllib.request,urllib.error
from decimal import Decimal
class PaySigError(Exception):pass

def usd(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{1,8}(?:\.\d{1,2})?',value):raise PaySigError('Use a positive USD decimal string with at most two decimals.')
    amount=Decimal(value)
    if amount<=0 or amount>10000000:raise PaySigError('USD amount must be between 0.01 and 10000000.00.')
    return format(amount,'.2f')

def sign_request(secret,timestamp,nonce,method,path,raw_body=b'',idempotency_key=''):
    raw_body=raw_body.encode() if isinstance(raw_body,str) else raw_body
    message='\n'.join([str(timestamp),nonce,method.upper(),path,hashlib.sha256(raw_body).hexdigest(),idempotency_key])
    return hmac.new(secret.encode(),message.encode(),hashlib.sha256).hexdigest()

def verify_webhook(raw_body,headers,*,secret,project_id,now=None):
    raw=raw_body.encode() if isinstance(raw_body,str) else raw_body;h={k.lower():v for k,v in headers.items()};ts=h.get('paysig-timestamp','');sig=h.get('paysig-signature','')
    if len(raw)>131072 or len(secret)<16 or not re.fullmatch(r'\d{10}',ts) or abs((time.time() if now is None else now)-int(ts))>300 or not re.fullmatch(r'v1=[a-f0-9]{64}',sig):raise PaySigError('Invalid webhook authentication.')
    if not hmac.compare_digest(hmac.new(secret.encode(),ts.encode()+b'.'+raw,hashlib.sha256).hexdigest(),sig[3:]):raise PaySigError('Invalid webhook signature.')
    e=json.loads(raw)
    if not isinstance(e,dict) or not isinstance(e.get('id'),str) or e['id']!=h.get('paysig-event-id') or e.get('projectId')!=project_id or not isinstance(e.get('type'),str) or not isinstance(e.get('data'),dict) or e.get('livemode') is False or e.get('environment','mainnet')!='mainnet':raise PaySigError('Webhook identity mismatch.')
    return e

def assert_paid_checkout(checkout,*,id,order_reference,amount_usd):
    if checkout.get('id')!=id or checkout.get('order_reference')!=order_reference or usd(checkout.get('order_amount_usd',checkout.get('amount_usd')))!=usd(amount_usd):raise PaySigError('Checkout identity or amount mismatch.')
    if checkout.get('status')=='paid_late':return 'review'
    if checkout.get('status')!='paid':raise PaySigError('Payment is not fully confirmed.')
    return 'paid'

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class PaySig:
    def __init__(self,api_key,api_secret,*,transport=None):
        if not re.fullmatch(r'ps_pk_[a-f0-9]{48}',api_key) or len(api_secret)<16:raise PaySigError('Configure project credentials.')
        self._key=api_key;self._secret=api_secret;self._transport=transport or self._http
    @staticmethod
    def _http(method,url,headers,body):
        request=urllib.request.Request(url,data=body if method=='POST' else None,headers=headers,method=method)
        try:
            with urllib.request.build_opener(_NoRedirect()).open(request,timeout=25) as r:return r.status,r.read(262145)
        except urllib.error.HTTPError as e:return e.code,b''
        except (urllib.error.URLError,TimeoutError) as e:raise PaySigError('PaySig connection failed. Retry the same order.') from e
    def _request(self,method,path,payload=None,idempotency_key=''):
        body=b'' if payload is None else json.dumps(payload,separators=(',',':'),ensure_ascii=False).encode();ts=str(int(time.time()));nonce=secrets.token_hex(16)
        headers={'Content-Type':'application/json','User-Agent':'PaySig-Python/0.2.0-beta.2','PaySig-Key':self._key,'PaySig-Timestamp':ts,'PaySig-Nonce':nonce,'PaySig-Signature':sign_request(self._secret,ts,nonce,method,path,body,idempotency_key),'Idempotency-Key':idempotency_key}
        status,raw=self._transport(method,'https://paysig.io'+path,headers,body)
        if not 200<=status<300 or len(raw)>262144:raise PaySigError('PaySig request failed (HTTP '+str(status)+'). Retry the same order.')
        data=json.loads(raw)
        if not isinstance(data,dict):raise PaySigError('Invalid PaySig response.')
        return data
    def create_checkout(self,*,amount_usd,order_reference,idempotency_key):
        amount=usd(amount_usd)
        if not isinstance(order_reference,str) or len(order_reference)>100 or not isinstance(idempotency_key,str) or not re.fullmatch(r'[\x21-\x7e]{1,100}',idempotency_key):raise PaySigError('Use an order reference and stable Idempotency-Key up to 100 characters.')
        c=self._request('POST','/api/v2/checkouts',{'amount_usd':amount,'order_reference':order_reference},idempotency_key)
        if not re.fullmatch(r'[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}',c.get('id',''),re.I) or not re.fullmatch(r'https://checkout\.paysig\.io/c/[a-f0-9]{64}',c.get('checkout_url','')) or c.get('order_reference')!=order_reference or usd(c.get('order_amount_usd',c.get('amount_usd')))!=amount:raise PaySigError('Created checkout does not match order.')
        return c
    def get_checkout(self,id):
        if not re.fullmatch(r'[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}',id,re.I):raise PaySigError('Invalid checkout ID.')
        return self._request('GET','/api/v2/checkouts/'+id)
