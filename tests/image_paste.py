"""Exercise preview protocols inside a private PTY, never the real clipboard."""
import base64
import fcntl
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import termios
import time
import unittest

import terminal

PNG = b'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='


class ImageTest(unittest.TestCase):
    def start(self, **env):
        fixture = terminal.TerminalTest.fixture(self, '--no-session', '--image', 'pixel.png')
        self.pixel = Path(fixture['cwd']) / 'pixel.png'
        self.pixel.write_bytes(base64.b64decode(PNG))
        fixture['env'].update(SSH_TTY='private-test', **env)
        self.master, slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
        self.proc = subprocess.Popen(**fixture, stdin=slave, stdout=slave, stderr=slave)
        self.addCleanup(self.proc.wait)
        self.addCleanup(self.proc.kill)
        self.send(b'', b'1 image attached')

    def send(self, keys, marker):
        if keys:
            os.write(self.master, keys)
        frame = b''
        end = time.monotonic() + 4
        while marker not in frame:
            if not select.select([self.master], [], [], max(0, end - time.monotonic()))[0]:
                self.fail(f'Missing {marker!r} in {frame[-500:]!r}')
            frame += os.read(self.master, 16384)
        return frame

    def test_kitty_preview_preserves_draft_and_attachment(self):
        self.start(TERM='xterm-kitty')
        self.send(b'draft', b'draft')
        preview = self.send(b'\x10', PNG)
        self.assertIn(b'\x1b_Ga=T,f=100,', preview)
        self.assertIn(b'c=40,r=20,m=0;', preview)
        closed = self.send(b'\x1b', b'1 image attached')
        self.assertIn(b'draft', closed)
        self.assertIn(b'\x1b_Ga=d,', closed)
        self.send(b'\x15/image clear\r', b'0 image(s) queued')

    def test_sent_image_survives_source_removal_and_preview_keeps_draft(self):
        self.start(TERM='xterm-kitty')
        self.pixel.unlink()
        self.send(b'describe\r', b'[1 image]')
        self.send(b'', b'Last line')
        self.send(b'new draft', b'new draft')
        preview = self.send(b'\x1b[<0;12;2M\x1b[<0;12;2m', PNG)
        self.assertIn(b'Image 1/1', preview)
        closed = self.send(b'q', b'new draft')
        self.assertIn(b'[1 image]', closed)
        self.assertNotIn(b'1 image attached', closed)

    def test_iterm_preview(self):
        self.start(TERM_PROGRAM='iTerm.app')
        preview = self.send(b'\x10', PNG + b'\x07')
        self.assertIn(b'\x1b]1337;File=inline=1;', preview)

    def test_remote_clipboard_and_unknown_display(self):
        self.start()
        reply = self.send(b'draft\x16', b'No local clipboard access')
        self.assertIn(b'draft', reply)
        preview = self.send(b'\x10', b'Preview unavailable')
        self.assertNotIn(PNG, preview)
        self.send(b'q', b'1 image attached')


if __name__ == '__main__':
    unittest.main()
