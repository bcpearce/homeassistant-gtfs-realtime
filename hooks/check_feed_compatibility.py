#!/usr/bin/python
"""Script for checking compatibility in `feeds.json`"""

import argparse
import asyncio
import base64
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from pprint import pprint
from typing import Any

from aiohttp import ClientResponseError, ClientSession
from google.transit import gtfs_realtime_pb2
from gtfs_station_stop.schedule import async_build_schedule
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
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
REPORT_TEMPLATE_ENV = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parent / "templates"),
    autoescape=select_autoescape(("html",)),
    undefined=StrictUndefined,
)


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
    feed_rows = [
        {
            "feed_id": feed_id,
            "name": str(feeds[feed_id]["name"]),
            "status": status,
            "notice": notice,
            "status_icon": STATUS_DICT.get(status, "❔"),
            "notice_icon": STATUS_DICT.get(notice, ""),
        }
        for feed_id, (status, notice) in results.items()
    ]
    generated_at = datetime.now(UTC)
    last_updated = generated_at.strftime("%Y-%m-%d %H:%M UTC")
    last_updated_iso = generated_at.isoformat(timespec="seconds").replace("+00:00", "Z")
    template = REPORT_TEMPLATE_ENV.get_template("feed_compatibility.html")
    return template.render(
        feed_rows=feed_rows,
        last_updated=last_updated,
        last_updated_iso=last_updated_iso,
        logo_data=logo_data,
    )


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


def _stop_identity_notice(feed: gtfs_realtime_pb2.FeedMessage) -> str:
    """Warn when a realtime feed cannot be matched by stop_id alone.

    A feed whose trip_updates carry no stop_id and only stop_sequence (e.g. TriMet)
    parses fine but yields no arrivals unless stops are resolved from the static
    stop_times by (trip_id, stop_sequence). This surfaces that case, which a plain
    fetch-and-parse compatibility check otherwise reports as a clean success.
    """
    trip_updates = with_stop_id = with_stop_sequence = 0
    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        trip_updates += 1
        for stu in entity.trip_update.stop_time_update:
            if stu.stop_id:
                with_stop_id += 1
            if "stop_sequence" in stu:
                with_stop_sequence += 1
    if trip_updates and with_stop_id == 0 and with_stop_sequence > 0:
        return "stop_sequence only (no stop_id); requires static stop_times resolution"
    return ""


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
    notices: list[str] = []
    try:
        await asyncio.sleep(delay_start)
        for realtime in feed["realtime_feeds"].values():
            rt = _replace_placeholders(realtime)
            uri = rt.format(*params)
            if calls_per_second:
                await asyncio.sleep(1.0 / calls_per_second)
            async with session.get(uri, headers=headers) as resp:
                resp.raise_for_status()
                data = await resp.read()
            parsed = gtfs_realtime_pb2.FeedMessage()
            parsed.ParseFromString(data)
            if identity_notice := _stop_identity_notice(parsed):
                notices.append(identity_notice)
        for static in feed["static_feeds"].values():
            st = _replace_placeholders(static)
            await async_build_schedule(
                st.format(*params),  # ty: ignore[invalid-argument-type]
                session=session,
                headers=headers,
            )
        status = "Success"
        if headers:
            notices.append("Auth Provided")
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
    if status == "Success" and notices:
        notice = "; ".join(notices)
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
