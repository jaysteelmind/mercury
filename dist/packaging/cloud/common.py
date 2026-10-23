"""Shared archive wire contract. No Azure dependency is needed on client machines."""
import hashlib
import json
import re

CHUNK_BYTES = 4 * 1024 * 1024
MANIFEST_BYTES = 1024 * 1024
KINDS = {'audit', 'legacy-telemetry'}


class BatchCapacityError(ValueError):
    """A valid export must be retried with fewer complete source records."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')


def decode(data, integers_only=True):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    def invalid(value):
        raise ValueError('non-integer JSON number')
    return json.loads(data, object_pairs_hook=pairs, parse_float=invalid if integers_only else float, parse_constant=invalid)


def hex64(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value) is not None


def store_id(value):
    return isinstance(value, str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,127}', value) is not None


def safe_path(value):
    return (isinstance(value, str) and len(value) <= 1024 and
            re.fullmatch('[A-Za-z0-9_./-]+', value) is not None and
            all(part not in {'', '.', '..'} for part in value.split('/')))


def integer(value, minimum=0):
    return type(value) is int and minimum <= value <= 9223372036854775807


def validate_manifest(data, kind, source):
    value = decode(data)
    keys = {'schema', 'kind', 'store_id', 'sequence', 'previous', 'checkpoint', 'files'}
    if not isinstance(value, dict) or set(value) != keys or canonical(value) != data:
        raise ValueError('manifest must be canonical and use the batch schema')
    if value['schema'] != 'mercury-cloud-batch-v1' or value['kind'] != kind or value['store_id'] != source:
        raise ValueError('manifest identity mismatch')
    if not integer(value['sequence'], 1) or not isinstance(value['checkpoint'], dict):
        raise ValueError('invalid checkpoint or sequence')
    if (value['sequence'] == 1 and value['previous'] is not None) or (value['sequence'] > 1 and not hex64(value['previous'])):
        raise ValueError('invalid previous batch')
    if not isinstance(value['files'], list) or not value['files']:
        raise ValueError('invalid file count')
    if len(value['files']) > 256: raise BatchCapacityError('batch exceeds file limit')
    paths = set()
    count = 0
    for item in value['files']:
        if not isinstance(item, dict) or set(item) != {'path', 'size', 'sha256', 'chunks'}:
            raise ValueError('invalid file descriptor')
        path = item['path']
        if not safe_path(path) or path in paths or not integer(item['size']) or not hex64(item['sha256']):
            raise ValueError('invalid or duplicate file path/digest/size')
        paths.add(path)
        if not isinstance(item['chunks'], list): raise ValueError('invalid chunks')
        size = 0
        for chunk in item['chunks']:
            count += 1
            if count > 4096: raise BatchCapacityError('batch exceeds chunk limit')
            if (not isinstance(chunk, dict) or set(chunk) != {'sha256', 'size'} or
                    not hex64(chunk['sha256']) or not integer(chunk['size'], 1) or chunk['size'] > CHUNK_BYTES):
                raise ValueError('invalid or excessive chunks')
            size += chunk['size']
        if size != item['size']: raise ValueError('file length differs from chunks')
    return value


def receipt(device, kind, source, batch_id, manifest):
    return {'schema': 'mercury-cloud-receipt-v1', 'device_id': device, 'kind': kind,
            'store_id': source, 'batch_id': batch_id, 'sequence': manifest['sequence'],
            'previous': manifest['previous'], 'checkpoint': manifest['checkpoint']}
