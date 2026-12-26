import numpy as np
import pandas as pd
import pytest

from clvforge.models.bgnbd import validate_bgnbd_inputs
from clvforge.models.feature_store import TemporalEvaluationUnavailable, get_training_features
from clvforge.models.gamma_gamma import _positive_repeat_mask, compute_clv
from clvforge.pipeline.features import compute_rfm


@pytest.fixture
def transactions():
    return pd.DataFrame(
        [
            ("a", "2024-02-01", 99),
            ("a", "2024-01-03", 20),
            ("a", "2024-01-02", 11),
            ("a", "2024-01-02", 7),
            ("b", "2024-01-04", 8),
            ("a", "2024-01-10", 40),
            ("a", "2024-01-20", 60),
            ("a", "2024-01-21", 50),
            ("c", "2024-01-11", 300),
        ],
        columns=["customer_id", "order_date", "revenue"],
    )


def test_rfm_filters_future_and_uses_sorted_purchase_days(transactions):
    result = compute_rfm(transactions, "2024-01-10").set_index("customer_id")
    assert list(result.index) == ["a", "b"]
    assert result.loc["a", "total_revenue"] == 78
    assert result.loc["a", "frequency"] == 2
    assert result.loc["a", "monetary_value"] == 30
    assert result.loc["a", "recency_days"] == 8
    assert result.loc["b", "monetary_value"] == 0
    validate_bgnbd_inputs(result)
    assert _positive_repeat_mask(result).tolist() == [True, False]


def test_target_bounds_zero_outcome_and_cohort_age(transactions):
    matrix = get_training_features(transactions, "2024-01-10", "2024-01-20", 10)
    matrix = matrix.set_index("customer_id")
    assert matrix["target_clv"].to_dict() == {"a": 60, "b": 0}
    assert matrix["cohort_age_days"].to_dict() == {"a": 9, "b": 9}
    assert not {"channel_name", "region_name"} & set(matrix.columns)


def test_incomplete_window_is_rejected(transactions):
    with pytest.raises(TemporalEvaluationUnavailable):
        get_training_features(transactions, "2024-01-10", "2024-01-19", 10)


def test_invalid_bgnbd_input(transactions):
    rfm = compute_rfm(transactions, "2024-01-10").assign(recency_days=99)
    with pytest.raises(ValueError, match="Invalid BG/NBD"):
        validate_bgnbd_inputs(rfm)


def test_gamma_gamma_discount_uses_bgnbd_weeks_and_exact_horizon(transactions):
    class PurchaseModel:
        def predict(self, t, frequency, recency, T):
            return pd.Series(t, index=frequency.index)

        def conditional_probability_alive(self, frequency, recency, T):
            return np.ones(len(frequency))

    class SpendModel:
        def conditional_expected_average_profit(self, frequency, monetary):
            assert (monetary[frequency > 0] > 0).all()
            return np.repeat(7.0, len(frequency))

    rfm = compute_rfm(transactions, "2024-01-10")
    values = compute_clv(SpendModel(), PurchaseModel(), rfm, horizon_days=31, discount_rate=0.10)
    assert values["predicted_clv"].tolist() == pytest.approx(
        [30 / 1.1 ** (30 / 365) + 1 / 1.1 ** (31 / 365)] * 2
    )
