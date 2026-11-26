"""Нәтижені бағыттау және рентгенологтың тексеруі («қиын жер»).

SRP түзетуі: бұрынғы ResultService бес міндетті атқарды (талдау, бағыттау,
хабарлау, PDF, журнал). Енді әр класс бір міндетке жауап береді:
  StudyAnalysisService – суретті талдауға жіберу;
  ResultRouter         – сенімділікке қарай күй беру;
  ReviewService        – растау немесе түзету;
  хабарлама және журнал – events.py ішіндегі тыңдаушылар (Observer).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from .diagnostic import DiagnosticProvider, Prediction
from .events import EventBus, ReviewCompleted


class ResultStatus(Enum):
    PENDING = "pending"
    NEEDS_REVIEW = "needs_review"
    PRELIMINARY = "preliminary"
    CONFIRMED = "confirmed"
    CORRECTED = "corrected"


@dataclass
class DiagnosticResult:
    id: int
    patient_id: int
    prediction: Prediction
    status: ResultStatus = ResultStatus.PENDING
    final_pathologies: set[str] = field(default_factory=set)

    def is_uncertain(self, threshold: float) -> bool:
        return self.prediction.confidence < threshold


class ResultRouter:
    """FR-06: сенімсіз нәтиже рентгенологтың кезегіне түседі."""

    def __init__(self, threshold: float):
        if not 0 < threshold < 1:
            raise ValueError("Шекті мән 0 мен 1 аралығында болуы тиіс")
        self.threshold = threshold

    def route(self, result: DiagnosticResult) -> ResultStatus:
        result.status = (ResultStatus.NEEDS_REVIEW if result.is_uncertain(self.threshold)
                         else ResultStatus.PRELIMINARY)
        return result.status


class StudyAnalysisService:
    """Суретті талдайды және нәтижені бағыттайды. Модельдің түрін білмейді (DIP)."""

    def __init__(self, provider: DiagnosticProvider, router: ResultRouter):
        self.provider = provider
        self.router = router
        self._next_id = 1

    def process(self, patient_id: int, image_path: str) -> DiagnosticResult:
        result = DiagnosticResult(self._next_id, patient_id, self.provider.analyze(image_path))
        self._next_id += 1
        self.router.route(result)
        return result


class ReviewError(ValueError):
    pass


class ReviewService:
    """FR-07: растау немесе себебін көрсетіп түзету. Модель нәтижесі өзгермейді."""

    def __init__(self, bus: EventBus, urgent_codes: set[str]):
        self.bus = bus
        self.urgent_codes = urgent_codes

    def review(self, result: DiagnosticResult, radiologist_id: int, decision: str,
               pathologies: set[str] | None = None, comment: str = "") -> DiagnosticResult:
        if result.status not in (ResultStatus.NEEDS_REVIEW, ResultStatus.PRELIMINARY):
            raise ReviewError("Бұл нәтиже бұрын тексерілген")
        if decision == "confirmed":
            result.final_pathologies = {c for c, p in result.prediction.probabilities.items() if p >= 0.5}
            result.status = ResultStatus.CONFIRMED
        elif decision == "corrected":
            if not comment.strip():
                raise ReviewError("Түзету себебін көрсетіңіз")
            result.final_pathologies = set(pathologies or ())
            result.status = ResultStatus.CORRECTED
        else:
            raise ReviewError(f"Белгісіз шешім: {decision}")
        # ReviewService хабарлама мен журнал туралы білмейді: оқиғаны жариялайды
        self.bus.publish(ReviewCompleted(
            result_id=result.id, patient_id=result.patient_id, radiologist_id=radiologist_id,
            decision=decision, urgent=bool(result.final_pathologies & self.urgent_codes),
            at=datetime.now()))
        return result
