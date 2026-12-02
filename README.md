# Pop-up Footnotes

A [calibre](https://calibre-ebook.com) plugin that prepares notes in EPUB and AZW3 books for pop-up display. A reader reported that the processed notes also appeared inline in KOReader and Kobalt.

![Three Kindle screenshots: the page with the note number circled; before the plugin, tapping it jumps to the notes page; after, the note opens in a pop-up](https://github.com/user-attachments/assets/5c9450ed-e594-4c70-81e8-97eb60750fb8)

Each recognised note starts with its number as a link back to the text, as shown in the [Kindle Publishing Guidelines](https://kindlegen.s3.amazonaws.com/AmazonKindlePublishingGuidelines.pdf) (section 11.3.12).

The position of the link matters for books copied to a Kindle over USB. Tested on a Kindle with calibre-made MOBI and AZW3 files, the device ignores the footnote markup and shows a note from its target up to the next link. A "Back" link at the end of a note, or a number heading before the next note, then leaks into the pop-up; a note that starts with its number link does not.

## If pop-ups do not work on your reader

In calibre, open **Preferences → Output options → EPUB output**, set **EPUB version** to **3**, then convert the book to EPUB again and transfer the new copy to your reader. Some readers use EPUB 3 footnote markup to display pop-ups. With calibre's default setting of **2**, the plugin keeps EPUB 2 books in EPUB 2 and reshapes their notes. Books already in EPUB 3 receive footnote markup with either setting.

<!-- Screenshot of calibre's EPUB version setting goes here. -->

## What it does

The plugin runs on every EPUB or AZW3 file added to the library, and on the final file of every conversion to EPUB or AZW3. That includes the conversion calibre performs before emailing a book. For each book it:

- in EPUB 3 and AZW3, marks each recognised reference with `epub:type="noteref"` and each note with `epub:type="footnote"`, turning the note's block into an `<aside>` (a note that is a list item stays an `<li>`);
- upgrades an EPUB 2 book that needs footnote markup only when calibre's EPUB output version is set to 3, keeping the NCX table of contents;
- folds a heading containing only the note's number into the note, removes short back links at the end of the note (such as "Back" or "Вернуться"), and starts the note with its number as a link back when it does not already start with one;
- leaves the file untouched when there is nothing to mark or reshape.

It recognises these ways of writing footnotes:

- **Two-way links.** The reference links to the note and the note links back to it, also when the back link points at a wrapper around the reference or an empty anchor just before it, as in calibre's conversion of old MOBI 6 files. A reference may also link to a whole file that holds its note (`href="note16.html"`, with no `#id`) when the file holds only that note, in one element, and the note links back to the reference; when adding footnote markup, the plugin then points the reference at the note. Link targets marked with `<a name>`, as in HTML saved from Word or LibreOffice and in older Project Gutenberg books, count like ids. The reference is identified by marker text (such as `1`, `[12]`, `(3)`, `¹`, `*` or `iv`), superscript markup or a `noteref` type; a reference without superscript markup must also sit in running text. Contributors can find the rules for telling the reference from the note's label in `find_pairs()` in `plugin/footnotes.py`.
- **Typed one-way links.** A reference without a link back counts when the book types both the reference (`epub:type="noteref"` or `role="doc-noteref"`) and the note (`epub:type="footnote"` or `"endnote"`, or `role="doc-footnote"` or `"doc-endnote"`), as pandoc's EPUB 3 output does. Untyped one-way links are left alone: nothing tells a note from a numbered paragraph or a page anchor.
- **Definition lists.** Notes written as `<dl><dt>[1]</dt><dd>text</dd>…</dl>`, as in some technical books. In EPUB 3 and AZW3, a list is converted only when every `<dt>` in it is a note; each `<dt>` and the `<dd>` elements after it become one note. This also covers calibre's conversion of Word documents, which writes each footnote as a list of its own.
- **calibre's FB2 conversion.** calibre converts FB2 notes to one-way links that carry the note text in a `title` attribute, with each note as a heading followed by paragraphs. The paragraphs are wrapped into the note. Such a link counts as a note only when its text is a superscript inside the link, which is how calibre writes FB2 links typed as notes (`type="note"`). Untyped FB2 notes may be missed, and untyped cross-references with superscript text inside the link may be mistaken for notes.

Other ways of writing footnotes are not recognised, and unusual layouts can be misread. A note ending with a short link back to its reference can lose the linked words, even when they form part of a sentence. A note labelled `iv.` or `A.` loses its text if the entire text is a link back to its reference. A reference labelled `1.2` becomes `12`. A note number already in superscript is repeated. The tests cover the shapes above, including real calibre conversions of FB2, Word, old MOBI, HTML and Markdown books.

Some links are left alone:

- links recognised as contents or index entries, and ordinary word links without superscript or `noteref` markup;
- notes in table cells, and blocks that hold several recognised notes at once;
- notes longer than 6,000 characters;
- untyped one-way links without a matching `title`, such as cross-references and index entries.

## Installation

If you have version 1.1.0 or earlier, remove **Kindle Pop-up Footnotes** in Preferences → Plugins before installing **Pop-up Footnotes**. calibre treats the two names as separate plugins.

Download `popup-footnotes-<version>.zip` from the [latest release](https://github.com/paskal/calibre-popup-footnotes/releases/latest). In calibre, open Preferences, then Plugins, and choose "Load plugin from file". From the command line:

```sh
calibre-customize -a popup-footnotes-1.2.0.zip   # the version you downloaded
```

Restart calibre afterwards. To remove the plugin:

```sh
calibre-customize -r "Pop-up Footnotes"
```

The plugin requires calibre 7 or later and is tested with calibre 9.19.

## Books already in the library

The plugin only processes books when they are added or converted. To fix a book that is already in the library, extract `footnotes.py` from the release zip, or use `plugin/footnotes.py` in this repository, and give its full path in the commands below. Run it with calibre's Python. Then put the result back into the library with the calibre GUI closed:

```sh
calibre-debug -e footnotes.py -- survey BOOK.epub
calibre-debug -e footnotes.py -- fix BOOK.epub FIXED.epub && calibredb add_format BOOK_ID FIXED.epub
```

`survey` reports which references need processing. `fix` refuses to overwrite an existing file and exits with status 3 when the book needs no changes, so `add_format` runs only when a fixed copy was written. `fixall OUTDIR BOOK.epub …` writes a fixed copy of each book that needs one into the existing directory `OUTDIR`, and exits with status 1 if any book failed.

To override the saved preference for one command, pass `--epub-version 2` or `--epub-version 3`. For example:

```sh
calibre-debug -e footnotes.py -- fix --epub-version 3 BOOK.epub FIXED.epub
```

## MOBI

The plugin does not process MOBI files: calibre has no way to edit them in place. Use AZW3 instead. A MOBI file made with `--mobi-file-type both` holds the same KF8 content as AZW3, plus an older MOBI 6 copy, so converting an EPUB the plugin has already fixed gives a MOBI whose KF8 part keeps the markup.

On a Kindle, replacing an old MOBI 6 file with one that has a KF8 part may reset the reading position, because the device keeps separate reading data for the two formats.

## Development

The tests build small synthetic books, so they need no real e-books:

```sh
calibre-debug -e tests/test_footnotes.py   # unit tests of note detection and the command line
tests/test_plugin.sh                       # installs the plugin into a throwaway configuration
```

`tests/test_plugin.sh` expects calibre's command line tools on `PATH`. On macOS, run `CALIBRE_BIN=/Applications/calibre.app/Contents/MacOS/ tests/test_plugin.sh`, and run the unit tests with `/Applications/calibre.app/Contents/MacOS/calibre-debug -e tests/test_footnotes.py`. `calibredb` refuses to run while the calibre GUI is open, so close it before running the script. `./build.sh` writes the plugin zip to `dist/`.

## Licence

GPL v3, like calibre itself. See [LICENSE](LICENSE).
