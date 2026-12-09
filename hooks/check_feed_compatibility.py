#!/usr/bin/python
"""Script for checking compatibility in `feeds.json`"""

import argparse
import asyncio
import base64
import html
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from pprint import pprint
from typing import Any

from aiohttp import ClientResponseError, ClientSession
from gtfs_station_stop.feed_subject import FeedSubject
from gtfs_station_stop.schedule import async_build_schedule
from tqdm.asyncio import tqdm

REPORT_FORMATS = ["md", "dict"]
STATUS_DICT = {
    "Success": "✅",
    "Failed": "❌",
    "Auth Provided": "🔓",
    "Auth Missing": "🔐",
    "Unsure": "❔",
}

URL_PARAM_PLACEHOLDERS = {"[ApiKey]": "{0}", "[appID]": "{0}"}


def _markdown_cell(value: str) -> str:
    """Escape a value for a Markdown table cell."""
    return value.replace("|", r"\|").replace("\r\n", "<br>").replace("\n", "<br>")


def _markdown_report(
    feeds: dict[str, dict[str, Any]], results: dict[str, tuple[str, str]]
) -> str:
    """Format feed results as a GitHub Actions summary."""
    lines = [
        "# Feed Compatibility",
        "",
        "| Feed ID | Name | Status | Details |",
        "| ------- | ---- | ------ | ------- |",
    ]
    for feed_id, (status, notice) in results.items():
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_cell(feed_id),
                    _markdown_cell(str(feeds[feed_id]["name"])),
                    _markdown_cell(f"{STATUS_DICT.get(status, '❔')} {status}").strip(),
                    _markdown_cell(f"{STATUS_DICT.get(notice, '')} {notice}").strip(),
                )
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def _html_report(
    feeds: dict[str, dict[str, Any]], results: dict[str, tuple[str, str]]
) -> str:
    """Format feed results as a searchable, sortable static HTML report."""
    logo_path = Path(__file__).resolve().parent.parent / "resources" / "logo.svg"
    logo_data = base64.b64encode(logo_path.read_bytes()).decode("ascii")
    generated_at = datetime.now(UTC)
    last_updated = generated_at.strftime("%Y-%m-%d %H:%M UTC")
    last_updated_iso = generated_at.isoformat(timespec="seconds").replace("+00:00", "Z")
    rows = []
    for feed_id, (status, notice) in results.items():
        rows.append(
            '<tr data-status="{}">'
            '<td data-label="Feed ID">{}</td>'
            '<td data-label="Name">{}</td>'
            '<td data-label="Status">{} {}</td>'
            '<td data-label="Details">{} {}</td>'
            "</tr>".format(
                html.escape(status, quote=True),
                html.escape(feed_id),
                html.escape(str(feeds[feed_id]["name"])),
                html.escape(STATUS_DICT.get(status, "❔")),
                html.escape(status),
                html.escape(STATUS_DICT.get(notice, "")),
                html.escape(notice) or "—",
            )
        )
    body_rows = "\n".join(rows)
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="color-scheme" content="light dark">
    <title>Feed Compatibility</title>
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css">
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@mdi/font@7.4.47/css/materialdesignicons.min.css">
    <style>
      :root {{ color-scheme: light dark; }}
      main.container {{ padding-bottom: 5rem; }}
      .report-header {{ display: flex; align-items: center; justify-content: space-between; gap: 1rem; }}
      .brand {{ display: flex; align-items: center; gap: 1rem; }}
      .brand h1 {{ margin-bottom: 0; }}
      .brand-logo {{ width: 5rem; height: auto; }}
      .project-footer {{ position: fixed; right: 0; bottom: 0; left: 0; z-index: 10; padding: 0.5rem 1rem; border-top: 1px solid var(--muted-border-color); background-color: var(--pico-background-color, Canvas); }}
      .project-badges {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 0.75rem; margin: 0; }}
      .project-badges img {{ display: block; height: 1.5rem; width: auto; }}
      #theme-toggle {{ width: 3rem; height: 3rem; padding: 0; border-radius: 50%; display: grid; place-items: center; }}
      #theme-toggle .mdi {{ font-size: 1.5rem; line-height: 1; }}
      th button {{ all: unset; cursor: pointer; font-weight: bold; }}
      .sort-indicator {{ margin-left: 0.25rem; font-size: 1rem; }}
      th button:focus-visible {{ outline: 2px solid currentColor; }}
      #result-count {{ margin-bottom: 0.5rem; }}
      @media (max-width: 640px) {{
        .report-header {{ gap: 0.5rem; }}
        .brand {{ gap: 0.5rem; }}
        .brand-logo {{ width: 3.25rem; }}
        .brand h1 {{ font-size: clamp(1.1rem, 4vw, 1.5rem); }}
        #theme-toggle {{ width: 2.75rem; height: 2.75rem; flex: 0 0 2.75rem; }}
        table thead {{
          position: absolute;
          width: 1px;
          height: 1px;
          padding: 0;
          overflow: hidden;
          clip: rect(0, 0, 0, 0);
          white-space: nowrap;
          clip-path: inset(50%);
        }}
        table, tbody, tr, td {{ display: block; width: 100%; }}
        tbody tr {{
          margin-bottom: 1rem;
          padding: 0.5rem;
          border: 1px solid var(--muted-border-color);
          border-radius: var(--border-radius);
        }}
        tbody td {{
          display: grid;
          grid-template-columns: minmax(6rem, 32%) 1fr;
          gap: 0.75rem;
          padding: 0.4rem;
          border: 0;
        }}
        tbody td::before {{ content: attr(data-label); font-weight: bold; }}
      }}
    </style>
  </head>
  <body>
    <main class="container">
      <header class="report-header">
        <div class="brand">
          <img class="brand-logo" src="data:image/svg+xml;base64,{logo_data}" alt="GTFS Realtime for Home Assistant">
          <h1>Feed Compatibility</h1>
        </div>
        <button id="theme-toggle" class="outline secondary" type="button" title="Toggle light/dark/auto" aria-label="Toggle light/dark/auto">
          <span class="mdi mdi-theme-light-dark" aria-hidden="true"></span>
        </button>
      </header>
      <p class="last-updated">Last updated: <time datetime="{last_updated_iso}">{last_updated}</time></p>
      <section aria-label="Feed filters">
        <div class="grid">
          <label for="feed-search">Search feeds
            <input id="feed-search" type="search" placeholder="Search ID, name, status, or details">
          </label>
          <label for="status-filter">Filter by status
            <select id="status-filter">
              <option value="">All statuses</option>
              <option value="Success">Success</option>
              <option value="Failed">Failed</option>
              <option value="Unsure">Unsure</option>
            </select>
          </label>
        </div>
        <p id="result-count" aria-live="polite"></p>
      </section>
      <figure>
        <table>
          <thead>
            <tr>
              <th scope="col" aria-sort="none"><button type="button" data-sort="0">Feed ID <span class="mdi mdi-unfold-more-horizontal sort-indicator" aria-hidden="true"></span></button></th>
              <th scope="col" aria-sort="none"><button type="button" data-sort="1">Name <span class="mdi mdi-unfold-more-horizontal sort-indicator" aria-hidden="true"></span></button></th>
              <th scope="col" aria-sort="none"><button type="button" data-sort="2">Status <span class="mdi mdi-unfold-more-horizontal sort-indicator" aria-hidden="true"></span></button></th>
              <th scope="col" aria-sort="none"><button type="button" data-sort="3">Details <span class="mdi mdi-unfold-more-horizontal sort-indicator" aria-hidden="true"></span></button></th>
            </tr>
          </thead>
          <tbody>
{body_rows}
          </tbody>
        </table>
      </figure>
      <footer class="project-footer">
        <nav class="project-badges" aria-label="Project links">
          <a href="https://github.com/bcpearce/homeassistant-gtfs-realtime">
            <img src="https://img.shields.io/badge/GitHub-Repository-181717?logo=github&logoColor=white" alt="GitHub repository">
          </a>
          <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=bcpearce&amp;repository=homeassistant-gtfs-realtime&amp;category=Integration">
            <img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open this repository in the Home Assistant Community Store">
          </a>
        </nav>
      </footer>
    </main>
    <script>
      const tableBody = document.querySelector("tbody");
      const rows = Array.from(tableBody.rows);
      const search = document.querySelector("#feed-search");
      const statusFilter = document.querySelector("#status-filter");
      const resultCount = document.querySelector("#result-count");
      const themeToggle = document.querySelector("#theme-toggle");
      const themeIcon = themeToggle.querySelector(".mdi");
      const themeModes = ["auto", "light", "dark"];
      const themeIcons = {{
        auto: "mdi-theme-light-dark",
        light: "mdi-white-balance-sunny",
        dark: "mdi-weather-night"
      }};
      const sortButtons = document.querySelectorAll("th button[data-sort]");
      let themeMode = "auto";

      function filterRows() {{
        const query = search.value.trim().toLocaleLowerCase();
        const status = statusFilter.value;
        let visible = 0;
        for (const row of rows) {{
          const matches = row.textContent.toLocaleLowerCase().includes(query)
            && (!status || row.dataset.status === status);
          row.hidden = !matches;
          if (matches) visible += 1;
        }}
        resultCount.textContent = `Showing ${{visible}} of ${{rows.length}} feeds`;
      }}

      search.addEventListener("input", filterRows);
      statusFilter.addEventListener("change", filterRows);

      sortButtons.forEach((button) => {{
        button.addEventListener("click", () => {{
          const column = Number(button.dataset.sort);
          const heading = button.closest("th");
          const ascending = heading.getAttribute("aria-sort") !== "ascending";
          document.querySelectorAll("thead th").forEach((th) => th.setAttribute("aria-sort", "none"));
          heading.setAttribute("aria-sort", ascending ? "ascending" : "descending");
          sortButtons.forEach((sortButton) => {{
            const sortHeading = sortButton.closest("th");
            const indicator = sortButton.querySelector(".sort-indicator");
            let icon = "mdi-unfold-more-horizontal";
            if (sortButton === button) {{
              icon = ascending ? "mdi-arrow-up" : "mdi-arrow-down";
            }}
            indicator.className = `mdi ${{icon}} sort-indicator`;
            if (sortButton !== button) {{
              sortHeading.setAttribute("aria-sort", "none");
            }}
          }});
          rows.sort((a, b) => {{
            const comparison = a.cells[column].textContent.trim().localeCompare(
              b.cells[column].textContent.trim(),
              undefined,
              {{ numeric: true, sensitivity: "base" }}
            );
            return ascending ? comparison : -comparison;
          }});
          rows.forEach((row) => tableBody.append(row));
        }});
      }});

      function setThemeMode(mode) {{
        themeMode = mode;
        if (mode === "auto") {{
          document.documentElement.removeAttribute("data-theme");
        }} else {{
          document.documentElement.dataset.theme = mode;
        }}
        themeIcon.className = `mdi ${{themeIcons[mode]}}`;
      }}

      themeToggle.addEventListener("click", () => {{
        const nextMode = (themeModes.indexOf(themeMode) + 1) % themeModes.length;
        setThemeMode(themeModes[nextMode]);
      }});

      filterRows();
    </script>
  </body>
