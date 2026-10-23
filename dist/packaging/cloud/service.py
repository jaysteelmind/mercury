"""Authenticated immutable archive ingestion; run behind HTTPS with a production WSGI server."""
import hashlib
import hmac
from http import HTTPStatus
import os
import re

from common import CHUNK_BYTES, MANIFEST_BYTES, canonical, decode, digest, receipt, validate_manifest
from enrollment import EnrollmentError, add_stores, claim, claim_lab


class HTTPError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class AzureBackend:
    """Conditional immutable writes; each request checks the private device registry."""
    def __init__(self, account, client_id):
        from azure.identity import ManagedIdentityCredential
        from azure.storage.blob import BlobServiceClient
        if not re.fullmatch('[a-z0-9]{3,24}', account): raise ValueError('invalid storage account')
        if not client_id: raise ValueError('managed identity client ID is required')
        self.client = BlobServiceClient(
            'https://' + account + '.blob.core.windows.net',
            credential=ManagedIdentityCredential(client_id=client_id),
            connection_timeout=5, read_timeout=30, retry_total=2,
        )

    def device(self, device):
        return self.registry('devices',device)

    def lab(self, lab):
        return self.registry('labs',lab)

    def registry(self, category, key):
        from azure.core.exceptions import ResourceNotFoundError
        try:
            blob = self.client.get_blob_client('control', category + '/' + key + '.json')
            if blob.get_blob_properties().size > 65536: raise ValueError('device registry is too large')
            return decode(blob.download_blob(max_concurrency=1).readall())
        except ResourceNotFoundError:
            return None

    def blob(self, kind, device, source, category, sha):
        return self.client.get_blob_client(kind, '/'.join(['devices', device, 'stores', source, category, sha]))

    def replace_device(self,device,previous,value):
        from azure.core import MatchConditions
        from azure.core.exceptions import ResourceModifiedError, ResourceNotFoundError, ResourceExistsError
        blob=self.client.get_blob_client('control','devices/'+device+'.json')
        try:
            if previous is None:
                blob.upload_blob(canonical(value),overwrite=False)
                return True
            download=blob.download_blob(max_concurrency=1)
            if download.size>65536: raise ValueError('device registry is too large')
            if decode(download.readall())!=previous: return False
            blob.upload_blob(canonical(value),overwrite=True,etag=download.properties.etag,
                             match_condition=MatchConditions.IfNotModified)
            return True
        except (ResourceModifiedError,ResourceNotFoundError,ResourceExistsError): return False

    def get(self, kind, device, source, category, sha):
        from azure.core.exceptions import ResourceNotFoundError
        try:
            blob = self.blob(kind, device, source, category, sha)
            limit = CHUNK_BYTES if category == 'objects' else MANIFEST_BYTES
            if blob.get_blob_properties().size > limit: raise ValueError('stored object exceeds bound')
            return blob.download_blob(max_concurrency=1).readall()
        except ResourceNotFoundError:
            return None

    def put(self, kind, device, source, category, sha, data):
        from azure.core.exceptions import ResourceExistsError
        from azure.storage.blob import ContentSettings
        try:
            self.blob(kind, device, source, category, sha).upload_blob(
                data, overwrite=False, validate_content=True,
                metadata={'sha256': sha}, max_concurrency=1,
                content_settings=ContentSettings(content_type='application/octet-stream'),
            )
            return True
        except ResourceExistsError:
            return False


