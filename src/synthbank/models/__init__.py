from synthbank.models.base import Synthesizer
from synthbank.models.copula import GaussianCopula
from synthbank.models.independent import IndependentColumns

MODELS: dict[str, type[Synthesizer]] = {
    IndependentColumns.name: IndependentColumns,
    GaussianCopula.name: GaussianCopula,
}

__all__ = ["MODELS", "GaussianCopula", "IndependentColumns", "Synthesizer"]
