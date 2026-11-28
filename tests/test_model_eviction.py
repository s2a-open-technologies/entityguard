"""Deactivated transformer models leave the cache so their (GPU) memory can be freed."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("presidio_analyzer")

from backend.components import cstm_analyzer  # noqa: E402

KEYS = ["transformer_ner_fhswf", "transformer_pii_openmed_small"]


class FakeRecognizer:
    def __init__(self, name, model_name, label_mapping):
        self.name = name


@pytest.fixture
def fake_models(monkeypatch):
    monkeypatch.setattr(cstm_analyzer, "BertNerRecognizer", FakeRecognizer)
    monkeypatch.setattr(cstm_analyzer, "_bert_recognizers", {})
    state = {"active": set(KEYS)}
    monkeypatch.setattr(
        cstm_analyzer, "get_detector_models",
        lambda db: [SimpleNamespace(name=k, is_active=k in state["active"]) for k in KEYS],
    )
    return state


def test_models_are_cached_while_active(fake_models):
    first = cstm_analyzer._get_bert_recognizers(object())
    again = cstm_analyzer._get_bert_recognizers(object())
    assert [r.name for r in first] == KEYS
    assert all(a is b for a, b in zip(first, again))  # no reload on /reload


def test_deactivated_model_is_evicted_and_can_come_back(fake_models):
    cstm_analyzer._get_bert_recognizers(object())
    fake_models["active"] = {"transformer_ner_fhswf"}
    left = cstm_analyzer._get_bert_recognizers(object())
    assert [r.name for r in left] == ["transformer_ner_fhswf"]
    assert list(cstm_analyzer._bert_recognizers) == ["transformer_ner_fhswf"]  # the other one is gone

    fake_models["active"] = set(KEYS)
    assert len(cstm_analyzer._get_bert_recognizers(object())) == 2  # loaded again on demand


def test_without_db_nothing_is_evicted(fake_models):
    cstm_analyzer._get_bert_recognizers(object())
    cstm_analyzer._get_bert_recognizers(None)  # env/benchmark path
    assert set(cstm_analyzer._bert_recognizers) == set(KEYS)


def test_release_gpu_memory_never_raises(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)  # torch missing -> still fine
    cstm_analyzer.release_gpu_memory()
