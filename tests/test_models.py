"""Smoke tests: every generator fits, samples the right shape, and is reproducible."""

import pytest

from synthbank.features.dataset import COLUMNS, METADATA
from synthbank.models import MODELS, Synthesizer
from tests.toy_data import toy_loans


@pytest.fixture(scope="module")
def train():
    return toy_loans(200)


@pytest.mark.parametrize("name", list(MODELS))
def test_fit_and_sample(train, name):
    syn = MODELS[name](seed=0).fit(train, METADATA).sample(50)
    assert list(syn.columns) == list(COLUMNS)
    assert len(syn) == 50
    assert set(syn["loan_default"].astype(str)) <= {"True", "False"}


@pytest.mark.parametrize("name", list(MODELS))
def test_same_seed_same_sample(train, name):
    a = MODELS[name](seed=3).fit(train, METADATA).sample(20)
    b = MODELS[name](seed=3).fit(train, METADATA).sample(20)
    assert a.equals(b)


@pytest.mark.parametrize("name", list(MODELS))
def test_save_and_load(train, name, tmp_path):
    model = MODELS[name](seed=0).fit(train, METADATA)
    model.save(tmp_path / "m.pkl")
    assert Synthesizer.load(tmp_path / "m.pkl").sample(10).equals(model.sample(10))
