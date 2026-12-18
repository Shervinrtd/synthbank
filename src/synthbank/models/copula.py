"""Classical baseline: Gaussian copula (SDV). Marginals per column, dependence
through a correlation matrix of normal scores."""

from __future__ import annotations

import logging
import warnings

import pandas as pd

from synthbank.features.dataset import Metadata
from synthbank.models.base import Synthesizer

TABLE = "accounts"

for _name in ("sdv", "copulas", "rdt", "SingleTableSynthesizer", "MultiTableSynthesizer"):
    logging.getLogger(_name).setLevel(logging.WARNING)


def sdv_metadata(metadata: Metadata):
    from sdv.metadata import Metadata as SDVMetadata

    columns = {c: {"sdtype": kind} for c, kind in metadata.columns.items()}
    return SDVMetadata.load_from_dict({"tables": {TABLE: {"columns": columns}}})


class SDVSynthesizer(Synthesizer):
    """Shared wrapper for SDV single-table synthesizers (copula now, CTGAN/TVAE later)."""

    def _build(self, sdv_meta):
        raise NotImplementedError

    def fit(self, df: pd.DataFrame, metadata: Metadata) -> SDVSynthesizer:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.model_ = self._build(sdv_metadata(metadata))
            self.model_.fit({TABLE: df})
        return self

    def sample(self, n: int) -> pd.DataFrame:
        # SDV has no public seed argument; this private hook makes sampling reproducible.
        self.model_._set_random_state(self.seed)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            out = self.model_.sample(n)
        return out[TABLE] if isinstance(out, dict) else out


class GaussianCopula(SDVSynthesizer):
    name = "gaussian_copula"

    def _build(self, sdv_meta):
        from sdv.single_table import GaussianCopulaSynthesizer

        # Marginal choice made on fidelity to the TRAINING data only (seed 0, mean KS):
        # beta 0.201, truncnorm 0.157, norm 0.132, gaussian_kde 0.065.
        return GaussianCopulaSynthesizer(sdv_meta, default_distribution="gaussian_kde")
