"""Anonymous, persistent browser visitor numbers and aggregate site traffic."""
from datetime import datetime, time, timedelta
import hashlib
import logging
import re
import secrets

from django.conf import settings
from django.core.cache import cache
from django.db import OperationalError, transaction
from django.db.models import Count, F, Max, Min, Q, Sum
from django.db.models.functions import TruncSecond
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import SiteVisitor, TrafficDay, VisitorSignal

COOKIE = 'bbmod_visitor'
COOKIE_SALT = 'bbmod.visitor.v1'
COOKIE_AGE = 365 * 24 * 60 * 60
TOTAL_KEY = 'bbmod-visitor-total'
# This is a reporting filter, not authentication or access control. Never
# save client headers. A single short visit is not evidence of automation.
CRAWLER = re.compile(
    r'(?<!cu)bot\b|crawler|spider|slurp|bingpreview|facebookexternalhit|'
    r'meta-external(?:agent|fetcher)|mediapartners-google|googleother|'
    r'google-inspectiontool|feedfetcher-google|apis-google|google-safety|'
    r'google-site-verification|chatgpt-user|claude-user|perplexity-user|'
    r'yandeximages|baidutranscoder|ia_archiver|archive\.org_bot|linkpreview', re.I)
AUTOMATION = re.compile(
    r'headlesschrome|phantomjs|lighthouse|playwright|puppeteer|selenium|webdriver|'
    r'python-requests|python-urllib|python-httpx|go-http-client|aiohttp|curl/|wget/|'
    r'node-fetch|scrapy|uptime|healthcheck|bbmod-check|pagespeed', re.I)
logger = logging.getLogger(__name__)


def record_visit(token, now):
    digest = hashlib.sha256(token.encode('ascii')).hexdigest()
    # Acquire SQLite's write lock before reading. F() prevents lost increments
    # when a browser opens several tabs at once.
    with transaction.atomic():
        updated = SiteVisitor.objects.filter(token_hash=digest).update(page_views=F('page_views') + 1, last_seen=now)
        if updated:
            visitor = SiteVisitor.objects.get(token_hash=digest)
        else:
            visitor = SiteVisitor.objects.create(token_hash=digest, last_seen=now)
    return visitor


def visitor_total():
    # COUNT(*) scans the table; ids only grow, so extend a periodic count by newer ids.
    latest = SiteVisitor.objects.order_by('-pk').values_list('pk', flat=True).first() or 0
    counted = cache.get(TOTAL_KEY)
    if counted is None or latest < counted[1]:
        data = SiteVisitor.objects.aggregate(total=Count('pk'), latest=Max('pk', default=0))
        counted = (data['total'], data['latest'])
        cache.set(TOTAL_KEY, counted, 300)
    return counted[0] + max(latest - counted[1], 0)


def _excluded_group(request):
    agent = request.headers.get('User-Agent', '').strip()
    if CRAWLER.search(agent):
        return 'crawlers'
    if (not agent or AUTOMATION.search(agent) or request.headers.get('X-BBMOD-Automation') == '1'
            or any('prefetch' in request.headers.get(h, '').lower() or
                   'prerender' in request.headers.get(h, '').lower() for h in ('Purpose', 'Sec-Purpose'))):
        return 'automated'
    return None


def _increment(now, **changes):
    # Call within an atomic block. Write first so concurrent first reports of
    # a local day do not start competing SQLite read-to-write transactions.
    day = timezone.localdate(now)
    updates = {name: F(name) + count for name, count in changes.items()}
    if not TrafficDay.objects.filter(day=day).update(**updates):
        TrafficDay.objects.create(day=day, first_report=now, **changes)


@transaction.atomic
def _page(token, now):
    visitor = record_visit(token, now)
    day = timezone.localdate(now)
    signal, created = VisitorSignal.objects.get_or_create(visitor=visitor, defaults={'day': day})
    first = created or signal.day != day
    if not created and first:
        signal.day = day
        signal.interacted = False
        signal.save(update_fields=['day', 'interacted'])
    _increment(now, views=1, browsers=int(first))
    return visitor, signal.interacted


@transaction.atomic
def _interact(token, now):
    # An interaction can only promote a previously counted browser once today.
    digest = hashlib.sha256(token.encode('ascii')).hexdigest()
    changed = VisitorSignal.objects.filter(visitor__token_hash=digest, day=timezone.localdate(now),
                                           interacted=False).update(interacted=True)
    if changed:
        _increment(now, engaged=1)


@require_POST
def visit(request):
    # Assets, API reads and downloads never call this CSRF-protected endpoint.
    kind = request.headers.get('X-BBMOD-Visit', 'view')
    if kind not in ('view', 'interaction'):
        return HttpResponse(status=400)
    group = _excluded_group(request)
    now = timezone.now()
    try:
        if group:
            if kind == 'view':
                with transaction.atomic():
                    _increment(now, **{group: 1})
            return HttpResponse(status=204)
        token = request.get_signed_cookie(COOKIE, default='', salt=COOKIE_SALT, max_age=COOKIE_AGE)
        valid = re.fullmatch(r'[0-9a-f]{32}', token)
        if kind == 'interaction':
            if valid:
                _interact(token, now)
            return HttpResponse(status=204)
        if not valid:
            token = secrets.token_hex(16)
        visitor, interacted = _page(token, now)
        total = visitor_total()
    except OperationalError:
        logger.warning('Visitor counter temporarily unavailable')
        return JsonResponse({'error': '访客统计暂时不可用'}, status=503)
    response = JsonResponse({'visitor_number': visitor.pk, 'total_visitors': total,
        'interacted_today': interacted, 'greeting': f'欢迎你，第{visitor.pk}位好兄弟'})
    response.set_signed_cookie(COOKIE, token, salt=COOKIE_SALT, max_age=COOKIE_AGE,
        httponly=True, secure=request.is_secure(), samesite='Lax', path='/')
    return response


def traffic_summary():
    today = timezone.localdate()
    midnight = timezone.make_aware(datetime.combine(today, time.min))
    totals = SiteVisitor.objects.aggregate(total=Count('pk'),
        today=Count('pk', filter=Q(last_seen__gte=midnight)),
        new_today=Count('pk', filter=Q(first_seen__gte=midnight)),
        page_views=Sum('page_views', default=0), since=Min('first_seen'))
    days = list(TrafficDay.objects.filter(day__range=(today - timedelta(days=6), today)).order_by('-day'))
    current = days[0] if days and days[0].day == today else None
    # A shared second is a clue only. Never withhold a number or treat it as a bot.
    groups = (SiteVisitor.objects.filter(first_seen__gte=midnight, page_views=1,
              signal__day=today, signal__interacted=False)
              .annotate(second=TruncSecond('first_seen')).values('second')
              .annotate(size=Count('pk')).filter(size__gte=2))
    totals.update(current=current, days=days, signals_since=TrafficDay.objects.aggregate(
        started=Min('first_report'))['started'], simultaneous=groups.aggregate(count=Sum('size', default=0))['count'])
    return totals
