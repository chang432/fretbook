"""Sheets stored in R2: private ones under sheets/<verified Clerk user ID>/,
and read-only public ones under sheets/public/. Clerk user IDs always start
with user_, so no account's prefix can ever be sheets/public/."""

import fcntl
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from functools import wraps

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from flask import Blueprint, Response, current_app, g, jsonify, request

from .auth import authenticated_user
from .purchases import PurchaseError, has_lifetime

sheets = Blueprint('sheets', __name__)
MAX_UPLOAD_BYTES = 512 * 1024
FREE_SHEET_LIMIT = 3
PUBLIC_PREFIX = 'sheets/public/'
NAME = re.compile(r'[a-z0-9]+(?:_[a-z0-9]+)*')
_client = None


def _s3():
    global _client
    if _client is None:
        _client = boto3.client('s3', endpoint_url=os.environ['FRETBOOK_R2_ENDPOINT'], region_name='auto',
                               config=Config(signature_version='s3v4', connect_timeout=3, read_timeout=10))
    return _client


def private(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        claims, error = authenticated_user()
        if error:
            return error
        if not _configured():
            return jsonify(error='the sheets bucket is not configured'), 503
        g.sheet_prefix = f"sheets/{claims['sub']}/"
        g.user_id = claims['sub']
        return f(*args, **kwargs)
    return wrapped


@contextmanager
def _save_lock():
    # The two Gunicorn workers share this container's filesystem. Lock all
    # creates for one user so checking R2 and writing a new key is serialized.
    name = hashlib.sha256(g.sheet_prefix.encode()).hexdigest()
    path = os.path.join(tempfile.gettempdir(), f'fretbook-sheets-{name}.lock')
    with open(path, 'a+', encoding='utf-8') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _sheet_names():
    paginator = _s3().get_paginator('list_objects_v2')
    for page in paginator.paginate(Bucket=_bucket(), Prefix=g.sheet_prefix):
        for item in page.get('Contents', []):
            name = item['Key'][len(g.sheet_prefix):]
            if name.endswith('.json') and NAME.fullmatch(name[:-5]):
                yield name[:-5]


def _sheet_count_at_limit():
    return sum(1 for _ in _sheet_names()) >= FREE_SHEET_LIMIT


def _key(slug):
    return f'{g.sheet_prefix}{slug}.json'


def _configured():
    return bool(os.environ.get('FRETBOOK_NOTES_BUCKET') and os.environ.get('FRETBOOK_R2_ENDPOINT'))


def _bucket():
    return os.environ['FRETBOOK_NOTES_BUCKET']


def _missing(error):
    return error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') == 404 or error.response.get('Error', {}).get('Code') in ('404', 'NoSuchKey', 'NotFound')


def _body():
    body = request.get_data(cache=False)
    try:
        data = json.loads(body)
        valid = (isinstance(data, dict) and data.get('format') == 'fretbook' and data.get('version') == 14
                 and isinstance(data.get('title'), str) and isinstance(data.get('rows'), list) and data['rows']
                 and all(isinstance(row, dict) and isinstance(row.get('columns'), list) for row in data['rows'])
                 and isinstance(data.get('ties'), list) and isinstance(data.get('marks'), list))
        if valid:
            return body
    except (ValueError, UnicodeDecodeError):
        pass
    return None


@sheets.after_request
def no_store(response):
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@sheets.get('/sheets')
@private
def index():
    try:
        return jsonify([{'slug': slug, 'title': slug} for slug in sorted(_sheet_names())])
    except (BotoCoreError, ClientError):
        return jsonify(error='the sheets bucket cannot be reached'), 503


def _read_sheet(key):
    """Serve one stored sheet, or the error a reader should see instead."""
    try:
        body = _s3().get_object(Bucket=_bucket(), Key=key)['Body'].read()
        json.loads(body)
        return Response(body, mimetype='application/json')
    except ClientError as error:
        if _missing(error):
            return jsonify(error='no such sheet'), 404
        return jsonify(error='the sheets bucket cannot be reached'), 503
    except (BotoCoreError, ValueError, UnicodeDecodeError):
        return jsonify(error='the sheet could not be read'), 503


@sheets.get('/sheets/<slug>')
@private
def get_sheet(slug):
    if not NAME.fullmatch(slug):
        return jsonify(error='no such sheet'), 404
    return _read_sheet(_key(slug))


# Public sheets need no sign-in: anyone with the link can read one. They are
# placed in the bucket by hand, so there is no route that writes them.
@sheets.get('/sheets/public/<slug>')
def get_public_sheet(slug):
    if not NAME.fullmatch(slug):
        return jsonify(error='no such sheet'), 404
    if not _configured():
        return jsonify(error='the sheets bucket is not configured'), 503
    return _read_sheet(f'{PUBLIC_PREFIX}{slug}.json')


@sheets.route('/sheets/<slug>', methods=['PUT', 'POST', 'DELETE'])
@private
def write_sheet(slug):
    if not NAME.fullmatch(slug):
        return jsonify(error='invalid sheet name'), 400
    body = None if request.method == 'DELETE' else _body()
    if request.method != 'DELETE' and body is None:
        return jsonify(error='that is not a current Fretbook export'), 400
    try:
        key = _key(slug)
        if request.method == 'DELETE':
            _s3().head_object(Bucket=_bucket(), Key=key)
            _s3().delete_object(Bucket=_bucket(), Key=key)
        elif request.method == 'PUT':
            with _save_lock():
                # Count first: Clerk is only asked once the limit matters.
                if _sheet_count_at_limit() and not has_lifetime(g.user_id):
                    return jsonify(error='Free accounts can save up to 3 sheets. Pay $5 once to save more.', code='sheet_limit'), 403
                _s3().put_object(Bucket=_bucket(), Key=key, Body=body, ContentType='application/json',
                                 CacheControl='private, no-store', IfNoneMatch='*')
        else:
            _s3().put_object(Bucket=_bucket(), Key=key, Body=body, ContentType='application/json',
                             CacheControl='private, no-store', IfMatch='*')
        return jsonify(slug=slug), 201 if request.method == 'PUT' else 200
    except ClientError as error:
        code = error.response.get('ResponseMetadata', {}).get('HTTPStatusCode')
        if request.method == 'PUT' and code in (409, 412):
            return jsonify(error='that name is taken'), 409
        if _missing(error) or (request.method == 'POST' and code == 412):
            return jsonify(error='no such sheet'), 404
        return jsonify(error='the sheet could not be saved'), 503
    except PurchaseError as error:
        current_app.logger.error('purchase lookup failed: %s', error)
        return jsonify(error='your purchase could not be checked, please try again'), 503
    except (BotoCoreError, OSError):
        return jsonify(error='the sheets bucket cannot be reached'), 503
