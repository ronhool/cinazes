import subprocess
import unittest
import urllib.error
from unittest.mock import patch
import publish


class PublishTests(unittest.TestCase):
    def test_health_retries_network_failure(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'CINAZES bot'
        with patch('publish.urllib.request.urlopen', side_effect=[urllib.error.URLError('DNS not ready'), response]), patch('publish.time.sleep'), patch('builtins.print'):
            publish.wait_for_worker('https://example.workers.dev', attempts=2)

    def test_health_identifies_application_instead_of_default_urllib(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'CINAZES bot'
        with patch('publish.urllib.request.urlopen', return_value=response) as request:
            publish.wait_for_worker('https://example.workers.dev')
            sent = request.call_args.args[0]
            self.assertEqual(sent.full_url, 'https://example.workers.dev/health')
            self.assertEqual(sent.get_header('User-agent'), 'CINAZES-Bot-Deploy/1.0 (+https://cinazes.ru)')

    def test_health_failure_stops_before_webhook(self):
        with patch('publish.urllib.request.urlopen', side_effect=urllib.error.URLError('timeout')), patch('builtins.print'):
            with self.assertRaises(SystemExit) as error:
                publish.wait_for_worker('https://example.workers.dev', attempts=1)
            self.assertIn('Telegram не переключён', str(error.exception))

    def test_deploy_inherits_terminal_for_onboarding(self):
        with patch('publish.subprocess.run', return_value=subprocess.CompletedProcess([], 0)) as run:
            publish.run('deploy')
            self.assertFalse(run.call_args.kwargs['capture_output'])
            self.assertIsNone(run.call_args.kwargs['input'])

    def test_secret_is_passed_via_stdin_not_process_arguments(self):
        with patch('publish.subprocess.run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            publish.run('secret', 'put', 'BOT_TOKEN', value='test-secret\n')
            args, kwargs = run.call_args
            self.assertNotIn('test-secret', ' '.join(args[0]))
            self.assertEqual(kwargs['input'], 'test-secret\n')
            self.assertTrue(kwargs['capture_output'])

    def test_secret_command_failure_does_not_print_secret_output(self):
        result = subprocess.CompletedProcess([], 1, 'secret-output', 'secret-error')
        with patch('publish.subprocess.run', return_value=result), patch('builtins.print') as output:
            with self.assertRaises(SystemExit) as error:
                publish.run('secret', 'put', 'BOT_TOKEN', value='secret')
            output.assert_not_called()
            self.assertNotIn('secret-output', str(error.exception))


if __name__ == '__main__':
    unittest.main()
