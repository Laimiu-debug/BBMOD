from bs4 import BeautifulSoup
from django.test import TestCase, override_settings


@override_settings(ADSENSE_CLIENT='ca-pub-1234567890123456', ADSENSE_GUIDE_SLOT='0123456789')
class GuideAdTests(TestCase):
    def test_one_unit_after_the_guide_has_a_fresh_nonce_for_every_script(self):
        page = self.client.get('/guide/')
        self.assertEqual(page.status_code, 200)
        html = BeautifulSoup(page.content, 'html.parser')
        slots = html.select('ins.adsbygoogle')
        self.assertEqual(len(slots), 1)
        self.assertIs(slots[0].find_parent('aside'), html.article.find_next_sibling('aside'))
        self.assertEqual(slots[0]['data-ad-slot'], '0123456789')
        self.assertEqual(slots[0]['data-ad-client'], 'ca-pub-1234567890123456')
        self.assertEqual(len(html.select('script[src*="adsbygoogle.js"]')), 1)
        nonce = html.select_one('script[src*="adsbygoogle.js"]')['nonce']
        self.assertTrue(all(script.get('nonce') == nonce for script in html.select('script')))
        self.assertIn(f"'nonce-{nonce}'", page['Content-Security-Policy'])
        self.assertNotIn(nonce, self.client.get('/guide/')['Content-Security-Policy'])
        self.assertIn('no-store', page['Cache-Control'])

    def test_site_verification_works_even_before_a_unit_is_created(self):
        with self.settings(ADSENSE_GUIDE_SLOT=''):
            record = self.client.get('/ads.txt')
            self.assertEqual(record.status_code, 200)
            self.assertTrue(record['Content-Type'].startswith('text/plain'))
            self.assertEqual(record.content, b'google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0\n')
            self.assert_default_guide()

    def test_incomplete_or_invalid_configuration_never_loads_the_unit(self):
        for publisher in ('', 'pub-1234567890123456', 'ca-pub-wrong'):
            with self.subTest(publisher=publisher), self.settings(ADSENSE_CLIENT=publisher):
                self.assertEqual(self.client.get('/ads.txt').status_code, 404)
                self.assert_default_guide()
        with self.settings(ADSENSE_GUIDE_SLOT='invalid'):
            self.assert_default_guide()

    def test_other_pages_keep_the_original_script_policy(self):
        for path in ('/', '/downloads/', '/login/', '/privacy/', '/guide/missing/'):
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertEqual(page.status_code, 404 if path == '/guide/missing/' else 200)
                self.assertNotIn(b'adsbygoogle', page.content)
                self.assertIn("script-src 'self';", page['Content-Security-Policy'])

    def assert_default_guide(self):
        page = self.client.get('/guide/')
        self.assertContains(page, '回到目录')
        self.assertNotContains(page, 'adsbygoogle')
        self.assertNotContains(page, 'class="guide-ad"')
        self.assertIn("script-src 'self';", page['Content-Security-Policy'])
