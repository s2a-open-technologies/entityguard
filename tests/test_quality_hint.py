import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.admin import routes  # noqa: E402


def fake_models(active):
    names = ["transformer_ner_fhswf", "transformer_pii_openmed_small",
             "transformer_pii_openmed_base", "transformer_pii_openmed_large"]
    return lambda db: [SimpleNamespace(name=n, is_active=n in active) for n in names]


def run(monkeypatch, active):
    monkeypatch.setattr(routes, "get_detector_models", fake_models(set(active)))
    return routes.missing_quality_models()


def test_hint_lists_both_when_nothing_is_active(monkeypatch):
    assert run(monkeypatch, []) == ["BERT", "OpenMed"]


def test_hint_names_only_the_missing_group(monkeypatch):
    assert run(monkeypatch, ["transformer_ner_fhswf"]) == ["OpenMed"]
    assert run(monkeypatch, ["transformer_pii_openmed_large"]) == ["BERT"]


def test_hint_disappears_with_bert_and_any_openmed(monkeypatch):
    assert run(monkeypatch, ["transformer_ner_fhswf", "transformer_pii_openmed_base"]) == []


def test_db_error_hides_the_hint(monkeypatch):
    def boom(db):
        raise RuntimeError("db down")
    monkeypatch.setattr(routes, "get_detector_models", boom)
    assert routes.missing_quality_models() == []
