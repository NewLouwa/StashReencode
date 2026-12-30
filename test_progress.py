import tempfile
import unittest
from pathlib import Path
import json
from unittest.mock import patch
import worker
import monitor


class ProgressTests(unittest.TestCase):
    def test_clusters(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'candidate.mkv'
            p.write_bytes(b'')
            self.assertIsNone(monitor.timestamp(p))
            p.write_bytes(bytes.fromhex('2ad7b1830f42401f43b67522f3b4bf841875f1d9e7830b0b15')+bytes(18))
            self.assertEqual(monitor.timestamp(p), 723.733)

    def test_feed(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(worker,'ROOT',Path(tmp)):
            self.assertEqual(worker.run({'action':'containers'},{}),{'batches':[]})
            (Path(tmp)/'containers.json').write_text('{"batches":[{"name":"example"}]}')
            self.assertEqual(worker.run({'action':'containers'}, {})['batches'][0]['name'],'example')

    def test_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            job=root/'job'
            job.mkdir()
            token='a'*32
            folder=root/token
            folder.mkdir()
            fields={str(i):dict(width=640,height=360,duration=30,size=50000) for i in range(3)}
            params=dict(token=token,crf=23,selection='[[0],[1],[2]]')
            (job/'batch.json').write_text(json.dumps([params,fields]))
            (folder/'status.json').write_text(json.dumps({'results':[{'ssim':0.99,'before':'private'}]}))
            mounts=[dict(Destination='/job',Source=str(job)),dict(Destination='/reencode-output',Source=str(root))]
            with patch.object(monitor,'docker',side_effect=[json.dumps(mounts),'true']), patch.object(
                    monitor,'current',return_value=('encode',0.25,60,'time')):
                report=monitor.collect('reencode-aaaaaaaa',root,root,{})
            self.assertNotIn('private',json.dumps(report))
            rows=report['rows']
            self.assertEqual([x['phase'] for x in rows],['done','encode','queued'])
            self.assertEqual(rows[1]['eta'],180)
            self.assertEqual(rows[2]['estimate'],240)
