"""Credential-safe provider diagnostics shared by the worker and API."""

MESSAGES = {
    'temporary': 'Gemini is temporarily unavailable or timed out. Automatic retries were exhausted. No action was taken. Wait briefly, then click Run / resume workflow.',
    'quota': 'Gemini rate or quota limit reached. Check the project quota, then retry this saved ticket. No action was taken.',
    'access': 'Gemini rejected the request. Check the configured API key and model permissions, then restart the API if settings changed.',
    'request': 'Gemini rejected the model or request configuration. Check model availability and the server configuration.',
    'invalid_output': 'Gemini returned an invalid structured response. No action was taken. Retry this saved ticket.',
    'unknown': 'The model worker failed. Review the audit trail and server environment, then retry. No action was taken.',
}

def classify(error):
    from httpx import TimeoutException, TransportError
    code = getattr(error, 'code', None)
    if not isinstance(code, int): code = None
    if code in (500, 502, 503, 504) or isinstance(error, (TimeoutError, TimeoutException, TransportError)):
        reason = 'temporary'
    elif code == 429: reason = 'quota'
    elif code in (401, 403): reason = 'access'
    elif code in (400, 404): reason = 'request'
    elif isinstance(error, ValueError): reason = 'invalid_output'
    else: reason = 'unknown'
    return {'reason': reason, 'status_code': code, 'retryable': reason == 'temporary'}
