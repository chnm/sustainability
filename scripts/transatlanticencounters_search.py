#!/usr/bin/env python3
"""Static search for the flattened transatlanticencounters.rrchnm.org copy.

The header form on every page submitted to Omeka's /search, and the "Search
Items" form to items/browse?search=..., neither of which exists in a static
copy. This replaces both with Pagefind, whose index is built from the pages and
committed with them (the deploy only copies files):

- every page's header form submits to search.html, without Omeka's hidden
  query_type and record_types[] inputs;
- item, collection and simple pages carry data-pagefind-body, so listings,
  tag pages and the maps are not indexed twice; items also carry Collection
  and Tag filters and their square thumbnail (not the "No image available"
  placeholder);
- search.html and items/search.html are generated from about.html and
  items/tags.html, so they keep the site's header, navigation and footer.

Idempotent: a second run changes nothing. Then rebuild the index:

    python3 scripts/transatlanticencounters_search.py
    cd transatlanticencounters && rm -rf pagefind && npx -y pagefind@1.5.2

Pagefind never deletes its earlier output, so rebuild from an empty pagefind/
or stale fragments get committed alongside the new ones.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "transatlanticencounters"

OLD_ACTION = 'action="https://transatlanticencounters.rrchnm.org/search"'
HIDDEN_INPUT = re.compile(
    r'\s*<input type="hidden" name="(?:query_type|record_types\[\])"[^>]*>'
)
CONTENT_OPEN = re.compile(r'<article id="content" role="main"[^>]*>')
# Every indexed page carries a Type filter: it scopes items/search.html to
# items, and offers Item / Collection / Page on search.html.
CONTENT_INDEXED = '<article id="content" role="main" data-pagefind-body data-pagefind-filter="type:{kind}">'
CONTENT_RE = re.compile(r'<article id="content" role="main"[^>]*>.*?</article>', re.S)

# Simple pages worth finding by keyword; the rest are listings or maps.
SIMPLE_PAGES = ["about.html", "bibliography.html", "contact.html"]

COLLECTION_BLOCK = re.compile(r'(<div id="collection" class="element">.*?</div>)', re.S)
FIRST_MEDIA = re.compile(r'<li\s+data-src="[^"]*"\s+data-thumb="[^"]*"', re.S)
PLACEHOLDER_ALT = 'alt="No image available"'

TITLE_RE = re.compile(r"<title>.*?</title>", re.S)
SITE_NAME = "Transatlantic Encounters: Latin American Artists in Interwar Paris"

PAGEFIND_HEAD = """<link href="{p}pagefind/pagefind-ui.css" rel="stylesheet" type="text/css">
<style>
/* Pagefind's defaults, tuned to the theme and to WCAG 2.2 AA contrast on its
   cream background. */
