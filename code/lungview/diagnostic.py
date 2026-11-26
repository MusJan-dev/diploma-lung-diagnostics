"""Диагностика модуліне қосылу: Adapter үлгісі (DIP түзетуі).

Бұрын ResultService нақты DiagnosticApiClient класына тікелей тәуелді болды
(DIP бұзылуы). Енді жүйе тек DiagnosticProvider абстракциясын біледі, ал
сыртқы модельдің JSON форматын жүйенің Prediction түріне адаптер түрлендіреді.
Модельді ауыстыру = жаңа адаптер жазу; қалған код өзгермейді.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable
from urllib import request


@dataclass(frozen=True)
class Prediction:
    """Жүйенің ішкі форматы: модель кім болса да, нәтиже осындай."""
    probabilities: dict[str, float]   # патология коды -> ықтималдық
    confidence: float                 # модельдің сенімділігі, 0..1
    heatmap_path: str | None


class DiagnosticProvider(ABC):
    """Target: жүйе күтетін интерфейс."""

    @abstractmethod
    def analyze(self, image_path: str) -> Prediction: ...


class LungModelHttpAdapter(DiagnosticProvider):
    """Adapter: сыртқы модельдің REST API жауабын Prediction-ге түрлендіреді.

    Сыртқы модельдің жауабы (Adaptee) мысалы:
    {"labels": ["Pneumonia", "Nodule"], "scores": [0.55, 0.12],
     "uncertainty": 0.36, "cam_url": "heatmaps/r0002.png"}
    """

    # сыртқы модельдің белгі атаулары -> жүйедегі pathologies.code
    LABEL_MAP = {
        "Pneumonia": "pneumonia", "Pneumothorax": "pneumothorax",
        "Effusion": "effusion", "Nodule": "nodule", "Tuberculosis": "tuberculosis",
        "Atelectasis": "atelectasis", "Cardiomegaly": "cardiomegaly", "Edema": "edema",
    }

    def __init__(self, base_url: str, timeout_sec: int = 30,
                 transport: Callable[[str, bytes, int], dict] | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = timeout_sec
        self._transport = transport or self._http_post   # тестте ауыстыруға болады

    def analyze(self, image_path: str) -> Prediction:
        with open(image_path, "rb") as f:
            raw = self._transport(f"{self.base_url}/analyze", f.read(), self.timeout_sec)
        probs = {self.LABEL_MAP[l]: round(float(s), 3)
                 for l, s in zip(raw["labels"], raw["scores"]) if l in self.LABEL_MAP}
        # сыртқы модель «белгісіздікті» береді, жүйе «сенімділікті» сақтайды
        confidence = round(1.0 - float(raw["uncertainty"]), 3)
        return Prediction(probs, confidence, raw.get("cam_url"))

    @staticmethod
    def _http_post(url: str, body: bytes, timeout: int) -> dict:
        req = request.Request(url, data=body, headers={"Content-Type": "application/octet-stream"})
        with request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
