# Copyright (C) 2026 Dmitry Verkhoturov
# SPDX-License-Identifier: GPL-3.0-only
"""Prepare footnotes in an EPUB or AZW3 book for pop-up display.

A footnote is a short link (the reference) to a block of text (the note). EPUB 3 and AZW3
receive footnote markup. EPUB 2 receives only the reshaping unless the EPUB
output preference or command-line override selects version 3. Recognised notes:

- two-way links: the note links back to its reference (most converters);
- <dl> notes lists, one <dt>/<dd> group per note;
- Calibre's own FB2 conversion output: a one-way link whose title attribute
  holds the note text, the note being a heading plus paragraphs;
- one-way links where the book types both the reference and the note
  (epub:type or DPUB-ARIA roles), as in pandoc's EPUB 3 output.

A book with nothing left to mark is not touched at all.
"""
import itertools
import re
from urllib.parse import quote, unquote

EPUB_NS = 'http://www.idpf.org/2007/ops'
XHTML_NS = 'http://www.w3.org/1999/xhtml'
ETYPE = '{%s}type' % EPUB_NS
NOTE_BLOCKS = {'aside', 'div', 'p', 'section', 'li', 'dt', 'dd'}
HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
# a note reference is a short marker: "1", "[12]", "*", "†", "12)"
MAX_REF_TEXT = 8
# a note is text, not a chapter; anything longer is a chapter-level backlink
MAX_NOTE_TEXT = 6000
# what a note reference looks like when it is not in superscript: "1", "[12]", "(12)", "12)", "¹²", "*", "†",
# a single letter or a lower-case Roman numeral ("a", "iv")
MARKER = re.compile(r'^[\[(]?(\d{1,4}|[a-z]|(?=[ivx])x{0,3}(ix|iv|v?i{0,3}))[\])]?\.?$|^[¹²³⁴⁵⁶⁷⁸⁹⁰]{1,4}$|^[*†‡§]{1,3}$')
# a note never spans table structure; a target in a table cell is a cross-reference
TABLE = {'td', 'th', 'tr', 'table', 'thead', 'tbody', 'tfoot'}
# block-level children whose text is not the prose around a reference
NOT_PROSE = NOTE_BLOCKS | HEADINGS | {'a', 'ul', 'ol', 'dl', 'table', 'figure', 'blockquote', 'pre'}
# the block whose inline text is the prose around a reference
PROSE_BLOCKS = NOTE_BLOCKS | HEADINGS | {'body', 'td', 'th', 'blockquote', 'figure', 'figcaption', 'caption'}
# elements a book may type as a note that can become an <aside> as they are
NOTE_CONTAINERS = {'aside', 'section', 'div', 'p', 'li'}
NOTE_TYPES = {'footnote', 'endnote', 'rearnote'}
NOTE_ROLES = {'doc-footnote', 'doc-endnote'}
BRACKETED = re.compile(r'^[\[(]\d{1,4}[\])]$')
ROLE_TYPES = {'doc-noteref': 'noteref', 'doc-footnote': 'footnote', 'doc-endnote': 'endnote'}


def local(el):
    tag = el.tag
    return tag.rpartition('}')[2] if isinstance(tag, str) else ''


def text_of(el):
    return ''.join(el.itertext()).strip()


def resolve(container, base, href):
    """(name, fragment) for an internal href, None for external links."""
    if not href or '://' in href or href.startswith(('mailto:', 'data:')):
        return None
    path, _, frag = href.partition('#')
    if not frag:
        return None
    frag = unquote(frag)
    if not path:
        return base, frag
    name = container.href_to_name(path, base)
    return (name, frag) if name else None


# an exploded AZW3 keeps epub:type as a plain type attribute; set per book by find_pairs
PLAIN_TYPE = [False]
# normalised text per element, cached for one find_pairs run
TEXT_CACHE = {}
# every element some link in the book points at, set by find_pairs: where the next note begins
TARGETED = set()
# references that link to a whole file holding their note, set by find_pairs: {<a>: (fragment, note element)}
WHOLE_FILE = {}


def types_of(el, marked=False):
    """epub:type values plus the plain type attribute, which an exploded AZW3 uses for epub:type. With
    marked=True (is this already done?) the plain attribute counts only in an AZW3: in an EPUB a plain
    type="noteref", left by converting a fixed AZW3, is not markup Send to Kindle reads."""
    out = set((el.get(ETYPE) or '').split())
    if not marked or PLAIN_TYPE[0]:
        out |= set((el.get('type') or '').split())
    if not marked:
        # DPUB-ARIA roles say the same; a Kindle reads only epub:type, so they never count as done
        out |= {ROLE_TYPES[r] for r in (el.get('role') or '').split() if r in ROLE_TYPES}
    return out


def ntext(el):
    """The element's text without whitespace, cached for one find_pairs run."""
    t = TEXT_CACHE.get(el)
    if t is None:
        t = TEXT_CACHE[el] = re.sub(r'\s+', '', text_of(el))
    return t


def is_note(el, marked=False):
    """A note in the form this plugin produces: an <aside> (or <li>) typed as a note."""
    return local(el) in {'aside', 'li'} and bool(NOTE_TYPES & types_of(el, marked))


def declared_note(el):
    """Any element the book itself types as a note, whatever its tag."""
    return bool(NOTE_TYPES & types_of(el))


def superscript_inside(a):
    """All of the link's text is superscript inside it, as calibre writes FB2 links typed as notes. Only the
    outermost <sup> counts: calibre wraps an FB2 marker that is already a superscript in a second one."""
    outer = [x for x in a.iter() if local(x) == 'sup' and
             not any(local(p) == 'sup' for p in x.iterancestors() if p is not a and a in p.iterancestors())]
    return bool(outer) and re.sub(r'\s+', '', ''.join(text_of(x) for x in outer)) == re.sub(r'\s+', '', text_of(a))


def is_superscript(a):
    """The link is a superscript: inside <sup>, or all of its text is."""
    return any(local(x) == 'sup' for x in a.iterancestors()) or superscript_inside(a)


def looks_like_marker(a):
    """A note reference: marker text ("1", "[2]", "*", "iv"), a link that is all superscript, or one the
    book already types as a noteref."""
    return 'noteref' in types_of(a) or bool(MARKER.match(text_of(a))) or is_superscript(a)


def prose_of(el):
    """The inline text of el outside links and child blocks: the words a reader reads around a reference."""
    parts = [el.text or '']
    for kid in el:
        if isinstance(kid.tag, str) and local(kid) not in NOT_PROSE:
            parts.append(prose_of(kid))
        parts.append(kid.tail or '')
    return ''.join(parts)


PROSE_CACHE = {}


