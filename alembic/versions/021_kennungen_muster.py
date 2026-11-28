"""
Default patterns for identifiers that the NER models do not recognize.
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

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic
revision = '021'
down_revision = '020'
branch_labels = None
depends_on = None

# New entities: (name, placeholder, description)
NEW_ENTITIES = [
    ('NETWORK_ID', '[NETZWERK]', 'URLs, IP- und MAC-Adressen'),
    ('KFZ_KENNZEICHEN', '[KENNZEICHEN]', 'Kfz-Kennzeichen'),
]

# (entity, pattern name, regex, score)
PATTERNS = [
    # --- Medizinische Kennungen ---------------------------------------------
    # Rentenversicherungsnummer: 65 190458 V 029 (Leerzeichen optional)
    ('MEDICAL_CONTEXT', 'rentenversicherungsnummer',
     r'\b\d{2}\s?\d{6}\s?[A-Z]\s?\d{3}\b', 0.9),
    # US-Sozialversicherungsnummer: 987-65-4320
    ('MEDICAL_CONTEXT', 'ssn_us', r'\b\d{3}-\d{2}-\d{4}\b', 0.85),
    # Krankenversichertennummer: ein Buchstabe, neun Ziffern (A948271635)
    ('MEDICAL_CONTEXT', 'versichertennummer', r'\b[A-Z]\d{9}\b', 0.8),
    # Praefix-Kennungen: MRN-..., SN-CV-994827104-DE, FP-8839-A92B-4410,
    # IMG-PAT-20260907-04, RD-..., AHB-..., DKT-... Ein Umbruch hinter dem
    # letzten Bindestrich ("SN-CV-994827104- DE") bleibt im Treffer.
    ('MEDICAL_CONTEXT', 'kennung_praefix',
     r'\b(?:MRN|FALL|SN|UDI|FP|IMG|RD|AHB|DKT)-[A-Z0-9]+(?:-[A-Z0-9]+)*(?:-\s?[A-Z]{1,2}\b)?', 0.85),
    # Arzt-/Betriebsstaettennummer: LANR: 847291044, BSNR: 249102800
    ('MEDICAL_CONTEXT', 'lanr_bsnr', r'\b(?:LANR|BSNR)\s*:?\s*\d{7,9}\b', 0.9),
    # --- Netzwerk -----------------------------------------------------------
    # URL, auch mit Zeilenumbruch hinter einem Bindestrich
    ('NETWORK_ID', 'url',
     r'\bhttps?://[^\s<>"\']+-\s+[^\s<>"\']+|\bhttps?://[^\s<>"\']+', 0.9),
    # Hostname/Domain ohne Schema, auch als Rest eines umbrochenen Links
    # (test.example.org/u/hv58)
    ('NETWORK_ID', 'domain',
     r'\b(?i:(?:[a-z0-9-]+\.)+(?:com|org|net|de|eu|info|io)(?:/[^\s<>"\']*)?)(?![\w-])', 0.7),
    ('NETWORK_ID', 'ipv4',
     r'\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b', 0.8),
    ('NETWORK_ID', 'mac_adresse', r'\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b', 0.9),
    # --- E-Mail mit Zeilenumbruch hinter einem Bindestrich -------------------
    ('EMAIL_ADDRESS', 'email_umbruch',
     r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*-\s+[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+', 0.95),
    # --- Kfz-Kennzeichen: D-HV 1958, M-AB 123E -------------------------------
    ('KFZ_KENNZEICHEN', 'kfz_kennzeichen',
     r'\b[A-ZÄÖÜ]{1,3}-[A-Z]{1,2}\s?\d{1,4}[EH]?\b', 0.6),
    # --- Uhrzeit (08:42, 06:30; "Uhr" bleibt lesbar) -----------------------------------------
    ('DATE_TIME', 'uhrzeit', r'\b(?:[01]?\d|2[0-3]):[0-5]\d\b', 0.5),
    # --- Wohnungsangabe: App. 12, Whg 3, Apt. 4B ----------------------------
    ('LOCATION', 'wohnungsnummer',
     r'\b(?:App|Apt|Whg|Wohnung)\.?\s?\d{1,4}[a-zA-Z]?\b', 0.7),
]


def upgrade():
    conn = op.get_bind()
    for name, placeholder, description in NEW_ENTITIES:
        conn.execute(sa.text("""
            INSERT INTO entities (name, placeholder, description, is_active, created_at, updated_at)
            VALUES (:name, :placeholder, :description, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT (name) DO NOTHING
        """), {'name': name, 'placeholder': placeholder, 'description': description})

    for entity, name, regex, score in PATTERNS:
        # idempotent by pattern name, skipped when the entity is missing
        conn.execute(sa.text("""
            INSERT INTO patterns (name, regex, keywords, score, entity_id, created_at, updated_at)
            SELECT :name, :regex, NULL, :score, e.id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM entities e
            WHERE e.name = :entity
              AND NOT EXISTS (SELECT 1 FROM patterns WHERE name = :name)
        """), {'name': name, 'regex': regex, 'score': score, 'entity': entity})


def downgrade():
    conn = op.get_bind()
    for _, name, _, _ in PATTERNS:
        conn.execute(sa.text("DELETE FROM patterns WHERE name = :name"), {'name': name})
    for name, _, _ in NEW_ENTITIES:
        conn.execute(sa.text("DELETE FROM entities WHERE name = :name"), {'name': name})
