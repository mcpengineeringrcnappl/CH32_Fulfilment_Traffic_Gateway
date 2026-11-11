"""Chapter 32 domain computation; owned by this backend."""
import hashlib
import ipaddress
import json
import re
import statistics
import time
from collections import deque
from datetime import datetime, timezone
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator

def result(summary, facts, allowed=True, patch=None):
    return {'allowed': bool(allowed), 'summary': summary, 'facts': facts, 'proposed_patch': patch or {}}

def evaluate(record, parameters):
    backends = [item for item in record['data']['backends'] if item['healthy'] and (not item['circuit_open'])]
    total = sum((item['weight'] for item in backends))
    key = parameters.get('request_key', 'sample-request-001')
    selected = None
    if total:
        point = int(hashlib.sha256(key.encode()).hexdigest(), 16) % total
        for backend in backends:
            if point < backend['weight']:
                selected = backend['name']
                break
            point -= backend['weight']
    return result('Deterministic weighted selection evaluated using healthy closed-circuit backends.', {'selected_backend': selected, 'eligible_backends': backends, 'request_digest': hashlib.sha256(key.encode()).hexdigest()[:16], 'quota': '60 evaluations per actor per minute', 'retry_policy': 'No automatic non-idempotent retry'}, selected is not None, {'route_selection_reviewed': selected})
