from fractions import Fraction

from synapse_domain.metrics import gini


def test_gini_equal_wealth_is_zero():
    assert gini([10, 10, 10, 10]) == 0


def test_gini_single_citizen_has_all_wealth():
    g = gini([0, 0, 0, 10])
    assert g == Fraction(3, 4)


def test_gini_empty_or_zero_is_none():
    assert gini([]) is None
    assert gini([0, 0, 0]) is None


def test_gini_rejects_negative_values():
    import pytest

    with pytest.raises(ValueError):
        gini([-1, 5])
