import re
import secrets

from django.conf import settings
from django.http import Http404, HttpResponse
from django.template.response import TemplateResponse
from django.views.decorators.http import require_safe


def publisher_id():
    client = settings.ADSENSE_CLIENT
    return client if re.fullmatch(r'ca-pub-[0-9]{16}', client) else ''


@require_safe
def ads_txt(request):
    client = publisher_id()
    if not client:
        raise Http404
    return HttpResponse(
        f"google.com, {client.removeprefix('ca-')}, DIRECT, f08c47fec0942fa0\n",
        content_type='text/plain; charset=utf-8',
    )


@require_safe
def beginner_guide(request):
    response = TemplateResponse(request, 'guide_page.html', {'track_visit': True})
    client = publisher_id()
    slot = settings.ADSENSE_GUIDE_SLOT
    if client and re.fullmatch(r'[0-9]+', slot):
        nonce = secrets.token_urlsafe(24)
        response.context_data['guide_ad'] = {'client': client, 'slot': slot, 'nonce': nonce}
        # AdSense loads additional resources dynamically. Trust only scripts descended
        # from a nonce-bearing tag on this response, and keep the site's default CSP elsewhere.
        response['Content-Security-Policy'] = (
            "default-src 'self'; "
            f"script-src 'nonce-{nonce}' 'strict-dynamic' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline' https:; img-src 'self' https: data:; "
            "connect-src 'self' https:; frame-src https:; font-src 'self' https: data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
    return response
