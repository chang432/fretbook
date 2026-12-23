"""The one-time purchase that lifts the saved-sheet limit.

Stripe takes the payment on its hosted Checkout page, then calls the webhook
here, which records the purchase in the buyer's Clerk public metadata. Public
metadata is readable by the browser but only writable with the secret key.
"""

import json
import os

import requests
import stripe
from flask import Blueprint, current_app, jsonify, request

from .auth import authenticated_user

purchases = Blueprint('purchases', __name__)
PRICE_CENTS = 500
LIFETIME_PLAN = 'lifetime'
CLERK_USERS = 'https://api.clerk.com/v1/users'
# Delayed payment methods complete checkout unpaid and succeed later.
PAID_EVENTS = ('checkout.session.completed', 'checkout.session.async_payment_succeeded')


class PurchaseError(Exception):
    """Clerk could not be asked about, or told of, a purchase."""


def _clerk(method, path, **kwargs):
    secret = os.environ.get('CLERK_SECRET_KEY')
    if not secret:
        raise PurchaseError('CLERK_SECRET_KEY is not set')
    try:
        response = requests.request(method, f'{CLERK_USERS}/{path}', timeout=5,
                                    headers={'Authorization': f'Bearer {secret}'}, **kwargs)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        raise PurchaseError(str(error)) from error


def has_lifetime(user_id):
    # Asked of Clerk rather than read from the session token, so a purchase
    # counts immediately and needs no custom token claim.
    return (_clerk('GET', user_id).get('public_metadata') or {}).get('plan') == LIFETIME_PLAN


def grant_lifetime(user_id):
    # Clerk merges this into the existing metadata, so repeats are harmless.
    _clerk('PATCH', f'{user_id}/metadata', json={'public_metadata': {'plan': LIFETIME_PLAN}})


def _create_checkout(user_id, origin):
    client = stripe.StripeClient(os.environ['STRIPE_SECRET_KEY'], http_client=stripe.RequestsClient(timeout=10))
    return client.v1.checkout.sessions.create(params={
        'mode': 'payment',
        'line_items': [{'quantity': 1, 'price_data': {
            'currency': 'usd', 'unit_amount': PRICE_CENTS,
            'product_data': {'name': 'Fretbook: unlimited saved sheets'}}}],
        'client_reference_id': user_id,
        # Only a label for this checkout in Stripe's dashboard.
        'integration_identifier': 'fretbook_lifetime_qhzmwtrk',
        'metadata': {'purchase': LIFETIME_PLAN},
        'success_url': f'{origin}/purchase/done',
        'cancel_url': f'{origin}/purchase/cancelled',
    }).url


@purchases.post('/purchase')
def start_purchase():
    claims, error = authenticated_user()
    if error:
        return error
    # Never take money the webhook would be unable to turn into access.
    if not os.environ.get('STRIPE_SECRET_KEY') or not os.environ.get('STRIPE_WEBHOOK_SECRET'):
        return jsonify(error='payments are not configured'), 503
    try:
        if has_lifetime(claims['sub']):
            return jsonify(owned=True)
        # `azp` was checked against the allowed origins during authentication.
        return jsonify(url=_create_checkout(claims['sub'], claims['azp']))
    except (PurchaseError, stripe.StripeError) as failure:
        current_app.logger.error('checkout could not start: %s', failure)
        return jsonify(error='checkout could not be started'), 503


@purchases.post('/stripe/webhook')
def stripe_webhook():
    secret = os.environ.get('STRIPE_WEBHOOK_SECRET')
    if not secret:
        return jsonify(error='payments are not configured'), 503
    payload = request.get_data(cache=False)
    try:
        stripe.Webhook.construct_event(payload, request.headers.get('Stripe-Signature', ''), secret)
        event = json.loads(payload)
    except (ValueError, stripe.SignatureVerificationError):
        return jsonify(error='invalid webhook'), 400

    if event['type'] in PAID_EVENTS:
        session = event['data']['object']
        # The Stripe account may sell other things; only this purchase counts.
        ours = (session.get('metadata') or {}).get('purchase') == LIFETIME_PLAN
        if ours and session.get('payment_status') == 'paid':
            try:
                grant_lifetime(session['client_reference_id'])
            except PurchaseError as failure:
                # An error status makes Stripe deliver the event again later.
                current_app.logger.error('purchase %s not recorded: %s', session.get('id'), failure)
                return jsonify(error='the purchase could not be recorded'), 503
    return jsonify(received=True)
