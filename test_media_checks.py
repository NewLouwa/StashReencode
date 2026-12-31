import unittest
from unittest.mock import patch
import json
from review_service import compare_media,MediaMismatch

def media(duration=4218.24,width=720,codec="h264",audio="ac3",cover=1):
    return json.dumps(dict(format=dict(duration=str(duration)),streams=[
        dict(codec_type='video',codec_name=codec,width=width,height=480,disposition={'attached_pic':0}),
        dict(codec_type='audio',codec_name=audio),
        dict(codec_type='subtitle',codec_name='dvd_subtitle'),
        dict(index=3,codec_type='video',codec_name='mjpeg',disposition={'attached_pic':cover})]))

pic=b'SHA256:'+b'a'*64+b'\n'
class Checks(unittest.TestCase):
    def test_unchanged_rules(self):
        for reason, changes in [('duration',dict(duration=4218.74)),('dimensions',dict(width=640)),
                             ('codec',dict(codec='h264')),('streams',dict(audio='aac')),('videoCount',dict(cover=0))]:
            with self.subTest(reason=reason),patch('subprocess.check_output',side_effect=[
                    media(),pic,media(**dict({'codec':'hevc'},**changes)),pic*2 if reason=='videoCount' else pic]):
                with self.assertRaises(MediaMismatch) as cm:
                    compare_media('src','copy')
                self.assertEqual(cm.exception.detail['reason'],reason)
                self.assertEqual(str(cm.exception),'tracks')

    def test_small_container_rounding(self):
        with patch('subprocess.check_output',side_effect=[media(),pic,media(codec='hevc',duration=4218.244,cover=0),pic]):
            compare_media('src','copy')

    def test_different_picture(self):
        with patch('subprocess.check_output',side_effect=[media(),pic,media(codec='hevc',cover=0),pic.replace(b'a',b'b')]):
            with self.assertRaises(MediaMismatch) as cm:
                compare_media('src','copy')
            self.assertEqual(cm.exception.detail['reason'],'cover')
