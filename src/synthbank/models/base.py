"""One interface for every generator, classical or deep."""

from __future__ import annotations

import pickle
from abc import ABC, abstractmethod
from pathlib import Path

import pandas as pd

from synthbank.features.dataset import Metadata


class Synthesizer(ABC):
    name: str = "base"

    def __init__(self, seed: int = 0):
        self.seed = seed

    @abstractmethod
    def fit(self, df: pd.DataFrame, metadata: Metadata) -> Synthesizer: ...

    @abstractmethod
    def sample(self, n: int) -> pd.DataFrame: ...

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load(path: str | Path) -> Synthesizer:
        with open(path, "rb") as f:
            return pickle.load(f)  # only load model files you produced yourself
