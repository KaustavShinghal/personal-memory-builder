"""Local credential screening. No network operations."""
import base64
import binascii
import re
BASIC_TOKEN = re.compile(r'(?i)(\bbasic[ \t]+)([A-Za-z0-9+/]{4,4096}={0,2})(?![A-Za-z0-9+/=])')
SECRET_PATTERNS = [
    re.compile(r'(?i)(\bbearer\s+)[\w.+/=-]{6,}'),
    re.compile(r'(?i)(\b(?:proxy[-_ ]?)?authorization[\x22\x27]?\s*[:=]\s*[\x22\x27]?basic[ \t]+)[A-Za-z0-9+/=_-]+'),
    re.compile(r'(?i)(\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqps?|https?)://[^\s:/@]+:)[^\s/@]+(?=@)'),
    re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)'),
    re.compile(r'\b(?:sk-(?:proj-|svcacct-|ant-)?[A-Za-z0-9_-]{18,}|gh[pousr]_[A-Za-z0-9]{20,}|'
               r'github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|'
               r'AIza[A-Za-z0-9_-]{30,}|(?:AKIA|ASIA)[A-Z0-9]{16}|'
               r'SG\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}|'
               r'eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{8,})\b'),
    re.compile(r'(?im)(\b(?:password|passwd|api[_ -]?key|auth[_ -]?token|client[_ -]?secret|'
               r'access[_ -]?token|refresh[_ -]?token|secret[_ -]?key|authorization)[\x22\x27]?\s*[:=]\s*)'
               r'(?:\x22(?:\\[^\r\n]|[^\x22\\\r\n])*(?:\x22|$)|'
               r'\x27(?:\\[^\r\n]|[^\x27\\\r\n])*(?:\x27|$)|[^\s,\x22\x27;]{5,})'),
]


def mask_basic(match):
    """Bare Basic tokens must decode to a printable user:password credential."""
    token=match.group(2)
    try:
        decoded=base64.b64decode(token+'='*((-len(token))%4),validate=True).decode('utf-8')
    except (ValueError,binascii.Error):
        return match.group(0)
    if ':' in decoded and decoded.isprintable():
        return match.group(1)+'[REDACTED]'
    return match.group(0)


def clean(text):
    text = BASIC_TOKEN.sub(mask_basic,text)
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) if pattern.groups else '') + '[REDACTED]', text)
    return text
