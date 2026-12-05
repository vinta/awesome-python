from subprocess import CompletedProcess
from unittest.mock import patch

import fetch_pypi_downloads_via_bigquery as bigquery
import fetch_pypi_downloads_via_clickpy as clickpy


def test_download_queries_count_the_same_30_complete_utc_days():
    with (
        patch.object(clickpy.httpx2, "post") as post,
        patch.object(bigquery.subprocess, "run") as run,
    ):
        post.return_value.json.return_value = {"data": []}
        run.return_value = CompletedProcess([], 0, stdout="[]")

        clickpy.fetch_clickpy(["requests"])
        bigquery.fetch_bigquery(["requests"], dry_run=False)

    clickpy_sql = " ".join(post.call_args.kwargs["content"].split())
    bigquery_sql = " ".join(run.call_args.args[0][-1].split())
    assert "toDate(now('UTC')) AS utc_today" in clickpy_sql
    assert "date >= utc_today - 30 AND date < utc_today" in clickpy_sql
    assert "DATE(timestamp) >= CURRENT_DATE() - 30 AND DATE(timestamp) < CURRENT_DATE()" in bigquery_sql
