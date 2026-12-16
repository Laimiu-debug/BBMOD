from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connections, close_old_connections, OperationalError
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from .models import SiteVisitor, TrafficDay, VisitorSignal
from .visitors import COOKIE, TOTAL_KEY, _interact, _page, record_visit, traffic_summary


class TrafficTests(TestCase):
    def setUp(self):
        cache.delete(TOTAL_KEY)
        self.addCleanup(cache.delete, TOTAL_KEY)

    def post(self, event='view', agent='Mozilla/5.0 Browser', client=None, **headers):
        return (client or self.client).post('/api/v1/visitor/', HTTP_USER_AGENT=agent,
            HTTP_X_BBMOD_VISIT=event, **headers)

    def test_known_crawlers_and_automation_get_no_cookie_or_number(self):
        for ua in ('Mediapartners-Google', 'GoogleOther', 'Mozilla/5.0 (compatible; bingbot/2.0)',
                   'Bytespider', 'Claude-User/1.0', 'meta-externalagent/1.1', 'Slackbot-LinkExpanding 1.0'):
            with self.subTest(ua=ua):
                r = self.post(agent=ua)
                self.assertEqual(r.status_code, 204)
                self.assertNotIn(COOKIE, r.cookies)
        for ua in ('', 'HeadlessChrome/155.1', 'curl/8.1', 'python-requests/1', 'bbmod-check'):
            self.assertEqual(self.post(agent=ua).status_code, 204)
        for header in ({'HTTP_X_BBMOD_AUTOMATION': '1'}, {'HTTP_SEC_PURPOSE': 'prefetch;prerender'},
                       {'HTTP_PURPOSE': 'prefetch'}):
            self.assertEqual(self.post(**header).status_code, 204)
        row = TrafficDay.objects.get()
        self.assertEqual((row.crawlers, row.automated, row.views, row.browsers), (7, 8, 0, 0))
        self.assertEqual(row.excluded_percent, 100)
        self.assertFalse(SiteVisitor.objects.exists())
        self.assertFalse(VisitorSignal.objects.exists())
        # The page and other site functions remain available to these clients.
        self.assertEqual(self.client.get('/', HTTP_USER_AGENT='Googlebot/2.1').status_code, 200)

    def test_ordinary_browsers_and_shared_network_are_not_rejected(self):
        for ua in ('Mozilla/5.0 (Linux; Android 12; CUBOT X50) AppleWebKit/537.36',
                   'Mozilla/5.0 (iPhone) Version/19 Mobile Safari/604.1',
                   'Mozilla/5.0 (Linux; Android) Chrome/139 MicroMessenger/8.0'):
            self.assertEqual(self.post(client=Client(), agent=ua, REMOTE_ADDR='192.0.2.1').status_code, 200)
        row = TrafficDay.objects.get()
        self.assertEqual((row.browsers, row.unconfirmed, row.engaged, row.excluded_percent), (3, 3, 0, 0))

    def test_interaction_promotes_once_without_extra_views_or_user_details(self):
        first = self.post()
        self.assertFalse(first.json()['interacted_today'])
        self.assertEqual(self.post('interaction').status_code, 204)
        self.assertEqual(self.post('interaction').status_code, 204)
        self.assertTrue(self.post().json()['interacted_today'])
        self.post(client=Client())
        self.post(agent='Mediapartners-Google')
        self.post(agent='Chrome-Lighthouse')
        row = TrafficDay.objects.get()
        self.assertEqual((row.reports, row.views, row.browsers, row.engaged, row.unconfirmed), (5, 3, 2, 1, 1))
        self.assertEqual(row.excluded_percent, 40)
        self.assertEqual(SiteVisitor.objects.get(pk=first.json()['visitor_number']).page_views, 2)
        self.assertEqual({f.name for f in VisitorSignal._meta.fields}, {'visitor', 'day', 'interacted'})

    def test_interaction_needs_csrf_and_a_counted_signed_cookie_and_cannot_be_a_bot(self):
        self.assertEqual(self.post('interaction').status_code, 204)
        self.assertEqual(self.post('unexpected').status_code, 400)
        self.assertFalse(TrafficDay.objects.exists())
        self.post()
        csrf = Client(enforce_csrf_checks=True)
        csrf.cookies[COOKIE] = self.client.cookies[COOKIE].value
        self.assertEqual(self.post('interaction', client=csrf).status_code, 403)
        csrf.get('/seeds/')
        header = {'HTTP_X_CSRFTOKEN': csrf.cookies[settings.CSRF_COOKIE_NAME].value}
        self.post('interaction', agent='Googlebot')
        self.post('interaction', HTTP_X_BBMOD_AUTOMATION='1')
        self.client.cookies[COOKIE] = self.client.cookies[COOKIE].value + 'forged'
        self.post('interaction')
        self.assertEqual(TrafficDay.objects.get().engaged, 0)
        self.post('interaction', client=csrf, **header)
        row = TrafficDay.objects.get()
        self.assertEqual((row.reports, row.browsers, row.engaged), (1, 1, 1))

    def test_local_midnight_resets_signals_without_moving_prior_totals(self):
        midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        with patch('django.utils.timezone.now', return_value=midnight - timedelta(seconds=1)):
            number = self.post().json()['visitor_number']
            self.post('interaction')
        with patch('django.utils.timezone.now', return_value=midnight):
            self.post('interaction')  # stale tab cannot create a day
            self.assertEqual(TrafficDay.objects.count(), 1)
            again = self.post().json()
            self.assertEqual(again['visitor_number'], number)
            self.assertFalse(again['interacted_today'])
            today, previous = traffic_summary()['days']
            self.assertEqual((today.engaged, previous.engaged, today.browsers, previous.browsers), (0, 1, 1, 1))
            self.post('interaction')
            self.assertEqual(traffic_summary()['current'].engaged, 1)
            self.assertEqual(VisitorSignal.objects.count(), 1)

    def test_burst_clue_only_includes_unconfirmed_single_page_new_browsers(self):
        now = timezone.now()
        with patch('django.utils.timezone.now', return_value=now):
            self.post()
            self.post(client=Client())
            self.post(client=Client())
            self.assertEqual(traffic_summary()['simultaneous'], 3)
            self.post('interaction')
            self.assertEqual(traffic_summary()['simultaneous'], 2)
            row = TrafficDay.objects.get()
            self.assertEqual((row.crawlers, row.automated, row.browsers), (0, 0, 3))

    def test_legacy_rows_are_not_reclassified_and_the_new_details_stay_private(self):
        record_visit('a' * 32, timezone.now())
        self.assertIsNone(traffic_summary()['current'])
        self.post(agent='Mediapartners-Google')
        self.post()
        self.post('interaction')
        day = timezone.localdate()
        TrafficDay.objects.create(day=day - timedelta(days=7), first_report=timezone.now() - timedelta(days=7),
                                  views=123)
        data = traffic_summary()
        self.assertEqual((data['total'], data['current'].browsers, len(data['days'])), (2, 1, 1))
        self.assertEqual(self.client.get('/manage/').status_code, 302)
        self.assertNotContains(self.client.get('/'), '已识别爬虫')
        self.client.force_login(User.objects.create_superuser('traffic-staff'))
        page = self.client.get('/manage/')
        for phrase in ('有互动的浏览器', '未确认的浏览器', '已识别爬虫', '疑似自动化', '50.0%', '近 7 天'):
            self.assertContains(page, phrase)
        self.assertNotContains(page, 'Mediapartners-Google')
        self.assertNotContains(page, 'data-visitor-welcome')

    def test_failed_accounting_rolls_back_the_whole_view(self):
        with patch('catalog.visitors._increment', side_effect=OperationalError('busy')):
            self.assertEqual(self.post().status_code, 503)
            self.assertEqual(self.post(agent='Googlebot').status_code, 503)
        self.assertFalse(SiteVisitor.objects.exists())
        self.assertFalse(VisitorSignal.objects.exists())
        self.assertFalse(TrafficDay.objects.exists())


class ParallelTrafficTests(TransactionTestCase):
    def test_concurrent_views_and_interactions_deduplicate(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'traffic.sqlite3'
            db = connections['default']
            with closing(sqlite3.connect(path)) as other:
                with db.cursor() as cursor:
                    for model in (SiteVisitor, TrafficDay, VisitorSignal):
                        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=%s",
                                       [model._meta.db_table])
                        other.execute(cursor.fetchone()[0])

            def load(_):
                close_old_connections()
                own = connections['default']
                own.settings_dict = {**own.settings_dict, 'NAME': str(path), 'OPTIONS': {'timeout': 8}}
                try:
                    token = 'b' * 32
                    _page(token, timezone.now())
                    _interact(token, timezone.now())
                finally:
                    own.close()

            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(load, range(12)))
            with closing(sqlite3.connect(path)) as other:
                self.assertEqual(other.execute('SELECT views, browsers, engaged FROM catalog_trafficday').fetchall(),
                                 [(12, 1, 1)])
