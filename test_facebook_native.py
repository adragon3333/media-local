"""Regressions for wrong-video selection, protected/segmented streams and transfers."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import facebook_native as fb


class NativeFacebookTests(unittest.TestCase):
    def test_provider_only_runs_after_native_failure(self):
        expected = {'id': '123', 'formats': [{'url': 'native'}]}
        with patch('platforms.get_response', side_effect=RuntimeError('no HTML')), \
                patch('facebook_browser.extract_public_facebook', return_value=expected), \
                patch('facebook_provider.extract_fdown') as provider:
            self.assertEqual(fb.extract_facebook('https://www.facebook.com/reel/123'), expected)
            provider.assert_not_called()
        with patch('platforms.get_response', side_effect=RuntimeError('no HTML')), \
                patch('facebook_browser.extract_public_facebook', side_effect=ValueError('no stream')), \
                patch('facebook_provider.extract_fdown', return_value=expected) as provider:
            self.assertEqual(fb.extract_facebook('https://www.facebook.com/reel/123'), expected)
            provider.assert_called_once_with('https://www.facebook.com/reel/123', '123')

    def test_provider_host_scope(self):
        from facebook_provider import provider_url
        self.assertIsNotNone(provider_url('https://fdown.vn/media/stream/token'))
        self.assertIsNone(provider_url('https://dl.fdown.vn/s/token'))
        self.assertIsNotNone(provider_url('https://dl.fdown.vn/s/token', redirected=True))
        self.assertIsNone(provider_url('https://fdown.vn.evil.example/media/stream/token'))

    def test_recommendation_cannot_satisfy_requested_video(self):
        document = {'id': '123', 'related': {'id': '456', 'browser_native_hd_url': 'https://video.fbcdn.net/other.mp4'}}
        self.assertIsNone(fb.parse_documents([document], '123', 'https://www.facebook.com/reel/123'))

    def test_nested_json_and_exact_id_preserve_signed_url(self):
        document = {'payload': json.dumps({'id': '123', 'videoDeliveryLegacyFields':
            {'id': '123', 'browser_native_hd_url': 'https://video.fbcdn.net/right.mp4?a=1&b=2'}})}
        result = fb.parse_documents([document], '123', 'https://www.facebook.com/reel/123')
        self.assertEqual(result['formats'][0]['url'], 'https://video.fbcdn.net/right.mp4?a=1&b=2')
        self.assertTrue(result['_facebook_native'])

    def test_foreign_delivery_id_is_not_inherited(self):
        document = {'id': '123', 'videoDeliveryLegacyFields':
            {'id': '456', 'browser_native_hd_url': 'https://video.fbcdn.net/wrong.mp4'}}
        self.assertIsNone(fb.parse_documents([document], '123', 'https://www.facebook.com/reel/123'))

    def test_drm_and_segment_templates_are_not_whole_files(self):
        xml = '''<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"><Period>
        <AdaptationSet mimeType="video/mp4"><ContentProtection schemeIdUri="urn:uuid:test"/>
        <Representation id="protected"><BaseURL>https://video.fbcdn.net/protected.mp4</BaseURL></Representation></AdaptationSet>
        <AdaptationSet mimeType="video/mp4"><SegmentTemplate media="$Number$.m4s"/>
        <Representation id="segments"><BaseURL>https://video.fbcdn.net/</BaseURL></Representation></AdaptationSet>
        <AdaptationSet mimeType="audio/mp4"><Representation id="audio" codecs="mp4a.40.2" bandwidth="128000">
        <BaseURL>https://video.fbcdn.net/audio.mp4?a=1&amp;b=2</BaseURL><SegmentBase indexRange="0-99"/>
        </Representation></AdaptationSet></Period></MPD>'''
        formats = fb.manifest_formats(xml)
        self.assertEqual(len(formats), 1)
        self.assertEqual(formats[0]['vcodec'], 'none')
        self.assertEqual(formats[0]['url'], 'https://video.fbcdn.net/audio.mp4?a=1&b=2')

    def test_media_hosts_are_exact_domain_matches(self):
        for url in ['http://video.fbcdn.net/a', 'https://fbcdn.net.evil.example/a', 'https://user@video.fbcdn.net/a']:
            self.assertIsNone(fb.media_url(url))

    def test_cancelled_transfer_never_leaves_partial_media(self):
        class Response:
            url = 'https://video.fbcdn.net/a.mp4'
            headers = {'Content-Type': 'video/mp4', 'Content-Length': '8'}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def iter_content(self, size): yield b'1234'; yield b'5678'
        info = {'id': '123', 'formats': [{'format_id': 'v', 'url': Response.url, 'ext': 'mp4'}]}
        checks = iter([False, False, True])
        with tempfile.TemporaryDirectory() as folder, patch('platforms.get_response', return_value=Response()):
            with self.assertRaisesRegex(RuntimeError, 'Đã dừng'):
                fb.download(info, 'v', Path(folder), 'mp4', lambda **v: None, lambda: next(checks))
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
