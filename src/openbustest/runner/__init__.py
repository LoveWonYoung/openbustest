"""Test runner layer: pytest plugin, evidence recorder, and CANoe-style HTML reports."""

from .evidence import CaseRecord, RecordedEvent, RecordedStep, RunRecorder, StepHelper
from .report import (
    CheckStatistic,
    HardwareInterface,
    HardwareSection,
    LogRecording,
    ModulePhase,
    ResultBlock,
    StepEntry,
    TestCase,
    TestGroup,
    TestReport,
    Verdict,
)

__all__ = [
    "CaseRecord",
    "CheckStatistic",
    "HardwareInterface",
    "HardwareSection",
    "LogRecording",
    "ModulePhase",
    "RecordedEvent",
    "RecordedStep",
    "ResultBlock",
    "RunRecorder",
    "StepEntry",
    "StepHelper",
    "TestCase",
    "TestGroup",
    "TestReport",
    "Verdict",
]
