"""Run with python3 -m unittest test_review on Linux. No live Stash required."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from review_service import Review, signature


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.r = Review(dict(local=home, media=home, stash='/input', state=home/'state', trash=home/'trash'))
        self.token='a'*32
        (home/self.token).mkdir()
        self.src=home/'one.mp4'
        self.src.write_bytes(b'original')
        self.dst=home/self.token/'one.mkv'
        self.dst.write_bytes(b'copy')
        self.row=dict(id='test', token=self.token, state='pending', scene='1', fid='2',
                      source=str(self.src), copy=str(self.dst), original=signature(self.src),
                      encoded=signature(self.dst), ssim=.995, gain=50)
        self.r.items['test']=self.row
        self.r.scene=lambda s:dict(files=[dict(id='2',path='/input/one.mp4')])

    def test_explicit_and_future_only(self):
        self.assertFalse(self.r.settings['auto'])
        self.assertEqual(self.r.settings['days'],7)
        with patch.object(self.r,'switch') as swap:
            self.r.periodic()
            self.r.process(dict(op='settings',auto='on',days=12,gain=20,target=.99))
            self.row['encoded'][3]=time.time_ns()+1000
            self.r.periodic()
            swap.assert_not_called()
            self.row['token']='b'*32
            self.row['ssim']=.97
            self.r.periodic()
            swap.assert_not_called()
            self.row['ssim']=.995
            self.r.periodic()
            swap.assert_called_once()

    def test_reject_stale_source(self):
        self.src.write_bytes(b'new')
        with self.assertRaises(ValueError):
            self.r.process(dict(op='reject',id='test'))
        self.assertTrue(self.dst.exists())

    def test_manual_empty(self):
        saved=self.r.trash/'test.mp4'
        self.src.rename(saved)
        self.row.update(state='trash',active=str(self.dst),expires=time.time()+3600,
                        binSig=signature(saved),activeSig=signature(self.dst))
        self.r.event(self.row,'trash')
        self.r.gql=lambda q: None
        req=dict(op='empty',snapshot=self.r.trash_token())
        with self.assertRaises(ValueError):
            self.r.process(req)
        req['confirm']='EMPTY'
        self.row['expires']+=1
        with self.assertRaises(ValueError):
            self.r.process(req)
        req['snapshot']=self.r.trash_token()
        with patch.object(self.r,'active',return_value=False):
            self.assertEqual(self.r.process(req),dict(purged=0,kept=['1']))
        self.assertTrue(saved.exists())
        with patch.object(self.r,'active',return_value=True),patch('review_service.compare_media'):
            self.assertEqual(self.r.process(req),dict(purged=1,kept=[]))
        self.assertFalse(saved.exists())
        self.assertTrue(self.dst.exists())
        self.assertEqual(self.r.data['history'][0]['state'],'expired')
        with self.assertRaises(ValueError):
            self.r.process(req)

    def test_purge_needs_active_replacement(self):
        saved=self.r.trash/'test.mp4'
        self.src.rename(saved)
        self.row.update(state='trash',active=str(self.dst),expires=time.time()-1,binSig=signature(saved))
        with patch.object(self.r,'active',return_value=False):
            self.r.periodic()
        self.assertTrue(saved.exists())
        with patch.object(self.r,'active',return_value=True),patch('review_service.probe',return_value=(5,'hevc',None)):
            self.r.periodic()
        self.assertFalse(saved.exists())

    def test_reject_keeps_source(self):
        self.r.process(dict(op='reject',id='test'))
        self.assertEqual(self.src.read_bytes(),b'original')
        self.assertFalse(self.dst.exists())

    def test_history(self):
        self.row.update(state='trash',expires=1234)
        self.r.data.pop('history')
        from review_service import save
        save(self.r.db,self.r.data)
        migrated=Review(self.r.cfg)
        events=migrated.data['history']
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]['old']-events[0]['size'],4)
        self.assertIsNone(events[0]['at'])
        migrated.event(self.row,'restored')
        migrated.event(self.row,'trash')
        migrated.event(self.row,'expired')
        self.assertEqual([x['state'] for x in events],['restored','expired'])
        save(migrated.db,migrated.data)
        self.assertEqual(Review(self.r.cfg).data['history'],events)

    def test_progress(self):
        import json
        self.r.live=dict(id='test')
        self.r.stage('backup',0,100)
        self.r.live['stepStart']-=4
        self.r.stage('backup',50,100)
        current=json.loads((self.r.bus/'progress.json').read_text())
        self.assertEqual(current['eta'],4)
        self.r.stage('scan',job='123')
        self.assertIsNone(self.r.live['eta'])
        self.assertEqual(self.r.live['job'],'123')

    def test_device_renumbering(self):
        import hashlib
        r=self.row
        r['encoded'][0]+=10
        with self.assertRaises(ValueError):
            self.r.original(r)
        r['localDigest']=hashlib.sha256(b'wrong').hexdigest()
        with self.assertRaises(ValueError):
            self.r.original(r)
        r['localDigest']=hashlib.sha256(b'copy').hexdigest()
        self.r.original(r)
        self.assertEqual(r['encoded'],signature(self.dst))
        r['encoded'][1]+=1
        with self.assertRaises(ValueError):
            self.r.original(r)
