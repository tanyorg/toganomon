"""pocket.js: Pocket.start uses its helpers only after they are declared.

A use of `$` above `const $ = ...` throws (temporal dead zone) and leaves
the page empty; node tests do not run start(), so this reads the source.
"""
import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / 'console' / 'pocket.js'


class PocketStartOrder(unittest.TestCase):
    def test_helpers_declared_before_use(self):
        text = SRC.read_text(encoding='utf-8')
        body = text[text.index('function start(options)'):]
        for name in ('$', 'el', 'getJson', 'getText'):
            decl = body.index(f'const {name} = ')
            first = re.search(r'(?<![\w$.])' + re.escape(name) + r'\(', body)
            self.assertIsNotNone(first, name)
            self.assertGreater(first.start(), decl, f'{name}() used before its declaration in start()')


if __name__ == '__main__':
    unittest.main()