def opens_block(link):
    """Nothing but whitespace comes before the link in its block: a note's label ("1. The note…"),
    not a reference inside prose."""
    block = link.getparent()
    while block is not None and local(block) not in NOTE_BLOCKS | HEADINGS | {'body', 'td', 'th'}:
        block = block.getparent()
    if block is None:
        return False
    for el in block.iter():
        if el is link:
            return True
        tail_before = el is not block and link not in el.iterdescendants() and re.search(r'\w', el.tail or '')
        if not isinstance(el.tag, str):  # a comment: its own text is not content, its tail is
            if tail_before:
                return False
            continue
        if local(el) in {'img', 'svg', 'object', 'math', 'video', 'audio', 'iframe'} and link not in el.iterdescendants():
            return False  # an illustration before the link is content
        if re.search(r'\w', el.text or '') or tail_before:  # "[" before "←1" is not content
            return False
    return False


def in_running_text(a):
    """The reference sits in prose: its block has letters outside any link (in a table cell, any text,
    such as the number a footnote is on). A contents page, an index or a grid of chapter numbers is links,
    numbers and whitespace."""
    block = a.getparent()
    while block is not None and local(block) not in PROSE_BLOCKS:
        block = block.getparent()
    if block is None:
        return False
    if block not in PROSE_CACHE:  # an index block can hold thousands of links
        if any(local(x) in {'td', 'th'} for x in [block, *block.iterancestors()]):
            # in a table a footnote often sits on a number; punctuation alone is not one
            PROSE_CACHE[block] = re.search(r'\w', prose_of(block)) is not None
        else:
            PROSE_CACHE[block] = re.search(r'[^\W\d_]', prose_of(block)) is not None
    return PROSE_CACHE[block]


def at_document_start(target, body):
    """No text in the document comes before target."""
    if body is None:
        return False
    ancestors = set(target.iterancestors())
    for el in body.iter():
        if el is target:
            return True
        if not isinstance(el.tag, str):
            continue
        # an ancestor's tail comes after the target; any other element visited first precedes it
        if (el.text or '').strip() or (el not in ancestors and (el.tail or '').strip()):
            return False
    return False


def contents_destination(block, toc, name, skip_self=False):
    """The block, or a wrapper around it that adds no text of its own, is a destination of the contents.
    skip_self ignores an entry on the block itself: calibre lists each FB2 note heading in the contents."""
    # a heading note is the heading with the paragraphs after it; compared without whitespace, which
    # differs between joined parts and the text of their parent
    text = text_of(block) + note_text(block) if local(block) in HEADINGS else note_text(block)
    text = re.sub(r'\s+', '', text)
    for el in [block, *block.iterancestors()]:
        if el is not block and ntext(el) != text:
            break
        if el.get('id') and (name, el.get('id')) in toc and not (skip_self and el is block):
            return True
        if local(el) == 'body':
            break
    return False


def toc_targets(container):
    """{(name, fragment): labels} the book's table of contents points at; fragment None for a whole file."""
    out = {}
    try:
        from calibre.ebooks.oeb.polish.toc import get_toc
        for node in get_toc(container).iterdescendants():
            if node.dest:
                out.setdefault((node.dest, unquote(node.frag) if node.frag else None), set()).add(
                    norm(node.title or ''))
    except Exception:
        pass
    return out


def note_block(el, body):
    """The element that becomes the pop-up: an existing note, a <dt> of a notes list, or the nearest block."""
    chain = []
    for anc in [el, *el.iterancestors()]:
        if anc is body:
            break
        if local(anc) in TABLE or local(anc) == 'figure':
            return None  # a table cell or a figure is a cross-reference target, never a note
        chain.append(anc)
    in_list = any(local(x) in {'dt', 'dd', 'dl'} for x in chain)
    for anc in chain:
        # inside a notes list the term and its description are handled below, typed or not; an <aside>
        # is a note on its own wherever it sits
        if declared_note(anc) and local(anc) in NOTE_CONTAINERS and (local(anc) == 'aside' or not in_list):
            return anc
    if local(el) == 'dl':
        # calibre's DOCX output: one <dl id="note_1"><dt>[←1]</dt><dd>text</dd></dl> per footnote
        el = next((x for x in el if isinstance(x.tag, str) and local(x) == 'dt'), None)
        if el is None:
            return None
    while el is not None and el is not body and local(el) not in NOTE_BLOCKS:
        el = el.getparent()
    if el is None or el is body:
        return None
    li = el.getparent()
    if li is not None and local(li) == 'li' and next((x for x in li if isinstance(x.tag, str)), None) is el:
        el = li  # an endnote label in the first paragraph of a list item: the note is the whole item
    # inside a notes list the term and its description are one note, represented by the <dt>
    for anc in [el, *el.iterancestors()]:
        if anc is body:
            break
        if local(anc) in {'dt', 'dd'}:
            dl = anc.getparent()
            if dl is None or local(dl) != 'dl':
                return None  # <dl><div><dt>…: grouped lists are left alone
            if local(anc) == 'dt':
                return anc
            dt = next((x for x in anc.itersiblings(preceding=True)
                       if isinstance(x.tag, str) and local(x) == 'dt'), None)
            return dt
        if local(anc) == 'dl':
            return None
    return el


def norm(text):
    return ' '.join(text.split())


def heading_note(h):
    """Calibre's FB2 input puts each note in its own file: <h1 id="n_1">1</h1><p>text</p>."""
    level = int(local(h)[1])
    out = []
    for sib in h.itersiblings():
        if not isinstance(sib.tag, str):
            out.append(sib)
            continue
        if local(sib) in {'section', 'article', 'aside', 'nav', 'hr'}:
            break  # a section of its own, or a rule (calibre puts <hr/> before each further FB2 body), ends it
        # a heading of the note's level or above, here or inside a container, ends it; a subtitle (calibre
        # renders <subtitle> as <h5>) or a titled poem (<blockquote><div><h3>) is part of the note. So does
        # the start of another linked place: calibre writes an untitled FB2 note as <div><a id="n_2"/></div>
        if any((local(x) in HEADINGS and int(local(x)[1]) <= level) or x in TARGETED for x in sib.iter()):
            break
        out.append(sib)
    return out


def dt_group(dt):
    """A <dt> with the <dd> elements that follow it, up to the next <dt>."""
    out = [dt]
    for sib in dt.itersiblings():
        if isinstance(sib.tag, str) and local(sib) == 'dt':
            break
        if isinstance(sib.tag, str):
            out.append(sib)
    return out


def note_parts(block):
    """The top-level elements that end up inside the pop-up."""
    if local(block) in HEADINGS:
        return [s for s in heading_note(block) if isinstance(s.tag, str)]
    if local(block) == 'dt':
        return dt_group(block)
    return [block]


def note_elements(block):
    """Every element that ends up inside the pop-up."""
    return [el for part in note_parts(block) for el in part.iter()]


NOTE_TEXT_CACHE = {}