</html>
"""


def _repr_without_query(e: ClientResponseError) -> str:
    """Similar to str(e), but without query string which may contain sensitive params."""
    url = e.request_info.url.with_query(None)
    return f"{e.status}, message={e.message}, {url} (query may be hidden)"


def _replace_placeholders(s: str) -> str:
    """Replace user-friendly placeholders in feeds.json with a python-formattable brace."""
    tmp = s
    for ph, replacement in URL_PARAM_PLACEHOLDERS.items():
        tmp = tmp.replace(ph, replacement)
    return tmp


async def async_test_feed(
    feed_id: str,
    feed: dict[str, Any],
    headers: dict[str, str] | None,
    params: list[str] | None,
    session: ClientSession,
    *,
    calls_per_second: float | None = None,
    delay_start: float = 0.0,
) -> tuple[str, str]:
    """Test a single feed."""
    if params is None:
        params = []
    status = "Failed"
    notice = ""
    try:
        await asyncio.sleep(delay_start)
        for realtime in feed["realtime_feeds"].values():
            rt = _replace_placeholders(realtime)
            subject = FeedSubject([rt.format(*params)], headers=headers)
            subject.max_api_calls_per_second = calls_per_second
            await subject.async_update(session)
        for static in feed["static_feeds"].values():
            st = _replace_placeholders(static)
            await async_build_schedule(
                st.format(*params),  # ty: ignore[invalid-argument-type]
                session=session,
                headers=headers,
            )
        status = "Success"
        if headers:
            notice = "Auth Provided"
    except* ClientResponseError as eg:
        response_errors = [
            e for e in eg.exceptions if isinstance(e, ClientResponseError)
        ]
        status_codes = [e.status for e in response_errors]
        notice = ",".join(f"{e.status}: {e.message}" for e in response_errors)
        status = "Failed"
        if any(sc in status_codes for sc in [401, 403]):
            print(
                f"Failed to authenticate the {feed_id} feed, an authentication header may be required",
                file=sys.stderr,
            )
            for e in eg.exceptions:
                print(f" * {_repr_without_query(e)}", file=sys.stderr)  # ty: ignore[invalid-argument-type]
            if bool(headers):
                print(
                    " * Headers were provided, check the credentials and retry",
                    file=sys.stderr,
                )
        elif 429 in status_codes:
            notice = "API Limit Exceeded"
            status = "Unsure"
        else:
            print(f"Exceptions occurred processing feed {feed_id}: ", file=sys.stderr)
            for e in eg.exceptions:
                print(
                    f" * {_repr_without_query(e)}",  # ty: ignore[invalid-argument-type]
                    file=sys.stderr,
                )
    except* IndexError:
        print(f"Index error, {feed_id} requires a URL param that was not provided")
        notice = "Missing URL parameter"
    except* Exception as eg:  # noqa BLE001
        # fallthrough is failed
        print(f"Exceptions occurred processing feed {feed_id}: ", file=sys.stderr)
        for e in eg.exceptions:
            print(f" * {e}", file=sys.stderr)
    return status, notice


async def test_feeds(
    feeds: dict[str, dict[str, Any]],
    output_format: str = "dict",
    headers_map: dict[str, dict[str, str]] | None = None,
    params_map: dict[str, list[str]] | None = None,
    *,
    calls_per_second: float | None = None,
    sleep_between_tasks: float = 0.0,
    html_output: Path | None = None,
) -> dict[str, tuple[str, str]]:
    """Test several feeds and report the valid ones."""
    if output_format not in REPORT_FORMATS:
        raise ValueError(
            f"Report type {output_format} is not one of the allowed types in {REPORT_FORMATS}"
        )
    headers_map = headers_map or {}
    params_map = params_map or {}
    tasks = {}

    async with ClientSession() as session:
        for i, (feed_id, feed) in enumerate(feeds.items()):
            header_key = ""
            for key in headers_map:
                if re.search(key, feed_id):
                    header_key = key  # only match the first
                    break
            params_key = ""
            for key in params_map:
                if re.search(key, feed_id):
                    params_key = key  # only match the first
                    break

            tasks[feed_id] = asyncio.create_task(
                async_test_feed(
                    feed_id,
                    feed,
                    headers_map.get(header_key),
                    params_map.get(params_key),
                    session,
                    calls_per_second=calls_per_second,
                    delay_start=i * sleep_between_tasks,
                )
            )

        async for _ in tqdm(asyncio.as_completed(tasks.values()), total=len(feeds)):
            pass

        results = {feed_id: task.result() for feed_id, task in tasks.items()}

    if output_format == "dict":
        pprint(results)
    elif output_format == "md":
        print(_markdown_report(feeds, results), end="")
    if html_output is not None:
        html_output.write_text(_html_report(feeds, results), encoding="utf-8")

    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Tool for checking validity of the feeds"
    )
    parser.add_argument("input_file", help="Input feed file")
    parser.add_argument(
        "--output-format",
        "-f",
        help=f"Output format for reporting, {REPORT_FORMATS}",
        default="dict",
    )
    parser.add_argument(
        "--html-output",
        type=Path,
        help="Write a static HTML report to this path",
    )
    parser.add_argument(
        "--auth-header",
        "-a",
        metavar="KEY=VALUE",
        nargs="*",
        help="Additional headers to include when making feed requests, should be in the form of <feed_id_regex>='<header>'",
        default=None,
    )
    parser.add_argument(
        "--url-param",
        "-u",
        metavar="KEY=VALUE",
        nargs="*",
        help="""
        URL parameters to include when making feed requests, should be in the form <feed_id_regex>='<parameter>'
        The parameter will 
        """,
        default=None,
    )
    parser.add_argument(
        "--calls-per-second",
        "-c",
        help="Calls per second to keep feed subjects limited to.",
        type=float,
        default=None,
    )
    parser.add_argument(
        "--sleep-between-tasks",
        "-s",
        help="Sleep time between queuing tasks to help stay under API limits",
        type=float,
        default=0.0,
    )
    args = parser.parse_args()

    auth: dict[str, dict[str, str]] = {}
    params: dict[str, list[str]] = {}
    for feed_id_to_auth_header in args.auth_header or []:
        feed_id, auth_header = feed_id_to_auth_header.split("=")
        if len(auth_header) > 0:
            header_key, header_value = (x.strip() for x in auth_header.split(":"))
            auth[feed_id] = {header_key: header_value}

    for feed_id_to_url_param in args.url_param or []:
        feed_id, url_param = feed_id_to_url_param.split("=")
        params[feed_id] = [url_param.strip()]

    with open(args.input_file, "rb") as json_f:
        feeds = json.load(json_f)

    asyncio.run(
        test_feeds(
            feeds,
            args.output_format,
            auth,
            params,
            calls_per_second=args.calls_per_second,
            sleep_between_tasks=args.sleep_between_tasks,
            html_output=args.html_output,
        )
    )
