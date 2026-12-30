import io, json, unittest
from unittest.mock import patch
from urllib.error import HTTPError
from ai.client import test_connection


class Client(unittest.TestCase):
    @patch('ai.client.config', return_value=('secret','deepseek-flash'))
    @patch('ai.client.urlopen')
    def test_call(self, send, config):
        payload = dict(usage=dict(prompt_tokens=2,completion_tokens=1,total_tokens=3),
                       choices=[dict(finish_reason='stop',message=dict(content='{"ok":true}'))])
        send.return_value = io.BytesIO(json.dumps(payload).encode())
        self.assertEqual(test_connection()['usage']['total_tokens'],3)
        self.assertNotIn(b'secret', send.call_args.args[0].data)
        for error in [TimeoutError(), OSError(), *(HTTPError('',n,'secret',{},None) for n in (401,402,429))]:
            send.side_effect = error
            with self.assertRaises(ValueError) as caught:
                test_connection()
            self.assertNotIn('secret', str(caught.exception))
        config.return_value = ('','model')
        with self.assertRaisesRegex(ValueError,'配置'):
            test_connection()