def note_text(block):
    """The pop-up's text, cached for one find_pairs run: many references can share one block."""
    t = NOTE_TEXT_CACHE.get(block)
    if t is None:
        t = NOTE_TEXT_CACHE[block] = norm(' '.join(text_of(p) for p in note_parts(block)))
    return t


def titled_note(a, target, body):
    """A link that carries the note text in its title (calibre's FB2 input does this).
    Returns the note block, or the note's heading when the note is a heading plus paragraphs."""
    title = norm(a.get('title') or '')[:40]
    if len(title) < 2 or body is None:
        return None
    # calibre's FB2 output titles every link, cross-references included, but puts a <sup> inside only the
    # links typed as notes; a <sup> around a link is the author's typography
    if not superscript_inside(a):
        return None
    if local(target) in HEADINGS and target.getparent() is body:
        return target if heading_note(target) and title in note_text(target) else None
    block = note_block(target, body)
    if block is None or local(block) in HEADINGS or title not in note_text(block):
        return None
    return block


def wrap_heading_note(h, mark=True):
    """Group the paragraphs after an FB2 note heading and move the link target to the group."""
    from lxml import etree
    parent = h.getparent()
    wrapper = etree.Element('{%s}%s' % (XHTML_NS, 'aside' if mark else 'div'))
    wrapper.set('id', h.attrib.pop('id'))
    if mark:
        wrapper.set(ETYPE, 'footnote')
    sibs = heading_note(h)
    parent.insert(parent.index(h) + 1, wrapper)
    for sib in sibs:
        wrapper.append(sib)
    return wrapper


def ref_ids(a):
    """The ids a back link may point at: the <a>'s own; those of wrappers that hold only the link
    (calibre's MOBI 6 input puts it on <sup><small id>); an empty anchor right before the link
    (<a id="filepos359"></a><a href=…>[3]</a>, the same input's plain references)."""
    out = {i for i in (a.get('id'), a.get('name')) if i}
    chain = set()
    el = a
    while True:
        p = el.getparent()
        if p is None or local(p) not in {'sup', 'span', 'small', 'b', 'i', 'em', 'strong'} or \
                len(p) != 1 or (p.text or '').strip() or (el.tail or '').strip():
            break
        if p.get('id'):
            out.add(p.get('id'))
        chain.add(p)
        el = p
    # an empty anchor right before the link or before one of its wrappers
    for el in [a, *[x for x in a.iterancestors() if x in chain]]:
        prev = el.getprevious()
        if prev is not None and local(prev) == 'a' and (prev.get('id') or prev.get('name')) and \
                not prev.get('href') and not text_of(prev) and not (prev.tail or '').strip():
            out.update(i for i in (prev.get('id'), prev.get('name')) if i)
    return out


def whole_file_targets(container, roots, bodies, ids, toc):
    """{<a>: (name, fragment)} for references that link to a whole file holding one note, without an #id:
    <a id="r16" href="note16.html">, where the body of note16.html is a single element, the note, which links back
    to #r16 and has text besides its labels. Left to the usual rules: files the contents points into (chapters),
    files some link reaches with an #id, files holding a heading or navigation, and files whose references have
    different labels or link back from different blocks (several notes). The target is the note block's id, or a
    new one that find_pairs adds to ids and fix_container sets. Fills WHOLE_FILE."""
    WHOLE_FILE.clear()
    by_id = set()
    refs = {}
    minted = {}
    for n, root in roots.items():
        for a in root.iter('{%s}a' % XHTML_NS):
            href = a.get('href') or ''
            path, _, frag = href.partition('#')
            if '://' in href or href.startswith(('mailto:', 'data:')):
                continue
            tn = container.href_to_name(path, n) if path else n
            if tn is None or tn not in roots:
                continue
            if frag:
                by_id.add(tn)  # including links inside the file itself
            elif tn != n and ref_ids(a):
                refs.setdefault(tn, []).append((n, a))
    out = {}
    for tn, cites in refs.items():
        body = bodies.get(tn)
        labels = {norm(text_of(a)) for _, a in cites}
        if body is None or tn in by_id or len(labels) > 1:
            continue
        # calibre builds a contents from links when a book has none ("16" for footnote16.html): an entry labelled
        # with the references' own marker is such a copy, not a chapter
        if any(name == tn and not (frag is None and t <= labels and all(MARKER.match(x) for x in t))
               for (name, frag), t in toc.items()):
            continue
        kids = [k for k in body if isinstance(k.tag, str)]
        if len(kids) != 1 or (body.text or '').strip() or any((k.tail or '').strip() for k in body) or \
                any(local(x) in HEADINGS or local(x) == 'nav' for x in body.iter()):
            continue
        declared = [x for x in body.iter() if declared_note(x) and local(x) in NOTE_CONTAINERS]
        if len(declared) > 1:
            continue
        block = note_block(declared[0] if declared else kids[0], body)
        if block is None:
            continue
        links = [b for b in body.iter('{%s}a' % XHTML_NS) if b.get('href')]
        backs_of = {}
        for n, a in cites:
            aids = {(n, i) for i in ref_ids(a)}
            backs_of[a] = [b for b in links if resolve(container, tn, b.get('href')) in aids]
        # several notes in one wrapper, all labelled "*" or numbered again in each chapter
        if len({note_block(b, body) for bs in backs_of.values() for b in bs}) > 1:
            continue
        for n, a in cites:
            backs = backs_of[a]
            if not backs:
                continue
            # text besides the links back and a leading number: "16 Back" alone is not a note
            rest = note_text(block)
            for b in backs:
                rest = rest.replace(norm(text_of(b)), '', 1)
            if not WORD.search(re.sub(r'^[\W_]*(\d{1,4}|[*\u2020\u2021\u00a7]{1,3}|[a-z])(?!\w)', '', rest)):
                continue
            # one id for the note, however many references reach it
            fid = block.get('id') or minted.get(block)
            if not fid:
                fid = minted[block] = next(c for c in ('note-%s%s' % (sorted(ref_ids(a))[0], '-%d' % k if k else '')
                                                       for k in itertools.count()) if (tn, c) not in ids)
                ids[(tn, fid)] = block
            out[a] = (tn, fid)
            WHOLE_FILE[a] = (fid, block)
    return out


