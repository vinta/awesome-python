from datetime import UTC, datetime
from subprocess import CompletedProcess
from unittest.mock import patch

import fetch_pypi_downloads_via_bigquery as bigquery
import fetch_pypi_downloads_via_clickpy as clickpy


def test_download_queries_count_the_same_30_complete_utc_days():
    with (
        patch.object(clickpy, "datetime", wraps=datetime) as clock,
        patch.object(clickpy.httpx2, "post") as post,
        patch.object(bigquery.subprocess, "run") as run,
    ):
        clock.now.return_value = datetime(2024, 3, 1, 0, 1, tzinfo=UTC)
        post.return_value.json.return_value = {"data": []}
        run.return_value = CompletedProcess([], 0, stdout="[]")

        clickpy.fetch_clickpy(["requests"])
        bigquery.fetch_bigquery(["requests"], dry_run=False)

    clickpy_sql = post.call_args.kwargs["content"]
    bigquery_sql = run.call_args.args[0][-1]
    assert "date >= DATE '2024-01-31' AND date < DATE '2024-03-01'" in clickpy_sql
    assert "DATE(timestamp) >= DATE '2024-01-31' AND DATE(timestamp) < DATE '2024-03-01'" in bigquery_sql
    clock.now.assert_called_with(UTC)
