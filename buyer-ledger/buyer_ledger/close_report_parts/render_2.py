from __future__ import annotations
import csv
import hashlib
import io
import json
import sys
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from buyer_ledger import __version__
from buyer_ledger.close import CloseError, load_period_job

def _write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], money_fields: Tuple[str, ...]=()) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction='ignore', lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({field: _csv_safe(row.get(field), money=field in money_fields) for field in fieldnames})
    _write_text(path, buffer.getvalue())
