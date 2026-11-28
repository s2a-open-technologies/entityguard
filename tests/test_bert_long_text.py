from backend.components import bert_recognizer
from backend.components.bert_recognizer import BertNerRecognizer


def test_pipeline_called_with_stride_for_long_texts():
    seen = {}

    def fake_pipeline(text, **kwargs):
        seen.update(kwargs)
        return []

    rec = BertNerRecognizer.__new__(BertNerRecognizer)
    rec.pipeline = fake_pipeline
    rec.label_mapping = {}
    rec.min_score = None
    rec.analyze("Wort " * 1000, [])
    assert seen.get("stride") == bert_recognizer.STRIDE_TOKENS
