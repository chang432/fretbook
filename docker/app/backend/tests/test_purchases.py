"""The one-time purchase: starting a checkout and recording a paid one."""
import hashlib
import hmac
import json
import time
import unittest
from unittest.mock import patch

import requests

from app import create_app

CLAIMS = {'sub': 'user_alice', 'azp': 'https://fretbook.example'}
SECRET = 'whsec_test'


class Reply:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def json(self):
        return self.body


class PurchasesTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict('os.environ', {'CLERK_SECRET_KEY': 'sk_clerk', 'STRIPE_SECRET_KEY': 'sk_test_x',
                                        'STRIPE_WEBHOOK_SECRET': SECRET})
        clerk = patch('app.purchases.requests.request', return_value=Reply({'public_metadata': {}}))
        auth = patch('app.purchases.authenticated_user', return_value=(CLAIMS, None))
        # Below the SDK, so its real parameter encoding is exercised.
        http = patch('stripe.RequestsClient.request_with_retries',
                     return_value=(json.dumps({'id': 'cs_1', 'object': 'checkout.session', 'url': 'https://pay.example'}), 200, {}))
        env.start()
        self.clerk, self.auth, self.http = clerk.start(), auth.start(), http.start()
        for each in (env, clerk, auth, http):
            self.addCleanup(each.stop)
        self.client = create_app().test_client()

    def webhook(self, kind='checkout.session.completed', secret=SECRET, **overrides):
        session = {'id': 'cs_1', 'object': 'checkout.session', 'payment_status': 'paid',
                   'client_reference_id': 'user_alice', 'metadata': {'purchase': 'lifetime'}, **overrides}
        body = json.dumps({'id': 'evt_1', 'object': 'event', 'type': kind, 'data': {'object': session}})
        now = int(time.time())
        signature = hmac.new(secret.encode(), f'{now}.{body}'.encode(), hashlib.sha256).hexdigest()
        return self.client.post('/api/stripe/webhook', data=body,
                                headers={'Stripe-Signature': f't={now},v1={signature}'}).status_code

    def test_checkout_is_a_single_five_dollar_payment(self):
        self.assertEqual(self.client.post('/api/purchase').json, {'url': 'https://pay.example'})
        sent = str(self.http.call_args)
        for part in ('mode=payment', 'unit_amount]=500', 'client_reference_id=user_alice', 'fretbook.example'):
            self.assertIn(part, sent)

    def test_checkout_is_refused_when_it_should_not_charge(self):
        self.clerk.return_value = Reply({'public_metadata': {'plan': 'lifetime'}})
        self.assertEqual(self.client.post('/api/purchase').json, {'owned': True})
        self.clerk.return_value = Reply({}, 401)
        self.assertEqual(self.client.post('/api/purchase').status_code, 503)
        with patch.dict('os.environ', {'STRIPE_WEBHOOK_SECRET': ''}):
            self.assertEqual(self.client.post('/api/purchase').status_code, 503)
        self.http.assert_not_called()

    def test_paid_webhook_records_the_purchase(self):
        for kind in ('checkout.session.completed', 'checkout.session.async_payment_succeeded'):
            self.clerk.reset_mock()
            self.assertEqual(self.webhook(kind), 200)
            self.assertEqual(self.clerk.call_args.args, ('PATCH', 'https://api.clerk.com/v1/users/user_alice/metadata'))
            self.assertEqual(self.clerk.call_args.kwargs['json'], {'public_metadata': {'plan': 'lifetime'}})

    def test_other_webhooks_grant_nothing(self):
        self.assertEqual(self.webhook(secret='whsec_forged'), 400)
        self.assertEqual(self.webhook(payment_status='unpaid'), 200)
        self.assertEqual(self.webhook(metadata={}), 200)
        self.assertEqual(self.webhook('checkout.session.expired'), 200)
        self.clerk.assert_not_called()

    def test_stripe_retries_when_clerk_fails(self):
        self.clerk.side_effect = requests.ConnectionError('down')
        self.assertEqual(self.webhook(), 503)


if __name__ == '__main__':
    unittest.main()
