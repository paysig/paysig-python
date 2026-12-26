import sys,json,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from paysig import PaySig,PaySigError,usd,sign_request,verify_webhook,assert_paid_checkout
v=json.loads((Path(__file__).parent/'protocol-vectors.json').read_text());headers={'PaySig-Timestamp':v['ts'],'PaySig-Signature':v['webhookSignature'],'PaySig-Event-Id':v['event']['id']}
class SDKTests(unittest.TestCase):
 def test_sign_and_auth(self):
  self.assertEqual(sign_request(v['secret'],v['ts'],v['nonce'],'POST','/api/v2/checkouts',v['body'],v['idem']),v['apiSignature'])
  self.assertEqual(verify_webhook(v['raw'],headers,secret=v['hook'],project_id=v['project'],now=int(v['ts']))['id'],v['event']['id'])
  for raw,h,secret,project,now in [(v['raw']+' ',headers,v['hook'],v['project'],int(v['ts'])),(v['raw'],headers,'wrong-secret-123456',v['project'],int(v['ts'])),(v['raw'],headers,v['hook'],v['checkout'],int(v['ts'])),(v['raw'],headers,v['hook'],v['project'],int(v['ts'])+301),(v['raw'],dict(headers,**{'PaySig-Event-Id':'wrong'}),v['hook'],v['project'],int(v['ts']))]:
   with self.assertRaises(Exception):verify_webhook(raw,h,secret=secret,project_id=project,now=now)
 def test_flow(self):
  calls=[];checkout={'id':v['checkout'],'checkout_url':'https://checkout.paysig.io/c/'+'a'*64,'amount_usd':'25.00','order_reference':'test-1','status':'paid'}
  def transport(*args):calls.append(args);return 200,json.dumps(checkout).encode()
  api=PaySig(v['key'],v['secret'],transport=transport)
  for i in range(2):api.create_checkout(amount_usd='25',order_reference='test-1',idempotency_key='order-1')
  self.assertTrue(all(call[2]['User-Agent'].startswith('PaySig-Python/') for call in calls))
  self.assertEqual(calls[0][2]['Idempotency-Key'],calls[1][2]['Idempotency-Key']);self.assertNotEqual(calls[0][2]['PaySig-Nonce'],calls[1][2]['PaySig-Nonce']);self.assertEqual(json.loads(calls[0][3]),{'amount_usd':'25.00','order_reference':'test-1'})
  api.get_checkout(v['checkout']);self.assertEqual(calls[-1][3],b'');self.assertEqual(assert_paid_checkout(checkout,id=v['checkout'],order_reference='test-1',amount_usd='25'),'paid');checkout['status']='paid_late';self.assertEqual(assert_paid_checkout(checkout,id=v['checkout'],order_reference='test-1',amount_usd='25'),'review');checkout['status']='partially_paid'
  with self.assertRaises(Exception):assert_paid_checkout(checkout,id=v['checkout'],order_reference='test-1',amount_usd='25')
  for transport in [lambda *a:(302,b''),lambda *a:(200,b'x'*262145)]:
   with self.assertRaises(Exception):PaySig(v['key'],v['secret'],transport=transport).get_checkout(v['checkout'])
 def test_money(self):
  self.assertEqual(usd('25'),'25.00')
  for amount in ['0','-1','1.001','10000000.01']:
   with self.assertRaises(Exception):usd(amount)
if __name__=='__main__':unittest.main()

