import sqlite3
import unittest
from unittest.mock import patch
from bot import Bot, ApiError, COPY


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.bot = Bot('fake', self.db, 'secret')
        self.calls = []
        self.source = 0
        def fake(token, method, **params):
            self.calls.append((method, params))
            return {'message_id': len(self.calls) + 1000}
        self.mock = patch('bot.api', side_effect=fake)
        self.mock.start()
        self.addCleanup(self.mock.stop)
        self.addCleanup(self.db.close)
        self.bot.save('owner', 1)

    def message(self, chat=2, text='', **extra):
        self.source += 1
        return {'message': {'chat': {'id': chat, 'type': 'private'},
                            'from': {'first_name': 'Test'}, 'message_id': self.source,
                            'text': text, **extra}}

    def receive(self, text='', **extra):
        self.bot.handle(self.message(text=text, **extra))

    def test_owner_requires_secret_and_cannot_be_replaced(self):
        self.db.execute("DELETE FROM settings WHERE key='owner'")
        self.bot.handle(self.message(2, '/claim wrong'))
        self.assertIsNone(self.bot.setting('owner'))
        self.bot.handle(self.message(1, '/claim secret'))
        self.bot.handle(self.message(2, '/claim secret'))
        self.assertEqual(self.bot.setting('owner'), '1')

    def test_all_prompts_match_final_copy(self):
        for text, key in zip(COPY['main'] + COPY['stages'], ['project', 'cooperation', 'question', 'brief', 'stuck', 'approved']):
            self.receive(text)
            expected = COPY[key] + ('\n\n' + COPY['format'] if text in COPY['stages'] else '')
            self.assertEqual(self.calls[-1][1]['text'], expected)

    def test_drafts_wait_for_send_and_survive_restart(self):
        self.receive('/start')
        self.assertEqual(self.calls[-1][1]['text'], COPY['welcome'])
        self.receive('Описание')
        self.receive(document={'file_id': 'example'})
        self.assertFalse(any(c[0] == 'copyMessage' for c in self.calls))
        self.assertEqual(sum(c[1].get('text') == COPY['draft'] for c in self.calls), 1)
        self.bot = Bot('fake', self.db, 'new-secret')
        self.receive('Отправить')
        self.assertEqual(sum(c[0] == 'copyMessage' for c in self.calls), 2)
        self.assertEqual(self.calls[-1][1]['text'], COPY['sent'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM drafts').fetchone()[0], 0)
        before = len(self.calls)
        self.receive('Дополнение')
        self.assertTrue(all(c[1]['chat_id'] in (1, '1') for c in self.calls[before:]))
        routed = self.db.execute('SELECT message FROM routes ORDER BY message DESC').fetchone()[0]
        self.bot.handle(self.message(1, 'Ответ', reply_to_message={'message_id': routed}))
        self.assertEqual(self.calls[-1][0], 'copyMessage')
        self.assertEqual(self.calls[-1][1]['chat_id'], 2)

    def test_empty_send_does_not_contact_owner(self):
        self.receive('Отправить')
        self.assertEqual(self.calls[-1][1]['text'], COPY['empty'])
        self.assertEqual(len(self.calls), 1)

    def test_partial_failure_can_resume_without_copying_first_file_again(self):
        self.receive('Первое')
        self.receive('Второе')
        count = 0
        def fail_second(token, method, **params):
            nonlocal count
            self.calls.append((method, params))
            if method == 'copyMessage':
                count += 1
                if count == 2:
                    raise ApiError('failure')
            return {'message_id': len(self.calls) + 1000}
        with patch('bot.api', side_effect=fail_second):
            self.receive('Отправить')
        self.assertEqual(self.calls[-1][1]['text'], COPY['error'])
        self.assertFalse(any(c[1].get('text') == COPY['sent'] for c in self.calls))
        before = len(self.calls)
        self.receive('Отправить')
        self.assertEqual(sum(c[0] == 'copyMessage' for c in self.calls[before:]), 1)
        self.assertEqual(self.calls[-1][1]['text'], COPY['sent'])

    def test_start_keeps_existing_draft(self):
        self.receive('Черновик')
        self.receive('/start')
        self.assertEqual(self.db.execute('SELECT count(*) FROM drafts').fetchone()[0], 1)

    def test_group_messages_ignored(self):
        message = self.message(2, '/start')
        message['message']['chat']['type'] = 'group'
        self.bot.handle(message)
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
