"""The site has no links to its source code (QDT rule).

The repository can become private, and the demo must still look complete.
So no page links to github.com (also not to GitHub Actions run logs), and no
page shows the words "Source code".
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
BUILT = ROOT / "_site"
FORBIDDEN = re.compile(r"github\.com|source code", re.IGNORECASE)


def visible_parts(html: str) -> tuple[str, str]:
    """Return (the page without style and script blocks, its visible text)."""
    body = re.sub(r"<(style|script)\b.*?</\1>", "", html, flags=re.S | re.I)
    return body, re.sub(r"<[^>]+>", " ", body)


def page_problems(html: str) -> list[str]:
    body, text = visible_parts(html)
    found = re.findall(r"""href=["'][^"']*github\.com[^"']*""", body, re.I)
    found += re.findall(r"source code", text, re.I)
    return found


def test_quarto_settings_add_no_github_links():
    config = (SITE / "_quarto.yml").read_text(encoding="utf-8")
    assert "repo-url" not in config
    assert "repo-actions" not in config
    assert not FORBIDDEN.search(config)


def test_page_sources_have_no_source_code_links():
    sources = list(SITE.glob("*.qmd")) + list((SITE / "R").glob("*.R"))
    assert sources
    bad = [p.name for p in sources if FORBIDDEN.search(p.read_text(encoding="utf-8"))]
    assert bad == []


def test_the_check_finds_links_and_ignores_css_comments():
    assert page_problems('<a href="https://github.com/quantdt/x">Code</a>')
    assert page_problems('<a href="/x">Source code</a>')
    assert page_problems('<p>See the source code.</p>')
    assert not page_problems('<style>/* see https://github.com/quarto-dev/quarto-cli/issues/4556 */</style><p>Data</p>')


@pytest.mark.skipif(not BUILT.exists(), reason="the site is not built")
def test_no_built_page_links_to_the_source_code():
    pages = list(BUILT.rglob("*.html"))
    assert pages
    bad = {p.relative_to(BUILT).as_posix(): page_problems(p.read_text(encoding="utf-8"))[:2] for p in pages}
    assert {k: v for k, v in bad.items() if v} == {}