#search {{
  --pagefind-ui-scale: 0.9;
  --pagefind-ui-primary: #1d3557;
  --pagefind-ui-text: #222;
  --pagefind-ui-background: #fff;
  --pagefind-ui-border: #6b6b6b;
  --pagefind-ui-tag: #eee;
  --pagefind-ui-font: inherit;
}}
#search .pagefind-ui__result-link {{ text-decoration: underline; }}
</style>
</head>"""

SEARCH_SCRIPT = """<script src="{p}pagefind/pagefind-ui.js"></script>
<script>
window.addEventListener('DOMContentLoaded', function () {{
  var ui = new PagefindUI({{
    element: '#search',
    showSubResults: false,
    showImages: true,
    showEmptyFilters: false,
    {extra}
  }});
  // The header box submits ?query=; run it here and keep it in the box.
  var q = new URLSearchParams(window.location.search).get('query');
  if (q) {{
    var box = document.getElementById('query');
    if (box) {{ box.value = q; }}
    ui.triggerSearch(q);
  }}
}});
</script>
</body>"""

SEARCH_BODY = """<article id="content" role="main">
<h1>{heading}</h1>
{intro}
<div id="search"></div>
<noscript><p>Search needs JavaScript. You can still browse the
<a href="{p}items/browse%3Fcollection=1&amp;page=1.html">artists</a>, the
<a href="{p}items/browse%3Fcollection=2&amp;page=1.html">galleries</a> or the
<a href="{p}items/tags.html">subjects</a>.</p></noscript>
</article>"""

PAGES = {
    # target: (source page whose chrome it reuses, heading, intro, extra UI options)
    "search.html": (
        "about.html",
        "Search",
        "<p>Search the artists, galleries and pages of the archive.</p>",
        "",
    ),
    # Built separately (FACETED_*): the Default UI draws no filters until a
    # keyword is typed, which would leave an advanced search page blank.
    "items/search.html": ("items/tags.html", "Search items", "", ""),
}

# items/search.html: Omeka's "Search Items" form, rebuilt on Pagefind's core API
# so the filters are on screen before anything is typed and filter-only
# browsing works. Adapted from 20.rrchnm.org/items/search.html.
FACETED_HEAD = """<style>
#facets fieldset { border: 1px solid #6b6b6b; margin: 0 0 1em; padding: 0.5em 1em; }
#facets legend { font-weight: bold; padding: 0 0.25em; }
#facets .facet-value { display: block; padding: 0.3em 0; min-height: 24px; }
#facets .facet-values { max-height: 20em; overflow-y: auto; }
#item-query { font-size: 1em; padding: 0.4em; width: 100%; max-width: 30em; box-sizing: border-box; }
#results { padding-left: 1.5em; }
#results li { margin-bottom: 1em; }
#results mark { background: #fff3a3; color: inherit; }
</style>
</head>"""

FACETED_BODY = """<article id="content" role="main">
<h1>Search items</h1>
<noscript><p>Search needs JavaScript. You can still browse the
<a href="browse%3Fcollection=1&amp;page=1.html">artists</a>, the
<a href="browse%3Fcollection=2&amp;page=1.html">galleries</a> or the
<a href="tags.html">subjects</a>.</p></noscript>
<form id="facets" role="search" aria-label="Search items">
  <p><label for="item-query">Keyword</label><br>
  <input type="search" id="item-query" name="query" autocomplete="off"></p>
  <p>Narrow the artists and galleries by collection or subject. Choosing two
  values in one group finds items with either.</p>
  <div id="facet-groups"></div>
  <p><button type="button" id="facet-reset">Clear all filters</button></p>
