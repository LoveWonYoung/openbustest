"""OpenBusTest: AI-ready automotive bus automation testing platform."""

from importlib.metadata import PackageNotFoundError, version as _pkg_version

from .runner import RunRecorder, StepHelper, TestReport, Verdict
from .runtime import Bench, BenchConfig, CanBus, LinBus, UdsClient, UdsResponse

try:
    __version__ = _pkg_version("openbustest")
except PackageNotFoundError:  # pragma: no cover - source checkout without metadata
    __version__ = "0.1.0"

__all__ = [
    "Bench",
    "BenchConfig",
    "CanBus",
    "LinBus",
    "RunRecorder",
    "StepHelper",
    "TestReport",
    "UdsClient",
    "UdsResponse",
    "Verdict",
    "__version__",
]