def find_pairs(container):
    """List of (doc name, <a> ref, note doc name, note block element)."""
    from calibre.ebooks.oeb.base import OEB_DOCS
    docs = [n for n, mt in container.mime_map.items() if mt in OEB_DOCS]
    roots = {}
    for n in docs:
        try:
            roots[n] = container.parsed(n)
        except Exception:
            continue
    ids = {}
    names = []
    order = {}
    spine = {}
    try:
        for i, (n, _linear) in enumerate(container.spine_names):
            spine.setdefault(n, i)
    except Exception:
        pass
    for n, root in roots.items():
        for k, el in enumerate(root.iter()):
            order[el] = (spine.get(n, len(spine)), k)
            if not isinstance(el.tag, str):
                continue
            if el.get('id'):
                ids.setdefault((n, el.get('id')), el)
            # old HTML (Word, LibreOffice, Project Gutenberg) marks link targets with <a name>; an id wins
            if local(el) == 'a' and el.get('name'):
                names.append(((n, el.get('name')), el))
    for k, el in names:
        ids.setdefault(k, el)
    bodies = {n: next(iter(root.iter('{%s}body' % XHTML_NS)), None) for n, root in roots.items()}
    # a chapter is a destination in the table of contents; a note never is
    toc = toc_targets(container)
    PLAIN_TYPE[0] = container.book_type == 'azw3'
    TEXT_CACHE.clear()
    PROSE_CACHE.clear()
    NOTE_TEXT_CACHE.clear()
    TARGETED.clear()
    whole = whole_file_targets(container, roots, bodies, ids, toc)

    def target_of(n, a):
        return resolve(container, n, a.get('href')) or whole.get(a)
    link_texts = {}
    plain_texts = {}
    starts = {}
    # calibre's own inline contents page (its AZW3 output adds one) mirrors the contents; calibre marks its body,
    # and the mark survives the EPUB 3 upgrade, which removes the guide
    generated_toc = {n for n, b in bodies.items() if b is not None and b.get('id') == 'calibre_generated_inline_toc'}
    for n, root in roots.items():
        for a in root.iter('{%s}a' % XHTML_NS):
            tgt = target_of(n, a)
            # superscript references: what calibre copies into a contents it builds from links (a Word document
            # without headings, Markdown or HTML with few chapters). Contents and navigation entries are not
            # superscript. A whole-file entry is a copy only of a link from another file to that file's start:
            # a chapter's own footnotes and the back links of endnotes land inside it
            # a bracketed marker in prose ("text[1] more") is a reference however it is styled; a bare number after
            # a title ("Poem one 1") is a contents entry
            ref_like = tgt is not None and tgt in ids and (
                is_superscript(a) or 'noteref' in types_of(a) or
                (tgt in toc and BRACKETED.match(re.sub(r'\s+', '', text_of(a))) and in_running_text(a) and
                 marker_back_link(container, n, a, tgt, ids, bodies)))
            if tgt is not None and tgt in ids and not is_superscript(a) and n not in generated_toc and \
                    not any(local(x) == 'nav' for x in a.iterancestors()):
                # plain links: a contents page's own entries ("1 Poem one", "Poem one 1")
                if not ref_like:
                    plain_texts.setdefault(tgt, set()).add(norm(text_of(a)))
                if tgt not in starts:
                    starts[tgt] = at_document_start(ids[tgt], bodies.get(tgt[0]))
                if starts[tgt]:
                    plain_texts.setdefault((tgt[0], None), set()).add(norm(text_of(a)))
            if ref_like and not any(local(x) == 'nav' for x in a.iterancestors()):
                link_texts.setdefault(tgt, set()).add(norm(text_of(a)))
                # a whole-file entry copies only a superscript link; "Poem one 1" on a contents page is plain
                if tgt[0] != n and is_superscript(a):
                    if tgt not in starts:
                        starts[tgt] = at_document_start(ids[tgt], bodies.get(tgt[0]))
                    if starts[tgt]:
                        link_texts.setdefault((tgt[0], None), set()).add(norm(text_of(a)))
            # where another note begins: targets of note-like links, not of contents or page-list entries
            if tgt is not None and tgt in ids and looks_like_marker(a) and (is_superscript(a) or in_running_text(a)) and \
                    not any(local(x) == 'nav' for x in a.iterancestors()):
                TARGETED.add(ids[tgt])
    # calibre builds the contents from the book's links when it finds no chapters (a Word document
    # without heading styles): entries labelled with a link's own marker text are those links, not chapters
    # ... unless a plain link with the same label points at the same place: then the entry copies a contents
    # page's link to a chapter
    toc = {k: v for k, v in toc.items()
           if not (v <= link_texts.get(k, set()) and all(MARKER.match(t) for t in v)
                   and not v & plain_texts.get(k, set()))}
    chapter_like = set()

    pairs = []
    other_citations = []
    for n, root in roots.items():
        for a in root.iter('{%s}a' % XHTML_NS):
            tgt = target_of(n, a)
            if tgt is None:
                continue
            target = ids.get(tgt)
            if target is None:
                continue
            # navigation links, in the navigation document or in a chapter; that document may hold a chapter too
            if any(local(x) == 'nav' for x in a.iterancestors()) or \
                    any(local(x) == 'nav' for x in [target, *target.iterancestors()]):
                continue
            if len(re.sub(r'\s+', '', text_of(a))) > MAX_REF_TEXT and 'noteref' not in types_of(a):
                continue
            # the contents points at the link's target: a chapter (with one exception, below)
            target_in_toc = tgt in toc
            # a link inside an existing note is that note's back link, not a reference
            if any(declared_note(p) for p in a.iterancestors()):
                continue
            # a contents or index entry is a link on its own; a note reference sits in prose
            if not looks_like_marker(a) or not (is_superscript(a) or in_running_text(a)):
                continue
            # a two-way link from a heading is usually a chapter title linking to the contents;
            # a superscript marker in a heading is still a note
            in_heading = any(local(p) in HEADINGS for p in a.iterancestors())
            body = bodies.get(tgt[0])
            block = note_block(target, body)
            if block is not None and len(note_text(block)) > MAX_NOTE_TEXT:
                continue  # before scanning it: thousands of references can point into one long block
            aids = {(n, i) for i in ref_ids(a)}
            # the back link lives in the note: inside the target, or in its block
            supped = any(local(x) == 'sup' for x in [*a.iter(), *a.iterancestors()])
            backs = [b for b in note_elements(block) if local(b) == 'a' and
                     resolve(container, tgt[0], b.get('href')) in aids] \
                if block is not None and local(block) not in HEADINGS and aids else []
            # a back link in a heading is the note's label ("1") or a chapter title pointing at the contents
            has_back = any(looks_like_marker(b) or not any(local(p) in HEADINGS for p in b.iterancestors())
                           for b in backs)
            two_way = has_back and (supped or not in_heading)
            # a note the book declares, or a reference it types, is not second-guessed by the contents
            declared = 'noteref' in types_of(a) or (block is not None and declared_note(block))
            # a plain link that opens its paragraph ("1 Poem one", "1. The Arrival") is a contents entry; a
            # reference that opens one is a superscript, typed as a noteref, or points at a declared note
            if opens_block(a) and not is_superscript(a) and not declared:
                continue
            titled_block = titled_note(a, target, body)
            # Reshaping an FB2 note in EPUB 2 adds a leading back link. Its superscript reference still
            # carries the note text, even when calibre lists the note in the contents or it has a subtitle.
            reshaped_fb2 = two_way and titled_block is block and local(block) == 'div' and opening_link(block) in backs
            if two_way and not (declared or reshaped_fb2) and (tgt[0], None) in toc and at_document_start(block, body):
                chapter_like.add(id(a))
            if not two_way:
                # a reciprocal link that failed the checks above is not a one-way note either,
                # including a heading target that links back from inside itself
                if backs or (aids and any(
                        local(b) == 'a' and resolve(container, tgt[0], b.get('href')) in aids
                        for b in target.iter())):
                    continue
                one_way = titled_block
                # a reference and a note the book both types (epub:type or a DPUB-ARIA role)
                if one_way is None and block is not None and local(block) not in HEADINGS and \
                        'noteref' in types_of(a) and declared_note(block) and \
                        MARKER.match(re.sub(r'\s+', '', text_of(a))):
                    one_way = block
                if one_way is None:
                    if block is not None and not (in_heading or target_in_toc) and \
                            in_running_text(a) and MARKER.fullmatch(ntext(a)):
                        other_citations.append((n, a, tgt[0], block, tgt[1]))
                    continue
                block = one_way
            toc_exempt = reshaped_fb2 or (not two_way and titled_block is not None)
            if target_in_toc and not toc_exempt:
                continue
            if not declared and contents_destination(block, toc, tgt[0],
                                                     skip_self=toc_exempt and (local(block) in HEADINGS or reshaped_fb2)):
                continue  # the contents points at the block, or at a wrapper around it: a chapter
            if len(note_text(block)) > MAX_NOTE_TEXT:
                continue
            # a note holds a heading only as its leading label ("1"); a block with a real heading is a chapter or
            # a section (calibre's FB2 heading notes are the heading's siblings and are not checked here)
            if local(block) not in HEADINGS and not declared and not reshaped_fb2 and has_title(block):
                continue
            if block is a or a in note_elements(block):
                continue
            # which of two linked links is the reference: the one the book types as a noteref; else the one that
            # does not open its paragraph (a note's label does); else the superscript one; else, when both
            # directions qualify, the one read first. Reading order alone misleads: calibre's HTML input can put
            # endnotes early
            if two_way:
                a_typed, b_typed = 'noteref' in types_of(a), any('noteref' in types_of(b) for b in backs)
                a_open, b_open = opens_block(a), any(opens_block(b) for b in backs)
                # (a superscript arrow, "↩", is a back link however it is styled)
                a_sup = is_superscript(a)
                b_sup = any(is_superscript(b) and MARKER.match(re.sub(r'\s+', '', text_of(b))) for b in backs)
                # the pair reads both ways only when the back link is itself a note marker with the id the
                # reference points at
                symmetric = any(tgt[1] in ref_ids(b) and looks_like_marker(b) for b in backs)
                if a_typed != b_typed:
                    if not a_typed:
                        continue
                elif a_open != b_open:
                    if a_open:
                        continue
                elif a_sup != b_sup:
                    if not a_sup:
                        continue
                elif symmetric and order.get(a, (0, 0)) >= order.get(block, (0, 0)):
                    continue
            elif order.get(a, (0, 0)) >= order.get(block, (0, 0)):
                continue
            pairs.append((n, a, tgt[0], block, tgt[1]))
    # a file the contents lists whole, opening with the target of a lone link, is a chapter
    # notes referenced from other files; a chapter's own footnotes are referenced from inside it
    per_file = {}
    for n, a, tn, block, frag in pairs:
        if n != tn:
            per_file.setdefault(tn, set()).add(frag)
    pairs = [p for p in pairs if not (id(p[1]) in chapter_like and len(per_file.get(p[2], ())) <= 1)]
    # a block that holds several notes (one <div> around all of them) cannot be one pop-up
    # (only references that qualify count: index entries and page links also point into notes)
    targets = {}
    for n, a, tn, block, frag in pairs:
        targets.setdefault(block, set()).add(frag)
    shared = {b for b, frags in targets.items() if len(frags) > 1}
    pairs = [p for p in pairs if p[3] not in shared]
    # a reference that sits inside another note is that note's back link, not a reference
    inside = set()
    for p in pairs:
        inside.update(note_elements(p[3]))
    pairs = [p for p in pairs if p[1] not in inside]
    # <dl><dt>[1]</dt><dd>text</dd>...</dl>: convertible only when every <dt> is a note
    blocks = {p[3] for p in pairs}
    bad = set()
    lists = {}
    for b in blocks:
        if local(b) != 'dt':
            continue
        dl = b.getparent()
        if dl not in lists:  # once per list: a notes list can hold thousands of notes
            kids = [k for k in dl if isinstance(k.tag, str)]
            terms = [k for k in kids if local(k) == 'dt']
            lists[dl] = local(dl) == 'dl' and bool(kids) and local(kids[0]) == 'dt' and \
                all(local(k) in {'dt', 'dd'} for k in kids) and all(k in blocks for k in terms) and \
                all(len(dt_group(k)) >= 2 for k in terms)
        if not lists[dl]:
            bad.add(b)
    pairs = [p for p in pairs if p[3] not in bad]
    if other_citations:
        # A note may link back to just one citation. Other occurrences of the same marker in prose
        # can cite it too, once an independent pair confirms the exact destination.
        confirmed = {(tn, frag, block, ntext(a)) for n, a, tn, block, frag in pairs}
        for n, a, tn, block, frag in other_citations:
            if a not in inside and (tn, frag, block, ntext(a)) in confirmed:
                pairs.append((n, a, tn, block, frag))
        pairs.sort(key=lambda p: order[p[1]])
    return [p[:4] for p in pairs], len(shared)