</form>
<h2 id="results-heading">Results</h2>
<p id="results-status" role="status" aria-live="polite">Loading the search index&hellip;</p>
<ol id="results" aria-labelledby="results-heading"></ol>
<p id="results-more-wrap" hidden><button type="button" id="results-more">Show more items</button></p>
</article>"""

FACETED_SCRIPT = """<script type="module">
  const PAGE = 20;
  // Pagefind filter key -> heading shown on the page.
  const GROUPS = { collection: 'Collection', subject: 'Subject' };
  const state = {};
  let pagefind = null, results = [], shown = 0, universe = {};
  const $ = (id) => document.getElementById(id);
  // The index also holds the collections and the about, bibliography and
  // contact pages; this page lists items only.
  const SCOPE = { type: { any: ['Item'] } };

  function selectedFilters() {
    // Every group is wrapped in `any`: a bare array means AND, and no item is
    // in both collections.
    const out = Object.assign({}, SCOPE);
    for (const [g, v] of Object.entries(state)) { if (v.size) { out[g] = { any: [...v] }; } }
    return out;
  }

  function readUrl() {
    const params = new URLSearchParams(window.location.search);
    for (const raw of params.getAll('filter')) {
      const i = raw.indexOf(':');
      if (i < 0) { continue; }
      const g = raw.slice(0, i), v = raw.slice(i + 1);
      if (GROUPS[g] && v) { (state[g] = state[g] || new Set()).add(v); }
    }
    return params.get('query') || '';
  }

  function writeUrl(q) {
    const url = new URL(window.location);
    url.searchParams.delete('filter');
    for (const [g, vs] of Object.entries(state)) { for (const v of vs) { url.searchParams.append('filter', g + ':' + v); } }
    if (q) { url.searchParams.set('query', q); } else { url.searchParams.delete('query'); }
    window.history.replaceState(null, '', url);
  }

  function renderFacets(counts) {
    // Values come from the whole index, so ticking one never hides its
    // siblings; counts say how many items ticking a value would show.
    const wrap = $('facet-groups');
    wrap.textContent = '';
    for (const g of Object.keys(GROUPS)) {
      const names = Object.keys(universe[g] || {}).sort((a, b) => a.localeCompare(b));
      if (!names.length) { continue; }
      const fs = document.createElement('fieldset');
      const lg = document.createElement('legend');
      lg.textContent = GROUPS[g];
      fs.appendChild(lg);
      const list = document.createElement('div');
      list.className = 'facet-values';
      for (const name of names) {
        const id = 'facet-' + g + '-' + names.indexOf(name);
        const label = document.createElement('label');
        label.className = 'facet-value';
        label.htmlFor = id;
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.id = id;
        box.checked = !!(state[g] && state[g].has(name));
        box.addEventListener('change', () => {
          const set = state[g] = state[g] || new Set();
          if (box.checked) { set.add(name); } else { set.delete(name); }
          if (!set.size) { delete state[g]; }
          search();
        });
        label.appendChild(box);
        label.appendChild(document.createTextNode(' ' + name + ' (' + ((counts[g] || {})[name] || 0) + ')'));
        list.appendChild(label);
      }
      fs.appendChild(list);
      wrap.appendChild(fs);
    }
  }

  function renderPage() {
    const slice = results.slice(shown, shown + PAGE);
    Promise.all(slice.map((r) => r.data())).then((data) => {
      for (const d of data) {
        const li = document.createElement('li');
        const a = document.createElement('a');
        a.href = d.url;
        a.textContent = (d.meta && d.meta.title) || d.url;
        li.appendChild(a);
        if (d.excerpt) {
          const p = document.createElement('p');
          p.innerHTML = d.excerpt;  // Pagefind escapes it and adds <mark>.
          li.appendChild(p);
        }
        $('results').appendChild(li);
      }
      shown += slice.length;
      $('results-more-wrap').hidden = shown >= results.length;
    });
  }

  async function facetCounts(q) {
    // One search per group with that group's own selections removed, so a
    // count answers "how many items would ticking this add?".
    const out = {};
    for (const g of Object.keys(GROUPS)) {
      const f = selectedFilters();
      delete f[g];
      const r = await pagefind.search(q || null, { filters: f });
      out[g] = r.filters[g] || {};
    }
    return out;
  }

  async function search() {
    if (!pagefind) { return; }
    const q = $('item-query').value.trim();
    writeUrl(q);
    $('results-status').textContent = 'Searching…';
    const f = selectedFilters();
    // With no keyword and no filter, this lists every item.
    const r = await pagefind.search(q || null, { filters: f });
    results = r.results;
    shown = 0;
    $('results').textContent = '';
    $('results-status').textContent = results.length === 1 ? '1 item' : results.length + ' items';
    // Rebuilding the facets replaces the checkbox that has focus; put focus
    // back on its successor (ids are stable) so keyboard users keep their place.
    const focused = document.activeElement && document.activeElement.id;
    renderFacets(await facetCounts(q));
    if (focused && focused.startsWith('facet-') && $(focused)) { $(focused).focus(); }
    renderPage();
  }

  window.addEventListener('DOMContentLoaded', () => {
    const initial = readUrl();
    $('item-query').value = initial;
    import('../pagefind/pagefind.js').then(async (pf) => {
      await pf.options({ excerptLength: 30 });
      await pf.init();
      pagefind = pf;
      universe = await pf.filters();
      search();
    }).catch(() => { $('results-status').textContent = 'The search index could not be loaded.'; });
    let t;
    $('item-query').addEventListener('input', () => { clearTimeout(t); t = setTimeout(search, 250); });
    $('facets').addEventListener('submit', (e) => { e.preventDefault(); search(); });
    $('facet-reset').addEventListener('click', () => {
      for (const k of Object.keys(state)) { delete state[k]; }
      search();
    });
    $('results-more').addEventListener('click', renderPage);
  });
