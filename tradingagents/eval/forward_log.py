"""Cryptographic SHA-256 forward paper-trading log with 45-day public release filter."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from tradingagents.dataflows.symbols import safe_ticker_component

MIN_PUBLIC_LAG_DAYS = 45


def compute_config_hash(config: dict[str, Any]) -> str:
    """Deterministic SHA-256 hash of behavior-relevant configuration fields."""
    excluded = {
        "results_dir",
        "data_cache_dir",
        "memory_log_path",
        "checkpoint_enabled",
        "llm_max_retries",
        "india_pit_sqlite_path",
    }
    relevant = {k: config[k] for k in sorted(config) if k not in excluded}
    canonical = json.dumps(relevant, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def canonical_commitment_payload(record: dict[str, Any]) -> str:
    """Build the canonical JSON string hashed to form ``commitment_sha256``."""
    payload = {
        "date": str(record["date"]),
        "ticker": str(record["ticker"]).upper(),
        "rating": str(record["rating"]),
        "decision_digest": str(record["decision_digest"]),
        "model": str(record["model"]),
        "config_hash": str(record["config_hash"]),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def decision_digest(decision_text: str) -> str:
    """SHA-256 digest of the full private decision text (so wording edits cannot slip by)."""
    return hashlib.sha256((decision_text or "").encode("utf-8")).hexdigest()


def commit_forward_call(
    *,
    ticker: str,
    trade_date: str,
    rating: str,
    decision_text: str,
    model_id: str,
    config_hash: str,
    final_state_summary: dict[str, Any] | None = None,
    private_dir: str | Path = Path("data/forward_private"),
    commitments_path: str | Path = Path("data/forward_commitments.jsonl"),
) -> tuple[Path, dict[str, Any]]:
    """Save full private forward call locally and append a public SHA-256 commitment line."""
    priv_dir = Path(private_dir)
    priv_dir.mkdir(parents=True, exist_ok=True)
    comm_path = Path(commitments_path)
    comm_path.parent.mkdir(parents=True, exist_ok=True)

    ticker_norm = ticker.strip().upper()
    digest = decision_digest(decision_text)
    created_utc = datetime.now(UTC).isoformat()

    private_record: dict[str, Any] = {
        "date": trade_date,
        "ticker": ticker_norm,
        "rating": rating,
        "decision_digest": digest,
        "model": model_id,
        "config_hash": config_hash,
        "created_utc": created_utc,
        "final_trade_decision": decision_text,
        "summary": final_state_summary or {},
    }
    canonical = canonical_commitment_payload(private_record)
    commitment_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    private_record["commitment_sha256"] = commitment_sha256

    priv_file = priv_dir / f"{trade_date}_{safe_ticker_component(ticker_norm)}.json"
    priv_file.write_text(json.dumps(private_record, indent=2), encoding="utf-8")

    commitment_row = {
        "date": trade_date,
        "ticker": ticker_norm,
        "model": model_id,
        "config_hash": config_hash,
        "commitment_sha256": commitment_sha256,
        "created_utc": created_utc,
    }
    with comm_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(commitment_row, sort_keys=True) + "\n")

    return priv_file, commitment_row


def verify_commitment(private_record: dict[str, Any], commitment_row: dict[str, Any]) -> bool:
    """Return True iff the private call matches its public SHA-256 commitment."""
    if (
        str(private_record.get("date")) != str(commitment_row.get("date"))
        or str(private_record.get("ticker", "")).upper() != str(commitment_row.get("ticker", "")).upper()
        or str(private_record.get("model")) != str(commitment_row.get("model"))
        or str(private_record.get("config_hash")) != str(commitment_row.get("config_hash"))
    ):
        return False

    # Re-verify text digest if full text is present.
    if "final_trade_decision" in private_record:
        expected_digest = decision_digest(str(private_record["final_trade_decision"]))
        if not hmac.compare_digest(expected_digest, str(private_record.get("decision_digest", ""))):
            return False

    canonical = canonical_commitment_payload(private_record)
    actual_sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    expected_sha = str(commitment_row.get("commitment_sha256", ""))
    return hmac.compare_digest(actual_sha, expected_sha)


def filter_publishable_calls(
    commitments_path: str | Path,
    private_dir: str | Path,
    *,
    as_of_date: str | date,
    min_age_days: int = MIN_PUBLIC_LAG_DAYS,
) -> list[dict[str, Any]]:
    """Return verified forward calls at least ``min_age_days`` old as of ``as_of_date``."""
    if min_age_days < MIN_PUBLIC_LAG_DAYS:
        raise ValueError(
            f"min_age_days={min_age_days} violates SEBI/project floor ({MIN_PUBLIC_LAG_DAYS} days)"
        )
    comm_path = Path(commitments_path)
    priv_dir = Path(private_dir)
    if not comm_path.is_file():
        return []

    ref_date = date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date
    publishable: list[dict[str, Any]] = []
    for raw_line in comm_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        row = json.loads(line)
        call_date = date.fromisoformat(str(row["date"]))
        age_days = (ref_date - call_date).days
        if age_days < min_age_days:
            continue
        priv_file = priv_dir / f"{row['date']}_{safe_ticker_component(str(row['ticker']).upper())}.json"
        if not priv_file.is_file():
            continue
        priv = json.loads(priv_file.read_text(encoding="utf-8"))
        if not verify_commitment(priv, row):
            continue
        publishable.append(
            {
                "date": priv["date"],
                "ticker": priv["ticker"],
                "rating": priv["rating"],
                "model": priv["model"],
                "config_hash": priv["config_hash"],
                "decision_digest": priv["decision_digest"],
                "commitment_sha256": row["commitment_sha256"],
                "age_days": age_days,
                "final_trade_decision": priv.get("final_trade_decision", ""),
                "summary": priv.get("summary", {}),
            }
        )
    return publishable