def has_title(block):
    """The block holds a heading that is not its leading marker label: a chapter or a section."""
    # (an empty anchor before the label, <a id="n"/><h3>1</h3>, does not count as content)
    first = next((x for x in block if isinstance(x.tag, str) and (text_of(x) or len(x))), None)
    for h in block.iter():
        if local(h) in HEADINGS and not (h is first and MARKER.match(re.sub(r'\s+', '', text_of(h)))):
            return True
    return False


def dl_to_asides(dl):
    """Replace a notes list with one <aside epub:type="footnote"> per <dt>/<dd> group."""
    from lxml import etree
    parent, pos = dl.getparent(), dl.getparent().index(dl)
    asides, cur = [], None
    for kid in list(dl):
        if not isinstance(kid.tag, str):
            continue
        if local(kid) == 'dt':
            cur = etree.Element('{%s}aside' % XHTML_NS)
            cur.set(ETYPE, 'footnote')
            asides.append(cur)
        kid.tag = '{%s}div' % XHTML_NS
        for el in kid.iter():
            # the new aside is the note now; a typed element inside it would become a second one
            if not isinstance(el.tag, str):
                continue
            for attr in (ETYPE, 'type', 'role'):
                vals = (el.get(attr) or '').split()
                if (NOTE_TYPES | NOTE_ROLES) & set(vals):
                    left = [t for t in vals if t not in NOTE_TYPES | NOTE_ROLES]
                    if left:
                        el.set(attr, ' '.join(left))
                    else:
                        el.attrib.pop(attr, None)
        cur.append(kid)
    for attr in ('class', 'style', 'hidden', 'title', 'lang', '{http://www.w3.org/XML/1998/namespace}lang', 'dir'):
        if attr in dl.attrib:  # hidden="" is as hidden as hidden="hidden"
            for x in asides:
                x.set(attr, dl.get(attr))
    if dl.get('id') and not asides[0].get('id'):
        # links to the list itself keep a target
        asides[0].set('id', dl.get('id'))
    asides[-1].tail = dl.tail
    parent.remove(dl)
    for i, x in enumerate(asides):
        parent.insert(pos + i, x)
    return len(asides)


