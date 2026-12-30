"""Exercise projection, persistence and usage with a local curl stand-in."""

import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

import terminal


def mock_curl():
    body = next(line for line in sys.stdin if line.startswith('data-binary = '))
    request = json.loads(json.loads(body.split(' = ', 1)[1]))
    with open('requests.jsonl', 'a') as log:
        print(json.dumps(request), file=log)
    summary = 'handoff, not a request' in request['messages'][0]['content']
    text = 'Project summary' if summary else 'Answer for ' + request['messages'][-1]['content'][:20]
    message = dict(role='assistant', content=text)
    if summary and Path('bad').exists():
        message['tool_calls'] = [dict(id='bad', type='function', function=dict(name='bash', arguments='{"command":"touch unsafe"}'))]
    usage = dict(prompt_tokens=850 if not summary else 250, completion_tokens=50)
    print(json.dumps(dict(choices=[dict(message=message, finish_reason='tool_calls' if 'tool_calls' in message else 'stop')], usage=usage)))
    sys.stdout.write('200')


class CompactionTest(unittest.TestCase):
    def setUp(self):
        self.fixture = terminal.TerminalTest.fixture(self, '--no-stream', '--context-window', '1000')
        self.root = Path(self.fixture['cwd'])
        cmd = shlex.join([sys.executable, str(Path(__file__).resolve()), '--mock-curl'])
        (self.root / 'curl').write_text(f'#!/bin/sh\nexec {cmd}\n')

    def chat(self, prompts, *args):
        fixture = dict(self.fixture, args=self.fixture['args'] + list(args))
        result = subprocess.run(**fixture, input=prompts + '/q\n', capture_output=True, timeout=10, text=True, check=True)
        return result.stdout + result.stderr

    def requests(self):
        return [json.loads(row) for row in (self.root / 'requests.jsonl').read_text().splitlines()]

    def test_manual_keeps_exact_transcript_and_resumes_with_summary(self):
        self.chat('old details\nrecent one\nrecent two\n', '--no-auto-compact')
        path, = self.root.rglob('transcript.json')
        original = path.read_bytes()
        self.assertIn('Context compacted', self.chat('/compact\n', '-c'))
        self.assertEqual(original, path.read_bytes())
        self.chat('continue\n', '-c')
        *_, summary, resumed = self.requests()
        self.assertFalse(summary.get('tools'))
        self.assertIn('old details', json.dumps(summary))
        self.assertNotIn('recent one', json.dumps(summary))
        self.assertNotIn('old details', json.dumps(resumed))
        self.assertEqual([m['content'] for m in resumed['messages'][2:]],
                         ['Project summary', 'recent one', 'Answer for recent one', 'recent two', 'Answer for recent two', 'continue'])
        self.assertEqual(json.loads(path.read_text())[:6], json.loads(original))
        self.assertEqual(json.loads(path.with_name('usage.json').read_text())['totals']['turns'], 5)

    def test_auto_at_ninety_percent_and_opt_out(self):
        self.chat('one\ntwo\nthree\n')
        first, second, summary, final = self.requests()
        self.assertFalse(summary.get('tools'))
        self.assertIn('Project summary', json.dumps(final))
        self.assertEqual(final['messages'][-1]['content'], 'three')
        self.chat('four\n', '-c', '--no-auto-compact')
        self.assertEqual(len(self.requests()), 5)

    def test_external_edits_invalidate_the_summary(self):
        self.chat('old details\nrecent\n/compact\n', '--no-auto-compact')
        path, = self.root.rglob('transcript.json')
        path.write_text(path.read_text().replace('old details', 'updated history'))
        self.chat('continue\n', '-c')
        request = json.dumps(self.requests()[-1])
        self.assertIn('updated history', request)
        self.assertNotIn('Project summary', request)

    def test_summary_cost_can_stop_the_next_request(self):
        out = self.chat('first\nsecond\nthird\n', '--input-price', '1', '--output-price', '1', '--max-cost', '0.002')
        self.assertIn('max-cost', out)
        self.assertEqual(len(self.requests()), 3)
        self.assertFalse(self.requests()[-1].get('tools'))

    def test_supervised_compaction_is_silent_except_for_status(self):
        send, quit_chat, _ = terminal.TerminalTest.terminal(self, self.fixture)
        for prompt in [b'first', b'second']:
            send(prompt + b'\r', b'fixture-model', new_prompt=True)
        frame = send(b'/compact\r', b'fixture-model', new_prompt=True)
        self.assertIn(b'Context compacted', frame)
        self.assertNotIn(b'Project summary', frame)
        send(b'third\r', b'fixture-model', new_prompt=True)
        self.assertIn('Project summary', json.dumps(self.requests()[-1]))
        quit_chat()

    def test_reject_tool_call_without_replacing_context(self):
        (self.root / 'bad').touch()
        out = self.chat('old\nnew\n/compact\nmore\n', '--no-auto-compact')
        self.assertIn('Invalid or oversized summary', out)
        self.assertFalse((self.root / 'unsafe').exists())
        self.assertIn('old', json.dumps(self.requests()[-1]))
        self.assertNotIn('Project summary', json.dumps(self.requests()[-1]))


if __name__ == '__main__':
    if '--mock-curl' in sys.argv:
        mock_curl()
    else:
        unittest.main()
