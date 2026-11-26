"""Observer үлгісі: тексеру аяқталғанда хабарлау және журналға жазу (OCP).

Жаңа әрекет қосу (мысалы, e-mail немесе SMS) үшін ReviewService-ті өзгертпей,
жаңа тыңдаушы класын жазып, оны bus.subscribe() арқылы тіркеу жеткілікті.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Protocol


@dataclass(frozen=True)
class ReviewCompleted:
    result_id: int
    patient_id: int
    radiologist_id: int
    decision: str          # "confirmed" немесе "corrected"
    urgent: bool           # бекітілген патологиялар ішінде шұғылы бар ма
    at: datetime


class Listener(Protocol):
    def __call__(self, event: ReviewCompleted) -> None: ...


class EventBus:
    """Subject: тыңдаушыларды тіркейді және оқиғаны барлығына таратады."""

    def __init__(self):
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def publish(self, event: ReviewCompleted) -> None:
        for listener in self._listeners:
            listener(event)


class UrgentNotificationListener:
    """Concrete observer: шұғыл патология расталса, емдеуші дәрігерге хабарлама (FR-11)."""

    def __init__(self, find_doctor: Callable[[int], int]):
        self.find_doctor = find_doctor          # patient_id -> attending_doctor_id
        self.sent: list[tuple[int, int, str]] = []   # (doctor_id, result_id, мәтін)

    def __call__(self, event: ReviewCompleted) -> None:
        if event.urgent:
            self.sent.append((self.find_doctor(event.patient_id), event.result_id,
                              "ШҰҒЫЛ: шұғыл патология расталды"))


class AuditListener:
    """Concrete observer: әр шешімді журналға жазады (FR-14)."""

    def __init__(self):
        self.entries: list[tuple[int, str, int]] = []   # (user_id, action, result_id)

    def __call__(self, event: ReviewCompleted) -> None:
        action = "confirm" if event.decision == "confirmed" else "correct"
        self.entries.append((event.radiologist_id, action, event.result_id))