def remove_keeping_tail(el):
    parent, prev = el.getparent(), el.getprevious()
    if el.tail:
        if prev is not None:
            prev.tail = (prev.tail or '') + el.tail
        else:
            parent.text = (parent.text or '') + el.tail
    parent.remove(el)


CONTENT = {'img', 'svg', 'object', 'math', 'video', 'audio', 'iframe'}
LEAD_BLOCKS = {'p', 'div', 'blockquote', 'section', 'aside', 'li', 'dd', 'dt', 'dl', 'ol', 'ul'}
WORD = re.compile(r'\w')


def links_back(container, tn, link, refs):
    return local(link) == 'a' and bool(link.get('href')) and resolve(container, tn, link.get('href')) in refs


def empty_anchor(el):
    return local(el) == 'a' and not el.get('href') and not len(el) and not WORD.search(el.text or '')


def lead_block(note):
    """The block that holds the note's first content: the note itself, or the first nested block it opens with."""
    el = note
    while not WORD.search(el.text or ''):
        kid = next((x for x in el if isinstance(x.tag, str) and not empty_anchor(x)), None)
        if kid is None or local(kid) not in LEAD_BLOCKS:
            break
        if any(WORD.search(x.tail or '') for x in el[:el.index(kid)]):
            break  # words before the nested block belong to the outer one
        el = kid
    return el


def lead_position(block):
    """Index in block after its leading empty anchors, and whether words precede that point."""
    i = 0
    if WORD.search(block.text or ''):
        return 0
    while i < len(block) and (not isinstance(block[i].tag, str) or empty_anchor(block[i])):
        i += 1
        if WORD.search(block[i - 1].tail or ''):
            break  # the note's words start right after this anchor
    return i


def opening_link(note):
    """The link the note opens with: the first thing in reading order that is a word, an image or a link,
    if that is a link. Punctuation and formatting around it ("[<a>1</a>]") do not count."""
    def walk(el):
        if not isinstance(el.tag, str):
            return 'tail' if WORD.search(el.tail or '') else None
        if local(el) == 'a' and el.get('href'):
            return el
        if local(el) in CONTENT or WORD.search(el.text or ''):
            return 'words'
        for kid in el:
            found = walk(kid)
            if found is not None:
                return found if found != 'tail' else 'words'
            if WORD.search(kid.tail or ''):
                return 'words'
        return None
    for part in dt_group(note) if local(note) == 'dt' else (note,):
        found = walk(part)
        if found is not None:
            return None if isinstance(found, str) else found
        if WORD.search(part.tail or ''):
            break
    return None


def starts_with_link(container, tn, note, refs):
    """The note's first content is a link back to one of its references (its number)."""
    link = opening_link(note)
    return link is not None and links_back(container, tn, link, refs)


def shows(el):
    """The element or its tail holds something a reader sees."""
    if not isinstance(el.tag, str):
        return bool(WORD.search(el.tail or ''))
    return local(el) in CONTENT or bool(WORD.search(el.text or '')) or bool(WORD.search(el.tail or ''))


def trailing(link, note):
    """Nothing but whitespace or punctuation follows the link inside the note."""
    if WORD.search(link.tail or ''):
        return False
    after = False
    for el in note.iter():
        if el is link:
            after = True
            continue
        if not after or link in el.iterancestors():
            continue
        if shows(el):
            return False
    for anc in link.iterancestors():
        if anc is note:
            break
        if WORD.search(anc.tail or ''):
            return False
    return True


def only_holds(holder, link):
    """The holder contains the link and nothing else that shows."""
    if WORD.search(holder.text or ''):
        return False
    for el in holder.iter():
        if el is holder or el is link or link in el.iterancestors():
            continue
        if shows(el):
            return False
    return not WORD.search(link.tail or '')


def final_note(container, n, a, index):
    """The note element a reference points at, after marking. index caches {name: {id: element}}."""
    tgt = resolve(container, n, a.get('href'))
    if tgt is None:
        return None
    if tgt[0] not in index:
        els = [el for el in container.parsed(tgt[0]).iter() if isinstance(el.tag, str)]
        index[tgt[0]] = {}
        for el in els:  # an id wins over an <a name> of the same value
            if el.get('id'):
                index[tgt[0]].setdefault(el.get('id'), el)
        for el in els:
            if local(el) == 'a' and el.get('name'):
                index[tgt[0]].setdefault(el.get('name'), el)
    el = index[tgt[0]].get(tgt[1])
    return None if el is None else next((x for x in [el, *el.iterancestors()] if is_note(x)), None)


def by_note(container, pairs, marked):
    """Each note once, with every reference that points at it, in reading order: [(note, tn, [(n, a), ...])]."""
    out = {}
    index = {}
    for n, a, tn, block in pairs:
        note = final_note(container, n, a, index) if marked else block
        if note is not None:
            out.setdefault(id(note), (note, tn, []))[2].append((n, a))
    return list(out.values())


def direct_note_links(note, cites, dry):
    """Apple Books opens the typed note when a citation points to it directly.
    An empty anchor at the start has the same reading position as the note."""
    links = {}
    for _, ref in cites:
        frag = unquote(ref.get('href').partition('#')[2])
        if frag and frag != note.get('id'):
            links.setdefault(frag, []).append(ref)
    if not links:
        return False

    changed = False
    for anchor in note.iter('{%s}a' % XHTML_NS):
        frag = anchor.get('id')
        if frag not in links or not empty_anchor(anchor) or not at_document_start(anchor, note):
            continue
        if dry:
            return True
        if note.get('id'):
            # Keep both existing ids for other links, changing only the recognised citations.
            for ref in links[frag]:
                path = ref.get('href').partition('#')[0]
                ref.set('href', path + '#' + quote(note.get('id'), safe=''))
        else:
            note.set('id', anchor.attrib.pop('id'))
            if anchor.get('name') == frag:
                del anchor.attrib['name']
        changed = True
    return changed