</script>
</body>"""


def read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def write(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def prefix(rel: str) -> str:
    return "../" * rel.count("/")


def fix_header_form(text: str, rel: str) -> str:
    if OLD_ACTION not in text:
        return text
    head, sep, rest = text.partition(OLD_ACTION)
    form, end, tail = rest.partition("</form>")
    form = HIDDEN_INPUT.sub("", form)
    return f'{head}action="{prefix(rel)}search.html"{form}{end}{tail}'


def index_content(text: str, kind: str) -> str:
    return CONTENT_OPEN.sub(CONTENT_INDEXED.format(kind=kind), text, count=1)


def fix_item(text: str) -> str:
    text = index_content(text, "Item")
    text = COLLECTION_BLOCK.sub(
        lambda m: m.group(1).replace("<a href=", '<a data-pagefind-filter="collection" href=', 1)
        if "data-pagefind-filter" not in m.group(1) else m.group(1),
        text,
        count=1,
    )
    # "Subject", as the site's navigation names its tags.
    text = text.replace('rel="tag">', 'rel="tag" data-pagefind-filter="subject">')
    if PLACEHOLDER_ALT in text:
        # Pagefind falls back to a page's first image, which here is one of the
        # 240 copies of the "No image available" graphic; leave it out of the
        # index so these results show no thumbnail.
        # ="all": a bare data-pagefind-ignore drops only the text, and Pagefind
        # would still take the image.
        text = text.replace('<ul id="itemfiles" class="solo" data-pagefind-ignore>', '<ul id="itemfiles" class="solo">', 1)
        text = text.replace('<ul id="itemfiles" class="solo">', '<ul id="itemfiles" class="solo" data-pagefind-ignore="all">', 1)
    elif "data-pagefind-meta" not in text:
        text = FIRST_MEDIA.sub(lambda m: m.group(0) + ' data-pagefind-meta="image[data-thumb]"', text, count=1)
    return text


def make_search_page(rel: str) -> str:
    src, heading, intro, extra = PAGES[rel]
    p = prefix(rel)
    text = read(ROOT / src)
    # The chrome comes from a page at the same depth, so relative links hold.
    assert prefix(src) == p, (src, rel)
    text = TITLE_RE.sub(f"<title>{heading} · {SITE_NAME}</title>", text, count=1)
    if rel == "items/search.html":
        text = CONTENT_RE.sub(lambda m: FACETED_BODY, text, count=1)
        text = text.replace("</head>", FACETED_HEAD, 1)
        return text.replace("</body>", FACETED_SCRIPT, 1)
    text = CONTENT_RE.sub(
        lambda m: SEARCH_BODY.format(heading=heading, intro=intro, p=p), text, count=1
    )
    text = text.replace("</head>", PAGEFIND_HEAD.format(p=p), 1)
    text = text.replace("</body>", SEARCH_SCRIPT.format(p=p, extra=extra), 1)
    return text


def apply() -> int:
    changed = 0
    for path in sorted(ROOT.rglob("*.html")):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("pagefind/") or rel in PAGES:
            continue
        text = read(path)
        new = fix_header_form(text, rel)
        if rel.startswith("items/show/"):
            new = fix_item(new)
        elif rel.startswith("collections/show/"):
            new = index_content(new, "Collection")
        elif rel in SIMPLE_PAGES:
            new = index_content(new, "Page")
        if new != text:
            write(path, new)
            changed += 1
    # Generated last, from pages that already carry the fixed header form.
    for rel in PAGES:
        new = make_search_page(rel)
        path = ROOT / rel
        if not path.exists() or read(path) != new:
            write(path, new)
            changed += 1
    return changed


def selfcheck() -> None:
    problems = []
    for path in sorted(ROOT.rglob("*.html")):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("pagefind/"):
            continue
        text = read(path)
        if OLD_ACTION in text or 'name="record_types[]"' in text:
            problems.append(f"{rel}: Omeka search form left")
        indexed = "data-pagefind-body" in text
        want = (
            rel.startswith(("items/show/", "collections/show/")) or rel in SIMPLE_PAGES
        ) and rel not in PAGES
        if indexed != want:
            problems.append(f"{rel}: data-pagefind-body {'unexpected' if indexed else 'missing'}")
        if rel in PAGES and "pagefind" not in text:
            problems.append(f"{rel}: no Pagefind search")
    if problems:
        print("\n".join(problems[:20]), file=sys.stderr)
        sys.exit(f"selfcheck: {len(problems)} problems")
    print("selfcheck: ok")


if __name__ == "__main__":
    print(f"changed {apply()} files")
    selfcheck()
