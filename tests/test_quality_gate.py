from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from clvforge.pipeline.data_loader import UnsupportedImport, _insert_transactions
from clvforge.pipeline.features import compute_cohort_retention


def test_existing_customer_rejects_whole_import():
    frame = pd.DataFrame([{"customer_id": "old", "order_date": "2025-01-01", "revenue": 12, "quantity": 1},
                          {"customer_id": "new", "order_date": "2025-01-01", "revenue": 15, "quantity": 1}])
    session = Mock()
    session.execute.return_value = SimpleNamespace(scalar_one=lambda: 1)
    with pytest.raises(UnsupportedImport, match="fresh database"):
        _insert_transactions(session, frame, {"old": "existing", "new": "new"}, {}, {})
    session.bulk_insert_mappings.assert_not_called()


def test_incomplete_cohort_month_is_not_published():
    frame = pd.DataFrame({
        "customer_id": ["a", "a", "a"],
        "cohort_month": pd.to_datetime(["2025-01-01"] * 3),
        "order_date": pd.to_datetime(["2025-01-01", "2025-02-01", "2025-03-01"]),
        "revenue": [10, 20, 30],
    })
    result = compute_cohort_retention(frame, observed_through="2025-02-10")
    assert result["periods_since"].tolist() == [0]
    assert result["total_revenue"].tolist() == [10]

def test_segmentation_recency_uses_days_since_last_purchase():
    from clvforge.models.segmentation import compute_rfm_segments

    rows = pd.DataFrame({
        "customer_id": ["long-active", "old-one-time"],
        "recency_days": [99, 0],
        "t_days": [100, 80],
        "frequency": [12, 0],
        "monetary_value": [20, 0],
    })
    result = compute_rfm_segments(rows).set_index("customer_id")
    assert result.loc["long-active", "r_score"] > result.loc["old-one-time", "r_score"]


def test_import_keeps_zero_revenue_and_rejects_ambiguous_repeats():
    from clvforge.pipeline.data_loader import _clean

    frame = pd.DataFrame([{"customer_id": "a", "order_date": "2025-12-31", "revenue": 0}])
    assert _clean(frame)["revenue"].tolist() == [0]
    with pytest.raises(UnsupportedImport, match="Remove verified duplicates"):
        _clean(pd.concat([frame, frame], ignore_index=True))
    with pytest.raises(UnsupportedImport, match="finite and nonnegative"):
        _clean(frame.assign(revenue=-1))
