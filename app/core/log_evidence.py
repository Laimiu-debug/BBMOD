"""Bounded HTML stack evidence shared by support and seed-search reports."""
from html.parser import HTMLParser
import re

MAX_STACK_BLOCKS = 8
MAX_STACK_BLOCK_CHARS = 8000
MAX_STACK_CHARS = 14000


def redact_sensitive_values(text):
    """Hide credentials even when a log ends inside a quoted value or key."""
    text = re.sub(r'-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)',
                  '[私钥已隐藏]', str(text), flags=re.S)
    # Headers can contain several credentials separated by semicolons or spaces.
    text = re.sub(r'''(?im)(\b(?:cookie|set-cookie|authorization|proxy-authorization)\b["']?\s*[:=]\s*)[^\r\n]*''',
                  r'\1[已隐藏]', text)
    text = re.sub(r'\bBearer\s+[^\s<>"\']+', 'Bearer [已隐藏]', text, flags=re.I)
    return re.sub(
        r'''(?ix)(\b(?:password|passwd|token|access_token|refresh_token|secret|api[_-]?key)\b["']?\s*[:=]\s*)(?:"(?:\\[\s\S]|[^"\\])*(?:"|\\?$)|'(?:\\[\s\S]|[^'\\])*(?:'|\\?$)|[^\s,;<>]+)''',
        r'\1[已隐藏]', text)


class _Stacks(HTMLParser):
    def __init__(self, sanitize):
        super().__init__(convert_charrefs=True)
        self.sanitize = sanitize
        self.depth = 0
        self.active = 0
        self.parts = []
        self.stacks = []

    def handle_starttag(self, tag, attrs):
        if tag == 'div':
            self.depth += 1
            if not self.active and 'stacktrace-container' in (dict(attrs).get('class') or '').split():
                self.active = self.depth
                self.parts = []
        if self.active and tag in ('br', 'tr', 'td', 'div'):
            self.handle_data('\n')

    def handle_data(self, text):
        if self.active:
            self.parts.append(text)

    def _finish_block(self):
        # Callers supply an already-bounded log (at most 2 MB). Redact before
        # clipping so a cut cannot remove a credential's identifying prefix.
        block = self.sanitize(''.join(self.parts).strip())
        if len(block) > MAX_STACK_BLOCK_CHARS:
            marker = '\n[该堆栈后续已省略]'
            block = block[:MAX_STACK_BLOCK_CHARS - len(marker)] + marker
        if block:
            self.stacks.append(block)
            self.stacks = self.stacks[-MAX_STACK_BLOCKS:]
        self.active = 0
        self.parts = []

    def handle_endtag(self, tag):
        if tag == 'div':
            if self.active == self.depth and self.active:
                self._finish_block()
            self.depth = max(0, self.depth - 1)

    def finish(self):
        if self.active:
            self._finish_block()
        text = '\n\n'.join(self.stacks)
        if len(text) > MAX_STACK_CHARS:
            marker = '[较早的堆栈内容已省略]\n'
            text = marker + text[-(MAX_STACK_CHARS - len(marker)):]
        return text


def extract_stacks(html_text, sanitize):
    """Read standalone stack containers, including an unfinished final block."""
    parser = _Stacks(sanitize)
    parser.feed(html_text)
    parser.close()
    return parser.finish()
