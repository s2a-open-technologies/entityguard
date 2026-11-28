"""
.
Copyright (C) 2026  Christopher Abanilla

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as
published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import logging
import os
from typing import List, Optional

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
from presidio_analyzer.nlp_engine import NlpEngineProvider
from sqlalchemy.orm import Session

from backend.components.bert_recognizer import (
    BERT_MODEL_REGISTRY,
    BertNerRecognizer,
    resolve_registry_entry,
)
from backend.components.placeholders import apply_matches
from backend.database.crud import get_allowed_values, get_detector_models, get_entities
from backend.database.models import DetectorModel

# Logger
logger = logging.getLogger("uvicorn.error")

# NLP Configuration
nlp_configuration = {
    "nlp_engine_name": "spacy",
    "models" : [{
        "lang_code": "de",
        "model_name": "de_core_news_lg"
    }]
}

# Module-level cache: transformer models are expensive to load, so each
# instance must survive across CustomAnalyzer re-instantiations (e.g. every
# /reload call creates a brand new CustomAnalyzer). Keyed by the registry
# key (= detector_models.name DB row). Enablement is controlled per model by
# its DB row (toggleable via /admin/modelle, all seeded inactive); a model
# itself is only ever loaded on first use.
_bert_recognizers: dict[str, BertNerRecognizer] = {}


def release_gpu_memory() -> None:
    """Hand memory of dropped models back to the system.

    Call this *after* the analyzer singleton has been replaced: only then is the
    old analyzer (and with it a deactivated model) unreferenced and collectable.
    PyTorch's caching allocator keeps freed GPU memory reserved for itself, so
    without ``empty_cache`` the memory stays taken until the process exits.
    """
    import gc

    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception as e:  # never let cleanup break a reload
        logger.debug(f"GPU cache cleanup skipped: {e}")


def _get_bert_recognizers(db: Optional[Session]) -> List[BertNerRecognizer]:
    """
    Lazily create and cache one BertNerRecognizer per enabled registry model.

    Iterate over BERT_MODEL_REGISTRY (key = detector_models.name DB row) and
    return the recognizers whose DB row is active. Falls back to the
    BERT_NER_ENABLED env var when no DB session/rows are available (e.g. the
    benchmark script); in that fallback mode a BERT_NER_MODEL env var selects
    the model, defaulting to transformer_ner_fhswf. The underlying models are
    only ever loaded once; on later calls (e.g. after /reload) the cached
    instances are reused.
    """
    active_keys: set[str] = set()
    if db is not None:
        try:
            active_keys = {
                row.name for row in get_detector_models(db) if row.is_active
            }
        except Exception as e:
            logger.warning(f"Could not read detector model rows from DB: {e}")

    enabled_keys: List[str] = []
    if active_keys:
        enabled_keys = [k for k in BERT_MODEL_REGISTRY if k in active_keys]
    elif db is None and os.getenv("BERT_NER_ENABLED", "false").lower() in ("1", "true", "yes"):
        # No DB available (benchmark script path): env vars decide.
        try:
            enabled_keys = [resolve_registry_entry()[0]]
        except ValueError as e:
            logger.error(f"Transformer model disabled: {e}")

    # With the DB as the source of truth, a model that is no longer active leaves
    # the cache so it can be freed (see release_gpu_memory). Without a DB (env
    # fallback / benchmark) nothing is evicted.
    if db is not None:
        for key in [k for k in _bert_recognizers if k not in enabled_keys]:
            del _bert_recognizers[key]
            logger.info(f"Transformer model '{key}' evicted from cache (deactivated)")

    recognizers: List[BertNerRecognizer] = []
    for key in enabled_keys:
        if key not in _bert_recognizers:
            entry = BERT_MODEL_REGISTRY[key]
            _bert_recognizers[key] = BertNerRecognizer(
                name=key,
                model_name=str(entry["model"]),
                label_mapping=dict(entry["mapping"]),
            )

        recognizers.append(_bert_recognizers[key])

    return recognizers


class DatabasePatternProvider:
    """
    Provider for pattern recognizers loaded from the database.

    Each *entity* becomes a single Presidio PatternRecognizer that owns all
    of the entity's patterns and context words (the old separate recognizer
    layer was removed - patterns/context now hang directly off entities).
    """

    @staticmethod
    def get_recognizers_from_db(db: Session) -> List[PatternRecognizer]:
        """
        Load one PatternRecognizer per active entity that has patterns.

        Args:
            db: SQLAlchemy database session.

        Returns:
            List[PatternRecognizer]: One recognizer per entity, or an empty
                list for entities without patterns.
        """
        recognizers = []
        for entity in get_entities(db, active_only=True):
            patterns = []
            for db_pattern in entity.patterns:
                try:
                    patterns.append(Pattern(
                        name=db_pattern.name,
                        regex=db_pattern.regex,
                        score=db_pattern.score,
                    ))
                except Exception as e:
                    logger.warning(f"Invalid pattern '{db_pattern.name}': {e}")
                    continue

            if not patterns:
                continue

            context_words = [cw.word for cw in entity.context_words]
            try:
                recognizer = PatternRecognizer(
                    supported_entity=entity.name,
                    patterns=patterns,
                    context=context_words if context_words else [],
                    supported_language="de",
                )
                recognizers.append(recognizer)
                logger.debug(f"Loaded recognizer for entity '{entity.name}' from database")
            except Exception as e:
                logger.error(f"Error creating recognizer for entity '{entity.name}': {e}")

        return recognizers


class CustomAnalyzer:
    """
    A custom analyzer that combines Presidio's analyzer with custom pattern
    recognizers for German medical text, and replaces detected entities with
    unique, indexed placeholders.

    Patterns are loaded dynamically from the database; there is no static
    fallback.

    Attributes:
        language (str): The language code for text analysis (default: "de").
        analyzer (AnalyzerEngine): The Presidio analyzer engine.
    """

    def __init__(self, language: str = "de", db: Optional[Session] = None):
        """
        Initialize the CustomAnalyzer with NLP engine and custom recognizers.

        Args:
            language (str): Language code for text analysis. Defaults to "de".
            db (Optional[Session]): Database session for loading patterns.
                If None, no recognizers are loaded.
        """
        self.language = language
        self._db = db

        nlp_provider = NlpEngineProvider(
            nlp_configuration=nlp_configuration
        )
        nlp_engine = nlp_provider.create_engine()

        try:
            self.analyzer = AnalyzerEngine(
                nlp_engine=nlp_engine,
                default_score_threshold=0.4
            )

            # Remove all built-in recognizers except Spacy (for PERSON, LOCATION detection)
            # We load everything from database only
            self._remove_builtin_recognizers()

            # Load custom patterns from database
            recognizers = self._load_recognizers(db)

            for recognizer in recognizers:
                self.analyzer.registry.add_recognizer(recognizer=recognizer)

            self._add_bert_recognizers(db)

            logger.info(f"GuardrailAnalyzer for '{language}' initialized with {len(recognizers)} custom recognizers")

        except Exception as e:
            logger.error(f"Error initializing the analyzer: {e}")

    def _remove_builtin_recognizers(self):
        """Remove all built-in Presidio recognizers except Spacy."""
        # Get all recognizer names first
        recognizer_names = [r.name for r in self.analyzer.registry.recognizers if hasattr(r, 'name')]
        logger.info(f"Available recognizers before cleanup: {recognizer_names}")

        # Keep only the built-in recognizers that matter for German medical data
        keep_recognizers = [
            'SpacyRecognizer',
            'EmailRecognizer',
            'PhoneRecognizer',
            'PatternRecognizer',
            'Pattern',
            'PatternRecognizerAdapter'
        ]

        for name in recognizer_names:
            if name not in keep_recognizers:
                try:
                    self.analyzer.registry.remove_recognizer(name)
                    logger.info(f"Removed built-in recognizer: {name}")
                except Exception as e:
                    logger.warning(f"Could not remove recognizer '{name}': {e}")

        # Log remaining recognizers
        remaining = [r.name for r in self.analyzer.registry.recognizers if hasattr(r, 'name')]
        logger.info(f"Remaining recognizers after cleanup: {remaining}")
            

    def _add_bert_recognizers(self, db: Optional[Session]) -> None:
        """Register the cached transformer recognizers, if enabled, without reloading the models."""
        for bert_recognizer in _get_bert_recognizers(db):
            self.analyzer.registry.add_recognizer(recognizer=bert_recognizer)

    def _load_recognizers(self, db: Optional[Session]) -> List[PatternRecognizer]:
        """
        Load recognizers from database or fall back to static patterns.

        Args:
            db: Optional database session.

        Returns:
            List[PatternRecognizer]: List of pattern recognizers.
        """
        if db:
            try:
                recognizers = DatabasePatternProvider.get_recognizers_from_db(db)
                logger.info(f"Loaded {len(recognizers)} recognizers from database")
                return recognizers
            except Exception as e:
                logger.warning(f"Error loading from database: {e}")

        # No fallback - if DB is empty, return empty list
        logger.warning("No database session available, no recognizers loaded")
        return []
    

    def reload_patterns(self, db: Optional[Session] = None) -> int:
        """
        Reload pattern recognizers from the database.

        This removes custom recognizers and reloads them
        from the database. Built-in recognizers (Spacy) are preserved.

        Args:
            db: Database session. If None, uses stored session from init.

        Returns:
            int: Number of recognizers loaded.
        """
        db = db or self._db

        # Remove custom recognizers (those loaded from DB)
        # Keep built-in Spacy recognizer
        for recognizer in list(self.analyzer.registry.recognizers):
            if hasattr(recognizer, 'name') and recognizer.name not in ['spacy_nlp']:
                try:
                    self.analyzer.registry.remove_recognizer(recognizer.name)
                except Exception as e:
                    logger.debug(f"Could not remove recognizer '{recognizer.name}': {e}")

        # Re-remove built-ins (keep only Spacy)
        self._remove_builtin_recognizers()

        # Reload recognizers from database
        recognizers = self._load_recognizers(db)

        for recognizer in recognizers:
            self.analyzer.registry.add_recognizer(recognizer=recognizer)

        # Re-register the cached transformer recognizers (they were removed
        # above along with the other non-'spacy_nlp' recognizers); the
        # underlying models are not reloaded since _get_bert_recognizers()
        # returns the cached instances.
        self._add_bert_recognizers(db)

        logger.info(f"Reloaded {len(recognizers)} recognizers")
        return len(recognizers)
            

    def analyze_text(
        self,
        text: str,
        db: Optional[Session] = None,
    ):
        """
        Analyze text and return the raw Presidio results plus placeholders.

        Used by the image sanitizer, which needs the entity spans to map
        them onto OCR bounding boxes.
        """
        if not text.strip():
            return [], {}

        db_session = db or self._db
        entity_placeholders = {}
        active_entities = []

        if db_session:
            try:
                db_entities = get_entities(db_session, active_only=True)
                for entity in db_entities:
                    entity_placeholders[entity.name] = entity.placeholder
                    active_entities.append(entity.name)
            except Exception as e:
                logger.warning(f"Could not load entity placeholders from DB: {e}")

        allow_list: List[str] = []
        if db_session:
            try:
                allow_list = [v.value for v in get_allowed_values(db_session)]
            except Exception as e:
                logger.warning(f"Could not load allow-list from DB: {e}")

        results = self.analyzer.analyze(
            text=text,
            language=self.language,
            entities=active_entities if active_entities else None,
            allow_list=allow_list if allow_list else None
        )
        return results, entity_placeholders

    def process_text(
        self,
        text: str,
        db: Optional[Session] = None,
        reuse_placeholders: bool = False,
    ) -> tuple[str, dict[str, str]]:
        """
        Analyze and anonymize sensitive entities in the given text.

        This method identifies sensitive entities and replaces each occurrence
        with a unique, indexed placeholder loaded from the database (e.g.
        "[EMAIL_1]", "[EMAIL_2]"), so that multiple entities of the same type
        can be told apart. A mapping of placeholder to original value is
        returned alongside the anonymized text to allow de-anonymization.

        Args:
            text (str): The input text to be anonymized.
            db (Optional[Session]): Database session for loading entity placeholders.
            reuse_placeholders (bool): Give identical values of the same entity
                type the same placeholder (see ``apply_matches``). Default False.

        Returns:
            tuple[str, dict[str, str]]: The anonymized text with sensitive
                entities replaced by unique masked placeholders, and a mapping
                of placeholder to original value. Returns ("", {}) for
                whitespace-only input.
        """
        if not text.strip():
            return "", {}

        results, entity_placeholders = self.analyze_text(text, db)

        # Replace each match with an indexed placeholder (e.g. "[EMAIL_1]",
        # "[EMAIL_2]") and record the original value in `mapping`; see
        # `apply_matches` for the rules (left-to-right, overlaps skipped,
        # text between matches unchanged, optional placeholder reuse).
        return apply_matches(text, results, entity_placeholders, reuse_placeholders)
    