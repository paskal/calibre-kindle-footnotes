# Copyright (C) 2026 Dmitry Verkhoturov
# SPDX-License-Identifier: GPL-3.0-only
"""Write a small EPUB 2 book with two footnotes. Usage: calibre-debug -e make_sample.py -- [--paragraph-notes] OUT.epub"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_footnotes import TWO_WAY, make_epub  # noqa: E402

# --paragraph-notes: each note one paragraph holding its back link, the shape MOBI 6 keeps intact
PARAGRAPH_NOTES = [
    ('text.html', '<p>Body<sup><a id="r1" href="notes.html#n1">1</a></sup> and plain<a id="r2" href="notes.html#n2">[2]</a>.</p>'),
    ('notes.html', '<p id="n1"><a href="text.html#r1">1</a> First note.</p><p id="n2"><a href="text.html#r2">2</a> Second note.</p>'),
]
paths = [x for x in sys.argv[1:] if x != '--' and not x.startswith('--') and not x.endswith('.py')]
if len(paths) != 1:
    sys.exit('usage: calibre-debug -e make_sample.py -- [--paragraph-notes] OUT.epub')
make_epub(paths[0], PARAGRAPH_NOTES if '--paragraph-notes' in sys.argv else TWO_WAY)
