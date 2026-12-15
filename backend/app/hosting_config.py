"""Explicit production configuration; desktop defaults remain unchanged."""
import os
from urllib.parse import urlsplit

def hosted():return os.environ.get('OMR_HOSTING','').lower()=='true'

def settings():
    if not hosted():return {'hosts':['*'],'origins':['*']}
    hosts=[h.strip() for h in os.environ.get('OMR_ALLOWED_HOSTS','').split(',') if h.strip()]
    origins=[v.strip() for v in os.environ.get('OMR_ALLOWED_ORIGINS','').split(',') if v.strip()]
    if not hosts or any('*' in h or '/' in h or ':' in h for h in hosts):
        raise RuntimeError('Hosting requires explicit OMR_ALLOWED_HOSTS domain names')
    if not origins or any(urlsplit(v).scheme!='https' or not urlsplit(v).hostname or urlsplit(v).path or urlsplit(v).query or urlsplit(v).fragment or urlsplit(v).username for v in origins):
        raise RuntimeError('Hosting requires explicit HTTPS OMR_ALLOWED_ORIGINS, without a path')
    return {'hosts':hosts,'origins':origins}
