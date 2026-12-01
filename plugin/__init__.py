# Copyright (C) 2026 Dmitry Verkhoturov
# SPDX-License-Identifier: GPL-3.0-only
from calibre.customize import FileTypePlugin


class KindlePopupFootnotes(FileTypePlugin):
    name = 'Kindle Pop-up Footnotes'
    description = ('Prepares footnotes in EPUB and AZW3 books for Kindle pop-ups: marks them as '
                   'noteref/footnote pairs (EPUB is upgraded to EPUB 3) and starts each note with its '
                   'number as a link back, the shape a Kindle reads cleanly. Runs when such a book is '
                   'added and after every conversion to EPUB or AZW3. Books without footnotes are left '
                   'untouched.')
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'Dmitry Verkhoturov'
    version = (1, 1, 0)
    minimum_calibre_version = (7, 0, 0)
    file_types = {'epub', 'azw3'}
    on_import = True
    on_postprocess = True

    def run(self, path_to_ebook):
        import os

        from calibre_plugins.kindle_popup_footnotes.footnotes import fix_file
        out = self.temporary_file(os.path.splitext(path_to_ebook)[1].lower()).name
        pairs, notes = fix_file(path_to_ebook, out)
        if not pairs:
            return path_to_ebook
        print('Kindle Pop-up Footnotes: marked %d footnote links, %d notes in %s' % (pairs, notes, path_to_ebook))
        return out