def tidy_note(container, note, tn, cites, *, mark, dry=False):
    """Shape a note the way a Kindle reads it. cites lists (document, reference) for every reference to the note.
    A Kindle ignores footnote markup in sideloaded books and shows a note from its target up to the next link, so
    a "Back" link and a number heading before the next note leak into the pop-up. Drop short back links at the end
    of the note (keeping their ids), fold a heading holding the note's number into it, and start the note with its
    number as a link back: that link ends the previous note's pop-up. Amazon's Kindle Publishing Guidelines show
    notes in this shape."""
    from lxml import etree
    changed = False
    if local(note) in HEADINGS:
        # The FB2 reference targets a heading followed by the note's paragraphs.
        if dry:
            return True
        note = wrap_heading_note(note, mark=False)
        changed = True
    # In EPUB 2 the term holds the number and its descriptions hold the text.
    descriptions = dt_group(note)[1:] if local(note) == 'dt' else []
    n, a = cites[0]
    refs = {(m, i) for m, r in cites for i in ref_ids(r)}
    number = re.sub(r'[\[\]()\s.]', '', text_of(a)) or norm(text_of(a))
    kept = []

    # 1. short back links at the very end of the note, last first, until none is left
    while True:
        opener = opening_link(note)
        end = next((p for p in reversed(descriptions) if text_of(p) or any(local(x) in CONTENT for x in p.iter())), note)
        b = next((x for x in reversed(list(end.iter('{%s}a' % XHTML_NS))) if links_back(container, tn, x, refs)
                  and x is not opener and len(norm(text_of(x))) <= 30 and trailing(x, end)), None)
        if b is None:
            break
        holder = b.getparent()
        gone = holder if holder is not end and holder.getparent() is not None and only_holds(holder, b) else b
        rest = norm(' '.join(text_of(p) for p in (note, *descriptions))).replace(norm(text_of(gone)), '', 1)
        if opener is not None and links_back(container, tn, opener, refs):
            rest = rest.replace(norm(text_of(opener)), '', 1)  # the number label is not the note's text
        rest = re.sub(r'^[\W_]*(\d{1,4}|[*\u2020\u2021\u00a7]{1,3}|[a-z])(?!\w)', '', rest)  # nor is a plain one
        if not WORD.search(rest):
            break  # the link holds all of the note's words
        if dry:
            return True
        kept[:0] = [i for x in gone.iter() for i in targets_of(x)]
        remove_keeping_tail(gone)
        changed = True
    # 2. headings holding the note's number, right before the note or opening it
    while True:
        prev = note.getprevious()
        while prev is not None and not isinstance(prev.tag, str):
            prev = prev.getprevious()
        block = lead_block(note)
        i = lead_position(block)
        first = block[i] if not WORD.search(block.text or '') and i < len(block) \
            and not (i and WORD.search(block[i - 1].tail or '')) else None
        h = next((x for x in (prev, first) if x is not None and isinstance(x.tag, str) and local(x) in HEADINGS
                  and re.sub(r'[\[\]()\s.]', '', text_of(x)) == number), None)
        if h is None:
            break
        if dry:
            return True
        kept[:0] = [i for x in h.iter() for i in targets_of(x)]
        remove_keeping_tail(h)
        changed = True
    # 3. the note starts with its number as a link back
    link = opening_link(note)
    if link is None or not links_back(container, tn, link, refs):
        if dry:
            return True
        rid = next(iter(ref_ids(a)), None)
        if rid is None:
            taken = {x.get('id') for x in container.parsed(n).iter() if isinstance(x.tag, str) and x.get('id')}
            base, k = 'fnref-' + (note.get('id') or 'note'), 1
            rid = base
            while rid in taken:
                k += 1
                rid = '%s-%d' % (base, k)
            a.set('id', rid)
        link = etree.Element('{%s}a' % XHTML_NS)
        link.set('href', container.name_to_href(n, tn) + '#' + rid)
        block = lead_block(note)
        i = lead_position(block)
        if i:
            text = block[i - 1].tail or ''
        else:
            text = block.text or ''
        plain = re.match(r'\s*([\[(]?%s[\])]?\.?)(?=\s|$)' % re.escape(number), text)
        # or as an inline element: <sup>1</sup> The note
        kid = block[i] if not text.strip() and len(block) > i else None
        label = kid is not None and isinstance(kid.tag, str) and \
            local(kid) in {'sup', 'span', 'b', 'strong', 'i', 'em', 'small'} and \
            not any(local(x) == 'a' for x in kid.iter()) and re.sub(r'[\[\]()\s.]', '', text_of(kid)) == number
        if plain:  # the note already starts with its number as text: link that number instead of adding another
            link.text = plain.group(1)
            link.tail = text[plain.end():]
        elif label:
            block.remove(kid)
            link.tail, kid.tail = kid.tail, None
            link.append(kid)
        else:
            link.text = number
            link.tail = '. ' + text.lstrip()
        if i:
            block[i - 1].tail = None
        else:
            block.text = None
        block.insert(i, link)
        changed = True
    # ids of removed links and headings stay as targets, just before the number
    for i in kept:
        anchor = etree.Element('{%s}a' % XHTML_NS)
        anchor.set('id', i)
        link.addprevious(anchor)
    if mark and container.book_type == 'epub' and direct_note_links(note, cites, dry):
        return True
    return changed


def marker_back_link(container, n, a, tgt, ids, bodies):
    """The target's block links back to the reference with a marker ("[1]"): a note, not a poem or a section whose
    "Contents" link returns to a contents page."""
    block = note_block(ids[tgt], bodies.get(tgt[0]))
    if block is None:
        return False
    aids = {(n, i) for i in ref_ids(a)}
    if not aids:
        return False
    return any(local(b) == 'a' and MARKER.match(re.sub(r'\s+', '', text_of(b))) and
               resolve(container, tgt[0], b.get('href')) in aids for b in note_elements(block))


def targets_of(el):
    """The fragment names an element answers to: its id, and an <a name> of old HTML."""
    if not isinstance(el.tag, str):
        return []
    return list(dict.fromkeys(i for i in (el.get('id'), el.get('name') if local(el) == 'a' else None) if i))


def unmarked(pairs):
    """Pairs still to mark, and marked ones whose reference links to the whole note file."""
    return [p for p in pairs if p[1] in WHOLE_FILE or
            not ('noteref' in types_of(p[1], marked=True) and is_note(p[3], marked=True))]


def add_note_markup(container, epub_version):
    """AZW3 and EPUB 3 always take markup. EPUB 2 follows the output preference."""
    if container.book_type == 'azw3' or container.opf_version_parsed.major >= 3:
        return True
    if epub_version is None:
        from calibre.ebooks.conversion.config import load_defaults
        epub_version = load_defaults('epub_output').get('epub_version', '2')
    return epub_version == '3'


