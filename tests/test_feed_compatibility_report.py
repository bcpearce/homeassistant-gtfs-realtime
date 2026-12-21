from collections.abc import AsyncIterator, Awaitable, Iterable
from pathlib import Path
from typing import Any

import pytest

from hooks import check_feed_compatibility
from hooks.check_feed_compatibility import _html_report, _markdown_report


def test_markdown_report_escapes_table_values() -> None:
    feeds = {"feed|one": {"name": "Transit\nLine"}}
    results = {"feed|one": ("Failed", "Unauthorized | denied")}

    report = _markdown_report(feeds, results)

    assert (
        "| 0 | feed\\|one | Transit<br>Line | ❌ Failed | Unauthorized \\| denied |"
        in report
    )


def test_markdown_report_includes_summary_and_feed_indices() -> None:
    feeds = {
        "feed-a": {"name": "A"},
        "feed-b": {"name": "B"},
        "feed-c": {"name": "C"},
        "feed-d": {"name": "D"},
    }
    # Results arrive in a different order than feeds.json; the index must
    # still reflect the feed's position in the input file.
    results = {
        "feed-c": ("Failed", "Auth Missing"),
        "feed-a": ("Success", ""),
        "feed-d": ("Success", ""),
        "feed-b": ("Unsure", ""),
    }

    report = _markdown_report(feeds, results)

    assert "| ✅ Success | 2 |" in report
    assert "| ❌ Failed | 1 |" in report
    assert "| ❔ Unsure | 1 |" in report
    assert "| **Total** | **4** |" in report
    assert "| 2 | feed-c | C | ❌ Failed | 🔐 Auth Missing |" in report
    assert "| 0 | feed-a | A | ✅ Success |  |" in report
    assert report.index("## Summary") < report.index("## Feeds")


def test_html_report_is_escaped_and_includes_interactive_filters() -> None:
    feeds = {"feed<one>": {"name": "<Transit>"}}
    results = {"feed<one>": ("Failed", "<script>alert(1)</script>")}

    report = _html_report(feeds, results)

    assert '<td data-label="Feed ID">feed&lt;one&gt;</td>' in report
    assert '<td data-label="Name">&lt;Transit&gt;</td>' in report
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in report
    assert "https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css" in report
    assert 'src="data:image/svg+xml;base64,' in report
    assert 'alt="GTFS Realtime for Home Assistant"' in report
    assert 'href="https://github.com/bcpearce/homeassistant-gtfs-realtime"' in report
    assert (
        "https://my.home-assistant.io/redirect/hacs_repository/"
        "?owner=bcpearce&amp;repository=homeassistant-gtfs-realtime"
        "&amp;category=Integration"
    ) in report
    assert 'class="last-updated">Last updated: <time datetime="' in report
    assert " UTC</time></p>" in report
    assert (
        "https://cdn.jsdelivr.net/npm/@mdi/font@7.4.47/css/materialdesignicons.min.css"
        in report
    )
    assert (
        'title="Toggle light/dark/auto" aria-label="Toggle light/dark/auto"' in report
    )
    assert 'const themeModes = ["auto", "light", "dark"];' in report
    assert "mdi-theme-light-dark" in report
    assert "mdi-white-balance-sunny" in report
    assert "mdi-weather-night" in report
    assert 'class="report-header"' in report
    assert "justify-content: space-between" in report
    assert 'class="project-footer"' in report
    assert "position: fixed" in report
    assert "background-color: var(--pico-background-color, Canvas)" in report
    assert ".project-badges img { display: block; height: 1.5rem;" in report
    assert 'class="mdi mdi-unfold-more-horizontal sort-indicator"' in report
    assert 'icon = ascending ? "mdi-arrow-up" : "mdi-arrow-down"' in report
    assert 'id="feed-search"' in report
    assert 'id="status-filter"' in report
    assert 'data-sort="3"' in report


async def test_feeds_uses_one_result_for_summary_and_html(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    feeds = {"feed-one": {"name": "Transit", "realtime_feeds": {}, "static_feeds": {}}}
    calls: list[str] = []

    async def fake_test_feed(
        feed_id: str,
        feed: dict[str, object],
        headers: dict[str, str] | None,
        params: list[str] | None,
        session: object,
        *,
        calls_per_second: float | None = None,
        delay_start: float = 0.0,
    ) -> tuple[str, str]:
        calls.append(feed_id)
        return "Success", ""

    def fake_tqdm(
        iterable: Iterable[Awaitable[Any]], **kwargs: Any
    ) -> AsyncIterator[Any]:
        async def iterate() -> AsyncIterator[Any]:
            for task in iterable:
                yield await task

        return iterate()

    monkeypatch.setattr(check_feed_compatibility, "async_test_feed", fake_test_feed)
    monkeypatch.setattr(check_feed_compatibility, "tqdm", fake_tqdm)
    html_output = tmp_path / "report.html"

    await check_feed_compatibility.test_feeds(feeds, "md", html_output=html_output)

    assert calls == ["feed-one"]
    assert "| 0 | feed-one | Transit | ✅ Success |  |" in capsys.readouterr().out
    assert '<td data-label="Status">✅ Success</td>' in html_output.read_text()
