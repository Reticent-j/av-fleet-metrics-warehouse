"""Build the DuckDB warehouse: raw -> staging -> marts, then run data-quality checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"

BUILD_ORDER: tuple[str, ...] = (
    "00_raw.sql",
    "staging/01_trips.sql",
    "staging/02_events.sql",
    "marts/01_schema.sql",
    "marts/02_load.sql",
)


@dataclass(frozen=True)
class CheckResult:
    name: str
    description: str
    violations: int
    sample: pd.DataFrame

    @property
    def passed(self) -> bool:
        return self.violations == 0


class DataQualityError(RuntimeError):
    """Raised when any data-quality check finds violating rows."""


def read_sql(relative: str, **params: str) -> str:
    text = (SQL_DIR / relative).read_text(encoding="utf-8")
    for key, value in params.items():
        text = text.replace("{" + key + "}", value)
    return text


def build(db_path: Path | str, raw_dir: Path) -> duckdb.DuckDBPyConnection:
    """Create (or rebuild) the warehouse and return an open connection."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(db_path).unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    raw = raw_dir.resolve().as_posix()
    for step in BUILD_ORDER:
        con.execute(read_sql(step, raw_dir=raw))
    return con


def run_checks(con: duckdb.DuckDBPyConnection, raise_on_failure: bool = True) -> list[CheckResult]:
    """Run every ``sql/checks/*.sql``; each query returns the rows that violate it."""
    results = []
    for path in sorted((SQL_DIR / "checks").glob("*.sql")):
        sql = path.read_text(encoding="utf-8")
        description = sql.splitlines()[0].removeprefix("--").strip()
        df = con.execute(sql).df()
        results.append(CheckResult(path.stem, description, len(df), df.head(5)))
    failed = [r for r in results if not r.passed]
    if failed and raise_on_failure:
        names = ", ".join(f"{r.name} ({r.violations})" for r in failed)
        raise DataQualityError(f"data-quality checks failed: {names}")
    return results


def quarantine_summary(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return con.execute(
        """
        SELECT 'trip' AS entity, reject_reason, count(*) AS rows
        FROM staging.trip_rejects GROUP BY ALL
        UNION ALL
        SELECT 'event', reject_reason, count(*) FROM staging.event_rejects GROUP BY ALL
        UNION ALL
        SELECT 'event', 'duplicate_delivery',
               (SELECT count(*) FROM raw.events) - (SELECT count(*) FROM staging.events_deduped)
        ORDER BY entity, reject_reason
        """
    ).df()


def query(con: duckdb.DuckDBPyConnection, metric_file: str) -> pd.DataFrame:
    return con.execute(read_sql(f"metrics/{metric_file}")).df()
