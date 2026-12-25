import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock


class Incoming(unittest.TestCase):
    def test_tied_timestamps_and_forward(self):
        native=Mock(ROOT=Path('fixture'))
        native.account_id.return_value='test'
        binding=json.dumps({'group':'example@chatroom','account':'test','owner':'test'})
        with patch.dict(sys.modules,{'native_control':native}),patch.object(sys,'path',sys.path.copy()), \
             patch.object(Path,'read_text',return_value=binding),patch('builtins.open',unittest.mock.mock_open(read_data='{"group_id":"other"}')):
            env=runpy.run_path(str(Path(__file__).resolve().parents[1]/'bridge.py'))
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/'inbox').mkdir()
            cursor=root/'cursor.json'
            cursor.write_text('{"at":0,"seen":[]}')
            def item(n,kind):
                return dict(type=49,appMessageType=kind,id=str(n),createdAt='2026-12-01T01:01:01Z',
                            threadId='example@chatroom',senderId='a',direction='incoming',body=f'{n}.pdf')
            entries=[item(3,19),item(2,6),item(1,6)]
            download=Mock(side_effect=[TimeoutError(),None,None])
            receive=env['receive']
            receive.__globals__.update(D=root,STATE=cursor,wx=Mock(return_value={'items':entries}),transfer=download)
            with patch('os.chown'),patch('time.sleep'):
                receive()
                receive()
            rows=[json.loads(p.read_text()) for p in sorted((root/'inbox').glob('*.json'))]
            self.assertEqual([r['label'] for r in rows],['1.pdf','2.pdf',''])
            self.assertEqual([r['typ'] for r in rows],[49,49,-2])
            self.assertEqual(download.call_count,3)
            (root/'receipts').mkdir()
            filename='a'*64+'.pdf'
            key='b'*32
            env['links'][key]=(filename,99999999999)
            with patch('os.chown'):
                env['link_file'](key,filename,{'serverMessageId':'test-server-id'})
                ref=env['sha']('test-server-id')
                self.assertEqual(json.loads((root/'receipts'/('ref-'+ref+'.json')).read_text())['file'],filename)
                q=item(4,57)
                q['quote']=dict(type=49,appMessageType=6,direction='outgoing',serverId='test-server-id')
                entries.insert(0,q)
                receive()
                row=json.loads(sorted((root/'inbox').glob('*.json'))[-1].read_text())
                self.assertEqual(row['file_ref'],ref)
                (root/'out').mkdir()
                png=root/'out'/(key+'.png')
                png.write_bytes(b'fixture')
                task=png.with_suffix('.json')
                task.write_text(json.dumps(dict(ext='png',source='a'*64+'.png',name='线稿')))
                upload=Mock(return_value=dict(state='accepted',serverMessageId='png-id'))
                receive.__globals__['transfer']=upload
                env['send'](task)
                upload.assert_called_once_with(png,'线稿.png',True)
                self.assertFalse(task.exists())