class Application:
    def __init__(self, backend):
        self.backend = backend

    def authenticate(self, environ, kind, source):
        auth = environ.get('HTTP_AUTHORIZATION', '')
        match = re.fullmatch(r'Bearer ([a-f0-9]{32})\.([a-f0-9]{64})', auth)
        if not match: raise HTTPError(401, 'authentication required')
        device, secret = match.groups()
        record = self.backend.device(device)
        if (not isinstance(record, dict) or record.get('schema') != 'mercury-cloud-device-v1' or
                record.get('enabled') is not True or not isinstance(record.get('token_sha256'), str) or
                not hmac.compare_digest(record['token_sha256'], digest(secret.encode()))):
            raise HTTPError(401, 'invalid device credential')
        if {'kind': kind, 'store_id': source} not in record.get('stores', []):
            raise HTTPError(403, 'store is not enrolled for this device')
        return device

    def body(self, environ, limit):
        length = environ.get('CONTENT_LENGTH', '')
        if not re.fullmatch('[0-9]{1,12}', length): raise HTTPError(411, 'content length required')
        length = int(length)
        if length > limit: raise HTTPError(413, 'request too large')
        if environ.get('HTTP_CONTENT_ENCODING', environ.get('CONTENT_ENCODING', 'identity')) != 'identity':
            raise HTTPError(415, 'encoded requests are not supported')
        data = environ['wsgi.input'].read(length)
        if len(data) != length: raise HTTPError(400, 'incomplete body')
        return data

    def route(self, environ):
        method, path = environ['REQUEST_METHOD'], environ.get('PATH_INFO', '')
        if method == 'GET' and path == '/healthz': return 200, {'ok': True, 'schema': 'mercury-cloud-v1'}
        if path in {'/v1/enrollment','/v1/enrollment/stores','/v1/enrollment/lab'} and not environ.get('QUERY_STRING'):
            if method!='PUT': raise HTTPError(405,'method not allowed')
            auth=environ.get('HTTP_AUTHORIZATION','')
            if not re.fullmatch(r'Bearer [a-f0-9]{32}\.[a-f0-9]{64}',auth):
                raise HTTPError(401,'authentication required')
            try:
                body=decode(self.body(environ,16384))
                action={'/v1/enrollment':claim,'/v1/enrollment/stores':add_stores,
                        '/v1/enrollment/lab':claim_lab}[path]
                return action(self.backend,auth[7:],body)
            except EnrollmentError as exc: raise HTTPError(exc.status,exc.message)
            except (ValueError,TypeError,UnicodeError): raise HTTPError(400,'invalid enrollment request')
        match = re.fullmatch(r'/v1/stores/(audit|legacy-telemetry)/([A-Za-z0-9][A-Za-z0-9_-]{0,127})/(objects|batches)/([a-f0-9]{64})', path)
        if not match or environ.get('QUERY_STRING'): raise HTTPError(404, 'not found')
        kind, source, category, sha = match.groups()
        device = self.authenticate(environ, kind, source)
        key = (kind, device, source, category, sha)
        if method in {'GET', 'HEAD'}:
            if method == 'GET' and category != 'batches': raise HTTPError(405, 'use administrative restore access')
            data = self.backend.get(*key)
            if data is None: raise HTTPError(404, 'not found')
            if digest(data) != sha: raise HTTPError(409, 'stored digest mismatch')
            if category == 'objects': return 200, {'sha256': sha, 'size': len(data)}
            manifest = validate_manifest(data, kind, source)
            return 200, receipt(device, kind, source, sha, manifest)
        if method != 'PUT': raise HTTPError(405, 'method not allowed')
        data = self.body(environ, CHUNK_BYTES if category == 'objects' else MANIFEST_BYTES)
        if digest(data) != sha: raise HTTPError(422, 'digest mismatch')
        if category == 'batches':
            try: manifest = validate_manifest(data, kind, source)
            except (ValueError, UnicodeError, TypeError): raise HTTPError(422, 'invalid manifest')
            if manifest['previous'] is not None:
                previous = self.backend.get(kind, device, source, 'batches', manifest['previous'])
                if previous is None or digest(previous) != manifest['previous']:
                    raise HTTPError(409, 'previous batch is missing or damaged')
                parent = validate_manifest(previous, kind, source)
                if parent['sequence'] + 1 != manifest['sequence']:
                    raise HTTPError(409, 'batch sequence does not follow parent')
            for item in manifest['files']:
                full = hashlib.sha256()
                for chunk in item['chunks']:
                    content = self.backend.get(kind, device, source, 'objects', chunk['sha256'])
                    if content is None or len(content) != chunk['size'] or digest(content) != chunk['sha256']:
                        raise HTTPError(409, 'batch dependency is missing or damaged')
                    full.update(content)
                if full.hexdigest() != item['sha256']: raise HTTPError(422, 'file digest mismatch')
            response = receipt(device, kind, source, sha, manifest)
        else:
            response = {'sha256': sha, 'size': len(data)}
        created = self.backend.put(*key, data)
        if not created and self.backend.get(*key) != data:
            raise HTTPError(409, 'immutable object conflict')
        return (201 if created else 200), response

    def __call__(self, environ, start_response):
        try:
            status, value = self.route(environ)
        except HTTPError as exc:
            status, value = exc.status, {'error': exc.message}
        except Exception:
            # Request content and credentials must never be included in service logs/errors.
            status, value = 503, {'error': 'archive storage temporarily unavailable'}
        body = canonical(value)
        start_response(str(status) + ' ' + HTTPStatus(status).phrase,
                       [('Content-Type', 'application/json'), ('Cache-Control', 'no-store'),
                        ('Content-Length', str(len(body)))])
        return [b'' if environ.get('REQUEST_METHOD') == 'HEAD' else body]


def production_app():
    return Application(AzureBackend(os.environ['MERCURY_STORAGE_ACCOUNT'], os.environ['AZURE_CLIENT_ID']))
