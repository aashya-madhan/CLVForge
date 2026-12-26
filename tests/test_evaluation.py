import json

import numpy as np
import pytest

from clvforge.models.evaluation import decile_lift_table, regression_metrics


def test_positive_actual_mape_and_wape():
    metrics = regression_metrics([0, 10], [8, 5])
    assert metrics["mape_pct"] == 50
    assert metrics["mape_eligible_count"] == 1
    assert metrics["mape_coverage"] == 0.5
    assert metrics["wape_pct"] == 130
    assert metrics["mae"] == 6.5
    assert metrics["rmse"] == pytest.approx(np.sqrt(44.5), abs=0.0001)


@pytest.mark.parametrize("predicted, expected", [([1, 2, 3], 1), ([3, 2, 1], -1), ([2, 2, 2], 0)])
def test_normalized_gini(predicted, expected):
    assert regression_metrics([1, 3, 7], predicted)["gini"] == expected


def test_partial_ties_are_order_invariant():
    first = regression_metrics([1, 9, 4], [1, 1, 2])
    second = regression_metrics([9, 1, 4], [1, 1, 2])
    assert first["gini"] == second["gini"]


@pytest.mark.parametrize("actual,predicted", [([], []), ([0, 0], [1, 2]), ([1], [1]), ([3, 3], [1, 2])])
def test_undefined_metrics_are_json_safe(actual, predicted):
    metrics = regression_metrics(actual, predicted)
    json.dumps(metrics, allow_nan=False)
    assert metrics["gini"] is None
    assert metrics["r2"] is None
    if not any(actual):
        assert metrics["mape_pct"] is None
        assert metrics["wape_pct"] is None


@pytest.mark.parametrize("predicted", [[1, 1, 1, 1, 2, 3], [1, 1, 1], [2], [1, 9]])
def test_deciles_are_contiguous_and_complete(predicted):
    table = decile_lift_table([0] * len(predicted), predicted)
    assert table["decile"].tolist() == list(range(1, len(table) + 1))
    assert table["n_customers"].sum() == len(predicted)
    assert table["pred_clv_mean"].is_monotonic_decreasing
    assert table["lift"].tolist() == [None] * len(table)
    if len(set(predicted)) == 1:
        assert len(table) == 1


def test_empty_lift_table():
    assert decile_lift_table([], []).empty


@pytest.mark.parametrize("actual,predicted", [([1], [1, 2]), ([[1]], [[1]]), ([np.nan], [1]), ([1], [np.inf]), ([1], [-1])])
def test_invalid_inputs(actual, predicted):
    for evaluate in (regression_metrics, decile_lift_table):
        with pytest.raises(ValueError):
            evaluate(actual, predicted)
