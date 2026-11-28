"""Default identifier patterns from migration 021: must hit real examples and
must not fire on ordinary clinical text."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("mig021", ROOT / "alembic/versions/021_kennungen_muster.py")
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)
PATTERNS = {name: re.compile(regex) for _, name, regex, _ in mig.PATTERNS}

POSITIVE = {
    "rentenversicherungsnummer": ["65 190458 V 029", "65190458V029"],
    "ssn_us": ["987-65-4320"],
    "versichertennummer": ["A948271635"],
    "kennung_praefix": [
        "MRN-2026-8849201-DE", "FALL-904817263", "SN-CV-994827104- DE", "SN-MP-440192837-X",
        "FP-8839-A92B-4410", "IMG-PAT-20260907-04", "RD-2026-0907-412", "AHB-2026-5591",
        "DKT-20260914-EP09",
    ],
    "lanr_bsnr": ["LANR: 847291044", "BSNR: 249102800"],
    "url": ["https://portal.sek- test.example.org/u/hv58", "https://example.org/x"],
    "domain": ["test.example.org/u/hv58", "test.example.com"],
    "ipv4": ["192.0.2.148"],
    "mac_adresse": ["00:1B:44:11:3A:B7", "00-1B-44-11-3A-B7"],
    "email_umbruch": ["h.vandenberg58@mail- test.example.com"],
    "kfz_kennzeichen": ["D-HV 1958", "M-AB 123E", "B-XY1"],
    "uhrzeit": ["08:42", "6:30", "23:59"],
    "wohnungsnummer": ["App. 12", "Whg 3", "Apt. 4B"],
}

NEGATIVE = {
    "rentenversicherungsnummer": ["Troponin T 412 ng/l", "RR 148/86 mmHg"],
    "ssn_us": ["14.09.2026", "2026-09-14"],
    "versichertennummer": ["HbA1c", "V2–V5"],
    "kennung_praefix": ["ST-Streckensenkungen", "E-Mail", "CK-MB"],
    "lanr_bsnr": ["LANR", "BSNR ohne Nummer"],
    "url": ["portal ohne Schema"],
    "domain": ["z.B. Ticagrelor", "ver.di", "Dr. med."],
    "ipv4": ["1,14 mg/dl", "2026.09.14", "300.1.1.1"],
    "mac_adresse": ["12:34", "08:42 Uhr"],
    "email_umbruch": ["Mail-Adresse: x"],
    "kfz_kennzeichen": ["E-Mail", "CK-MB", "ST-Streckensenkungen", "Dr. med. D 1958", "IMG-PAT-20260907"],
    "uhrzeit": ["ng/l", "1,14", "RR 148/86"],
    "wohnungsnummer": ["Application", "Wohnanschrift: Lindenallee"],
}


@pytest.mark.parametrize("name,text", [(n, t) for n, ts in POSITIVE.items() for t in ts])
def test_pattern_matches_whole_example(name, text):
    match = PATTERNS[name].search(text)
    assert match is not None and match.group(0) == text


@pytest.mark.parametrize("name,text", [(n, t) for n, ts in NEGATIVE.items() for t in ts])
def test_pattern_ignores_ordinary_text(name, text):
    assert PATTERNS[name].search(text) is None


def test_all_patterns_have_positive_and_negative_examples():
    assert set(PATTERNS) == set(POSITIVE) == set(NEGATIVE)