def fix_container(container, log=print, epub_version=None):
    """Return counts of processed references and notes. A book requiring no changes stays untouched."""
    from calibre.ebooks.oeb.parse_utils import ensure_namespace_prefixes
    from calibre.ebooks.oeb.polish.upgrade import upgrade_book

    pairs, shared = find_pairs(container)
    if shared:
        log('footnotes: skipped %d blocks that hold several notes each' % shared)
    if not pairs:
        return 0, 0
    mark = add_note_markup(container, epub_version)
    todo = unmarked(pairs) if mark else []
    if mark and container.opf_version_parsed.major < 3:
        if not todo and not any(tidy_note(container, note, tn, cites, mark=mark, dry=True)
                                for note, tn, cites in by_note(container, pairs, marked=True)):
            return 0, 0
        upgrade_book(container, lambda m: None, remove_ncx=False)
        # the upgrade re-parses and replaces documents; find the pairs again on the new trees
        pairs, shared = find_pairs(container)
        todo = unmarked(pairs)
    changed = set()
    notes = set()
    lists = []
    for n, a, tn, block in todo:
        types = (a.get(ETYPE) or '').split()
        if 'noteref' not in types:
            a.set(ETYPE, ' '.join(types + ['noteref']))
        if a in WHOLE_FILE:
            # a whole-file link opens the file, not the pop-up: point it at the note
            fid, el = WHOLE_FILE[a]
            if not el.get('id'):
                el.set('id', fid)
            a.set('href', a.get('href').partition('#')[0] + '#' + quote(el.get('id'), safe=''))
        changed.update((n, tn))
        if block in notes:
            continue
        notes.add(block)
        if local(block) == 'dt':
            if block.getparent() not in lists:
                lists.append(block.getparent())
            continue
        if local(block) in HEADINGS:
            wrap_heading_note(block)
            continue
        if local(block) != 'li':
            block.tag = '{%s}aside' % XHTML_NS
        btypes = [t for t in (block.get(ETYPE) or '').split() if t not in {'footnote', 'endnote', 'rearnote'}]
        block.set(ETYPE, ' '.join(btypes + ['footnote']))
    for dl in lists:
        dl_to_asides(dl)
    processed_refs = {a for n, a, tn, block in todo}
    for note, tn, cites in by_note(container, pairs, marked=mark):
        if tidy_note(container, note, tn, cites, mark=mark):
            changed.update([tn] + [m for m, r in cites])
            processed_refs.update(a for n, a in cites)
    for n in changed:
        if mark:
            root = ensure_namespace_prefixes(container.parsed(n), {'epub': EPUB_NS})
            container.replace(n, root)
        container.dirty(n)
    return len(processed_refs), len({block for n, a, tn, block in pairs if a in processed_refs})


def open_book(src, tdir):
    from calibre.ebooks.oeb.polish.container import get_container
    from calibre.utils.logging import Log
    quiet = Log()
    quiet.filter_level = Log.ERROR
    return get_container(src, log=quiet, tdir=tdir, tweak_mode=True)


def fix_file(src, dst, log=print, epub_version=None):
    """Write the fixed book to dst and return (pairs, notes); (0, 0) and no dst when nothing to do."""
    import tempfile
    with tempfile.TemporaryDirectory() as tdir:
        container = open_book(src, tdir)
        pairs, notes = fix_container(container, log, epub_version)
        if pairs:
            container.commit(dst)
    return pairs, notes


def survey(container, epub_version=None):
    """Read-only description of what fix_container would do, for reports."""
    pairs, shared = find_pairs(container)
    mark = add_note_markup(container, epub_version)
    pending = {p[1] for p in unmarked(pairs)} if mark else set()
    for note, tn, cites in by_note(container, pairs, marked=mark):
        if tidy_note(container, note, tn, cites, mark=mark, dry=True):
            pending.update(a for n, a in cites)
    todo = [p for p in pairs if p[1] in pending]
    sample = [(text_of(a)[:10], text_of(b)[:70]) for n, a, tn, b in todo[:: max(1, len(todo) // 6)]]
    tags = {}
    for p in todo:
        tags[local(p[3])] = tags.get(local(p[3]), 0) + 1
    return {'pairs': len(pairs), 'todo': len(todo), 'shared_blocks': shared, 'note_tags': tags,
            'epub': container.opf_version_parsed.major, 'sample': sample}


def main(args):
    """Command line: survey BOOK..., fix SRC DST, fixall OUTDIR BOOK... Returns the exit status."""
    import argparse
    import json
    import os
    import tempfile
    if args and args[0] == '--':
        args = args[1:]
    parser = argparse.ArgumentParser(usage='%(prog)s [--epub-version 2|3] {survey BOOK... | fix SRC DST | fixall OUTDIR BOOK...}')
    parser.add_argument('--epub-version', choices=('2', '3'), help="override calibre's EPUB output version")
    parser.add_argument('command', choices=('survey', 'fix', 'fixall'))
    parser.add_argument('paths', nargs='*')
    try:
        options = parser.parse_intermixed_args(args)
    except SystemExit as e:
        return e.code
    paths = options.paths
    if not paths or (options.command == 'fix' and len(paths) != 2) or (options.command == 'fixall' and len(paths) < 2):
        parser.print_usage()
        return 2
    status = 0
    if options.command == 'survey':
        for p in paths:
            try:
                with tempfile.TemporaryDirectory() as tdir:
                    print(json.dumps({'file': p, **survey(open_book(p, tdir), options.epub_version)}, ensure_ascii=False))
            except Exception as e:
                print(json.dumps({'file': p, 'error': repr(e)}, ensure_ascii=False))
                status = 1
    elif options.command == 'fix':
        src, dst = paths
        if os.path.exists(dst):
            print('refusing to overwrite %s' % dst)
            return 2
        pairs, notes = fix_file(src, dst, epub_version=options.epub_version)
        print(json.dumps({'pairs': pairs, 'notes': notes}))
        # nothing written: exit non-zero so "fix A B && calibredb add_format ID B" stops
        status = 0 if pairs else 3
    else:
        outdir, used = paths[0], set()
        for p in paths[1:]:
            base, ext = os.path.splitext(os.path.basename(p))
            name, k = base + ext, 1
            while name in used or os.path.exists(os.path.join(outdir, name)):
                k += 1
                name = '%s-%d%s' % (base, k, ext)
            used.add(name)
            try:
                pairs, notes = fix_file(p, os.path.join(outdir, name), epub_version=options.epub_version)
                print(json.dumps({'file': p, 'out': os.path.join(outdir, name) if pairs else None,
                                  'pairs': pairs, 'notes': notes}, ensure_ascii=False))
            except Exception as e:
                print(json.dumps({'file': p, 'error': repr(e)}, ensure_ascii=False))
                status = 1
    return status


if __name__ == '__main__':
    # calibre-debug -e footnotes.py -- survey BOOK.epub ...
    # calibre-debug -e footnotes.py -- fix SRC.epub DST.epub
    # calibre-debug -e footnotes.py -- fixall OUTDIR BOOK.epub ...
    import sys
    sys.exit(main(sys.argv[1:]))
