"""Үлгілердің тестері: python -m pytest code/tests -v"""
import pytest

from lungview.diagnostic import DiagnosticProvider, LungModelHttpAdapter, Prediction
from lungview.events import AuditListener, EventBus, UrgentNotificationListener
from lungview.results import (ResultRouter, ResultStatus, ReviewError, ReviewService,
                              StudyAnalysisService)


def fake_transport(response):
    return lambda url, body, timeout: response


@pytest.fixture
def image(tmp_path):
    p = tmp_path / "s0005.dcm"
    p.write_bytes(b"DICM")
    return str(p)


class StubProvider(DiagnosticProvider):
    def __init__(self, probs, confidence):
        self.pred = Prediction(probs, confidence, None)

    def analyze(self, image_path):
        return self.pred


def make_review(urgent=frozenset({"pneumothorax", "edema"})):
    bus, notifier, audit = EventBus(), UrgentNotificationListener(find_doctor=lambda pid: 5), AuditListener()
    bus.subscribe(notifier)
    bus.subscribe(audit)
    return ReviewService(bus, set(urgent)), notifier, audit


# --- Adapter ---
def test_adapter_converts_external_format(image):
    adapter = LungModelHttpAdapter("http://model", transport=fake_transport(
        {"labels": ["Nodule", "Pneumonia", "Unknown"], "scores": [0.61, 0.09, 0.5],
         "uncertainty": 0.42, "cam_url": "heatmaps/r0005.png"}))
    pred = adapter.analyze(image)
    assert pred.probabilities == {"nodule": 0.61, "pneumonia": 0.09}   # белгісіз белгі алынбайды
    assert pred.confidence == 0.58
    assert pred.heatmap_path == "heatmaps/r0005.png"


# --- «Қиын жер»: бағыттау ---
@pytest.mark.parametrize("confidence, expected", [
    (0.58, ResultStatus.NEEDS_REVIEW),
    (0.799, ResultStatus.NEEDS_REVIEW),
    (0.80, ResultStatus.PRELIMINARY),     # шекті мәнге тең – сенімді
    (0.95, ResultStatus.PRELIMINARY),
])
def test_router_uses_threshold(confidence, expected, image):
    service = StudyAnalysisService(StubProvider({"nodule": 0.6}, confidence), ResultRouter(0.80))
    assert service.process(patient_id=3, image_path=image).status == expected


def test_router_rejects_bad_threshold():
    with pytest.raises(ValueError):
        ResultRouter(1.5)


# --- Тексеру және Observer ---
def test_correction_requires_comment(image):
    result = StudyAnalysisService(StubProvider({"nodule": 0.61}, 0.58), ResultRouter(0.8)).process(3, image)
    review, _, audit = make_review()
    with pytest.raises(ReviewError):
        review.review(result, radiologist_id=2, decision="corrected", pathologies={"effusion"}, comment="  ")
    assert result.status == ResultStatus.NEEDS_REVIEW and audit.entries == []


def test_correction_keeps_model_output_and_logs(image):
    result = StudyAnalysisService(StubProvider({"nodule": 0.61}, 0.58), ResultRouter(0.8)).process(3, image)
    review, notifier, audit = make_review()
    review.review(result, 2, "corrected", {"nodule", "effusion"}, "Плевралық сұйықтық бар")
    assert result.status == ResultStatus.CORRECTED
    assert result.prediction.probabilities == {"nodule": 0.61}      # модель нәтижесі өзгермеді
    assert audit.entries == [(2, "correct", result.id)]
    assert notifier.sent == []                                       # шұғыл емес


def test_urgent_confirmation_notifies_doctor(image):
    result = StudyAnalysisService(StubProvider({"pneumothorax": 0.95}, 0.953), ResultRouter(0.8)).process(2, image)
    review, notifier, _ = make_review()
    review.review(result, 2, "confirmed")
    assert notifier.sent == [(5, result.id, "ШҰҒЫЛ: шұғыл патология расталды")]


def test_cannot_review_twice(image):
    result = StudyAnalysisService(StubProvider({"edema": 0.89}, 0.91), ResultRouter(0.8)).process(6, image)
    review, _, _ = make_review()
    review.review(result, 4, "confirmed")
    with pytest.raises(ReviewError):
        review.review(result, 4, "confirmed")
