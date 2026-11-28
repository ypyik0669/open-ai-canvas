import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import cloud_jobs
from store import Problem


class ProviderJobsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        location = patch.object(cloud_jobs, 'DATA', Path(tmp.name))
        location.start()
        self.addCleanup(location.stop)
        self.request = dict(requestId=str(uuid.uuid4()), confirm=True, source='libtv',
                            kind='agent', prompt='把这份简报整理成文字工作单。')

    @patch('providerhub.bound_owner')
    @patch('providerhub.tool')
    def test_agent_replay_and_continuation(self, tool, owner):
        tool.side_effect = [{'projectContext': {'projectId': 'project'}},
                            {'runId': 'first', 'status': 'done'},
                            {'runId': 'second', 'status': 'done'}]
        first = cloud_jobs.submit('member', self.request)
        self.assertEqual(first, cloud_jobs.submit('member', self.request))
        with self.assertRaises(Problem):
            cloud_jobs.refresh('another', first['id'])
        with self.assertRaises(Problem):
            cloud_jobs.submit('member', dict(self.request, prompt='修改后的请求'))
        second = dict(self.request, requestId=str(uuid.uuid4()), parent=first['id'], prompt='保留刚才的修订')
        cloud_jobs.submit('member', second)
        self.assertEqual(tool.call_args.args[1]['runId'], 'first')
        self.assertFalse(tool.call_args.args[1]['autoGenerate'])
        self.assertEqual(tool.call_count, 3)

    @patch('providerhub.choose', return_value={'ready': True, 'kind': 'image'})
    @patch('providerhub.enum_controls', return_value={'ratio': {'choices': ['9:16']}})
    @patch('providerhub.relay_cli')
    def test_relay_schema_and_receipt(self, cli, controls, model):
        req=dict(self.request, source='relay', kind='image', model='example', params={'ratio':'9:16'})
        with self.assertRaises(Problem):
            cloud_jobs.submit('member', dict(req, params={'images': ['/tmp/example']}))
        cli.assert_not_called()
        cli.side_effect=[{'generation': {'id':'task'}},{'generation': {'status':'success','file_url':'https://example.test/result'}}]
        first=cloud_jobs.submit('member',req)
        self.assertEqual(first['id'],req['requestId'])
        self.assertIn('--agent',cli.call_args.args)
        self.assertEqual(cloud_jobs.refresh('member',first['id'])['outputs'],['https://example.test/result'])
        self.assertEqual(len(cloud_jobs.history('member')),1)

    def test_explicit_consent(self):
        with self.assertRaises(Problem):
            cloud_jobs.submit('member',dict(self.request,confirm=False))
        self.assertEqual(cloud_jobs.history('member'),[])
