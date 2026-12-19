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

from datetime import datetime
from typing import Optional

import bcrypt
from sqlalchemy.orm import Session

from .models import (
    AdminUser, AllowedValueModel, ApiKeyModel, AppSettingModel, AuditLogModel,
    ContextWordModel, DetectorModel, EntityModel, PatternModel,
    RequestTraceModel,
)


# ============================================================================
# App settings (admin-editable runtime configuration)
# ============================================================================

def get_app_settings(db: Session) -> dict[str, str]:
    """Return all persisted app settings as a key -> value mapping."""
    return {row.key: row.value for row in db.query(AppSettingModel).all()}


def set_app_settings(db: Session, values: dict[str, str]) -> None:
    """Create or update several app settings in one transaction."""
    for key, value in values.items():
        row = db.get(AppSettingModel, key)
        if row is None:
            db.add(AppSettingModel(key=key, value=value))
        else:
            row.value = value
            row.updated_at = datetime.utcnow()
    db.commit()


# ============================================================================
# Public anonymisation page (live switch + its API key)
# ============================================================================

PUBLIC_PAGE_KEY_NAME = "Öffentliche Seite"
_PUBLIC_ENABLED = "public_page_enabled"
_PUBLIC_KEY_ID = "public_page_api_key_id"


def get_public_page_key(db: Session) -> Optional[ApiKeyModel]:
    """Return the API key row the public page is bound to, or None."""
    raw = get_app_settings(db).get(_PUBLIC_KEY_ID)
    if not raw or not raw.isdigit():
        return None
    return get_api_key(db, int(raw))


def get_public_page_state(db: Session) -> dict:
    """Live state of the public page.

    ``live`` is true only while the switch is on **and** the bound API key
    still exists and is active - deactivating or deleting the key in
    /admin/api-keys takes the page offline immediately.
    """
    enabled = get_app_settings(db).get(_PUBLIC_ENABLED) == "true"
    key = get_public_page_key(db)
    return {
        "enabled": enabled,
        "live": bool(enabled and key and key.is_active),
        "key_id": key.id if key else None,
        "key_prefix": key.key_prefix if key else None,
        "key_active": bool(key and key.is_active),
    }


def enable_public_page(db: Session) -> ApiKeyModel:
    """Switch the public page on and make sure an active API key backs it.

    The plaintext key is never kept (only its bcrypt hash, like every key);
    the page runs server-side and needs only the key's row. An existing key
    is re-activated, a missing one is created.
    """
    from backend.security import generate_api_key  # local: security imports crud

    key = get_public_page_key(db)
    if key is None:
        _plaintext, prefix, key_hash = generate_api_key("public page")  # slug for the prefix (no umlauts)
        key = create_api_key(db, PUBLIC_PAGE_KEY_NAME, prefix, key_hash)
    elif not key.is_active:
        set_api_key_active(db, key.id, True)
    set_app_settings(db, {_PUBLIC_ENABLED: "true", _PUBLIC_KEY_ID: str(key.id)})
    return key


def disable_public_page(db: Session) -> None:
    """Switch the public page off and deactivate its key."""
    key = get_public_page_key(db)
    if key is not None and key.is_active:
        set_api_key_active(db, key.id, False)
    set_app_settings(db, {_PUBLIC_ENABLED: "false"})


# ============================================================================
# Detector Model CRUD (transformer on/off switches)
# ============================================================================

def get_detector_models(db: Session) -> list[DetectorModel]:
    """Get all detector model rows."""
    return db.query(DetectorModel).all()


def get_detector_model_by_name(db: Session, name: str) -> Optional[DetectorModel]:
    """Get a detector model row by its registry key."""
    return db.query(DetectorModel).filter(DetectorModel.name == name).first()


def set_detector_model_active(db: Session, name: str, is_active: bool) -> Optional[DetectorModel]:
    """Set a detector model's active flag, creating the row if missing."""
    row = get_detector_model_by_name(db, name)
    if not row:
        row = DetectorModel(name=name, is_active=is_active)
        db.add(row)
    else:
        row.is_active = is_active
        row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return row


def sync_detector_models(db: Session, all_keys: list[str], active_keys: list[str]) -> list[str]:
    """
    Set exactly ``active_keys`` active and every other key in ``all_keys``
    inactive (ENTITYGUARD_MODELS at startup). Returns the keys whose state
    actually changed, so callers only audit real changes.
    """
    changed = []
    for key in all_keys:
        row = get_detector_model_by_name(db, key)
        want = key in active_keys
        if bool(row.is_active if row else False) != want:
            set_detector_model_active(db, key, want)
            changed.append(key)
    return changed


# ============================================================================
# Pattern CRUD (scoped to an entity)
# ============================================================================

def get_pattern(db: Session, pattern_id: int) -> Optional[PatternModel]:
    """Get a pattern by ID."""
    return db.query(PatternModel).filter(PatternModel.id == pattern_id).first()


def get_pattern_by_name(db: Session, name: str) -> Optional[PatternModel]:
    """Get a pattern by name."""
    return db.query(PatternModel).filter(PatternModel.name == name).first()


def get_patterns_by_entity(db: Session, entity_id: int) -> list[PatternModel]:
    """Get all patterns for an entity."""
    return db.query(PatternModel).filter(PatternModel.entity_id == entity_id).all()


def create_pattern(
    db: Session,
    name: str,
    regex: str,
    score: float,
    entity_id: int,
    keywords: Optional[str] = None
) -> PatternModel:
    """Create a new pattern for an entity."""
    pattern = PatternModel(
        name=name,
        regex=regex,
        score=score,
        entity_id=entity_id,
        keywords=keywords,
    )
    db.add(pattern)
    db.commit()
    db.refresh(pattern)
    return pattern


def update_pattern(
    db: Session,
    pattern_id: int,
    name: Optional[str] = None,
    regex: Optional[str] = None,
    score: Optional[float] = None,
    keywords: Optional[str] = None
) -> Optional[PatternModel]:
    """Update a pattern."""
    pattern = get_pattern(db, pattern_id)
    if not pattern:
        return None

    if name is not None:
        pattern.name = name
    if regex is not None:
        pattern.regex = regex
    if score is not None:
        pattern.score = score
    pattern.keywords = keywords

    pattern.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(pattern)
    return pattern


def delete_pattern(db: Session, pattern_id: int) -> bool:
    """Delete a pattern."""
    pattern = get_pattern(db, pattern_id)
    if not pattern:
        return False

    db.delete(pattern)
    db.commit()
    return True


# ============================================================================
# Context Word CRUD (scoped to an entity)
# ============================================================================

def get_context_word(db: Session, context_word_id: int) -> Optional[ContextWordModel]:
    """Get a context word by ID."""
    return db.query(ContextWordModel).filter(ContextWordModel.id == context_word_id).first()


def get_context_words_by_entity(db: Session, entity_id: int) -> list[ContextWordModel]:
    """Get all context words for an entity."""
    return db.query(ContextWordModel).filter(ContextWordModel.entity_id == entity_id).all()


def create_context_word(db: Session, word: str, entity_id: int) -> ContextWordModel:
    """Create a new context word for an entity."""
    context_word = ContextWordModel(word=word, entity_id=entity_id)
    db.add(context_word)
    db.commit()
    db.refresh(context_word)
    return context_word


def delete_context_word(db: Session, context_word_id: int) -> bool:
    """Delete a context word."""
    context_word = get_context_word(db, context_word_id)
    if not context_word:
        return False

    db.delete(context_word)
    db.commit()
    return True


# ============================================================================
# Admin User CRUD
# ============================================================================

def get_admin_user(db: Session, user_id: int) -> Optional[AdminUser]:
    """Get an admin user by ID."""
    return db.query(AdminUser).filter(AdminUser.id == user_id).first()


def get_admin_user_by_username(db: Session, username: str) -> Optional[AdminUser]:
    """Get an admin user by username."""
    return db.query(AdminUser).filter(AdminUser.username == username).first()


def create_admin_user(db: Session, username: str, password: str, role: str = "admin") -> AdminUser:
    """Create a new admin user with hashed password."""
    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    user = AdminUser(username=username, password_hash=password_hash, role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_admin_users(db: Session) -> list[AdminUser]:
    """Get all admin users, ordered by username."""
    return db.query(AdminUser).order_by(AdminUser.username).all()


def count_active_admins(db: Session) -> int:
    """Count active users with the 'admin' role."""
    return (
        db.query(AdminUser)
        .filter(AdminUser.is_active.is_(True), AdminUser.role == "admin")
        .count()
    )


def set_admin_user_active(db: Session, user_id: int, is_active: bool) -> Optional[AdminUser]:
    """Activate or deactivate an admin user."""
    user = get_admin_user(db, user_id)
    if not user:
        return None

    user.is_active = is_active
    db.commit()
    db.refresh(user)
    return user


def update_admin_role(db: Session, user_id: int, role: str) -> Optional[AdminUser]:
    """Change an admin user's role ('admin' or 'viewer')."""
    user = get_admin_user(db, user_id)
    if not user:
        return None

    user.role = role
    db.commit()
    db.refresh(user)
    return user


def delete_admin_user(db: Session, user_id: int) -> bool:
    """Delete an admin user."""
    user = get_admin_user(db, user_id)
    if not user:
        return False

    db.delete(user)
    db.commit()
    return True


def update_admin_password(db: Session, user_id: int, new_password: str) -> Optional[AdminUser]:
    """Update an admin user's password."""
    user = get_admin_user(db, user_id)
    if not user:
        return None

    user.password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    user.last_password_change = datetime.utcnow()
    db.commit()
    db.refresh(user)
    return user


def ensure_env_admin(db: Session, username: str, password: str) -> Optional[str]:
    """
    Make sure ``username`` exists as an active admin with ``password``.

    Used at startup for ENTITYGUARD_ADMIN_PASSWORD: the environment is the
    source of truth, so a password changed in the UI is reset on the next
    start. Nothing is written when the account already matches.

    Returns:
        Optional[str]: "created", "updated" or None (already in sync).
    """
    user = get_admin_user_by_username(db, username)
    if not user:
        user = create_admin_user(db, username, password, role="admin")
        user.last_password_change = datetime.utcnow()
        db.commit()
        result = "created"
    else:
        password_ok = verify_password(password, user.password_hash)
        if password_ok and user.is_active and user.role == "admin":
            return None
        if not password_ok:
            user.password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            user.last_password_change = datetime.utcnow()
        user.is_active = True
        user.role = "admin"
        db.commit()
        result = "updated"

    log_audit(
        db,
        action="create" if result == "created" else "password_change",
        summary=f"Admin-Konto '{username}' per ENTITYGUARD_ADMIN_PASSWORD "
                f"{'angelegt' if result == 'created' else 'gesetzt'}",
        actor_username="ENV",
        target_type="admin_user", target_id=user.id, target_label=username,
    )
    return result


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))


def authenticate_admin_user(db: Session, username: str, password: str) -> Optional[AdminUser]:
    """Authenticate an admin user by username and password."""
    user = get_admin_user_by_username(db, username)
    if not user:
        return None
    if not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


# ============================================================================
# Entity CRUD
# ============================================================================

def get_entity(db: Session, entity_id: int) -> Optional[EntityModel]:
    """Get an entity by ID."""
    return db.query(EntityModel).filter(EntityModel.id == entity_id).first()


def get_entity_by_name(db: Session, name: str) -> Optional[EntityModel]:
    """Get an entity by name."""
    return db.query(EntityModel).filter(EntityModel.name == name).first()


def get_entities(db: Session, active_only: bool = False) -> list[EntityModel]:
    """Get all entities, optionally filtering to active only."""
    query = db.query(EntityModel)
    if active_only:
        query = query.filter(EntityModel.is_active.is_(True))
    return query.all()


def create_entity(
    db: Session,
    name: str,
    placeholder: str,
    description: Optional[str] = None,
    is_active: bool = True
) -> EntityModel:
    """Create a new entity."""
    entity = EntityModel(
        name=name,
        placeholder=placeholder,
        description=description,
        is_active=is_active
    )
    db.add(entity)
    db.commit()
    db.refresh(entity)
    return entity


def update_entity(
    db: Session,
    entity_id: int,
    name: Optional[str] = None,
    placeholder: Optional[str] = None,
    description: Optional[str] = None,
    is_active: Optional[bool] = None
) -> Optional[EntityModel]:
    """Update an entity."""
    entity = get_entity(db, entity_id)
    if not entity:
        return None

    if name is not None:
        entity.name = name
    if placeholder is not None:
        entity.placeholder = placeholder
    if description is not None:
        entity.description = description
    if is_active is not None:
        entity.is_active = is_active

    entity.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(entity)
    return entity


def delete_entity(db: Session, entity_id: int) -> bool:
    """Delete an entity."""
    entity = get_entity(db, entity_id)
    if not entity:
        return False

    db.delete(entity)
    db.commit()
    return True


# ============================================================================
# Allow-List CRUD
# ============================================================================

def get_allowed_value(db: Session, allowed_value_id: int) -> Optional[AllowedValueModel]:
    """Get an allow-listed value by ID."""
    return db.query(AllowedValueModel).filter(AllowedValueModel.id == allowed_value_id).first()


def get_allowed_values(db: Session) -> list[AllowedValueModel]:
    """Get all allow-listed values."""
    return db.query(AllowedValueModel).all()


def get_allowed_value_by_value(db: Session, value: str) -> Optional[AllowedValueModel]:
    """Get an allow-listed value by its exact string."""
    return db.query(AllowedValueModel).filter(AllowedValueModel.value == value).first()


def create_allowed_value(
    db: Session,
    value: str,
    description: Optional[str] = None
) -> AllowedValueModel:
    """Create a new allow-listed value."""
    allowed_value = AllowedValueModel(value=value, description=description)
    db.add(allowed_value)
    db.commit()
    db.refresh(allowed_value)
    return allowed_value


def delete_allowed_value(db: Session, allowed_value_id: int) -> bool:
    """Delete an allow-listed value."""
    allowed_value = get_allowed_value(db, allowed_value_id)
    if not allowed_value:
        return False

    db.delete(allowed_value)
    db.commit()
    return True


# ============================================================================
# API Key CRUD
# ============================================================================

def get_api_keys(db: Session) -> list[ApiKeyModel]:
    """Get all API keys, newest first."""
    return db.query(ApiKeyModel).order_by(ApiKeyModel.created_at.desc()).all()


def get_api_key(db: Session, api_key_id: int) -> Optional[ApiKeyModel]:
    """Get an API key by ID."""
    return db.query(ApiKeyModel).filter(ApiKeyModel.id == api_key_id).first()


def get_active_api_keys(db: Session) -> list[ApiKeyModel]:
    """Get all active API keys (used for request authentication)."""
    return db.query(ApiKeyModel).filter(ApiKeyModel.is_active.is_(True)).all()


def create_api_key(db: Session, name: str, key_prefix: str, key_hash: str) -> ApiKeyModel:
    """Create a new API key row (label + hash only; the plaintext is shown once)."""
    api_key = ApiKeyModel(name=name, key_prefix=key_prefix, key_hash=key_hash)
    db.add(api_key)
    db.commit()
    db.refresh(api_key)
    return api_key


def set_api_key_active(db: Session, api_key_id: int, is_active: bool) -> Optional[ApiKeyModel]:
    """Activate or deactivate an API key."""
    api_key = get_api_key(db, api_key_id)
    if not api_key:
        return None

    api_key.is_active = is_active
    db.commit()
    db.refresh(api_key)
    return api_key


def touch_api_key(db: Session, api_key_id: int) -> None:
    """Record a successful use of an API key (best-effort)."""
    api_key = get_api_key(db, api_key_id)
    if not api_key:
        return

    api_key.last_used_at = datetime.utcnow()
    db.commit()


def delete_api_key(db: Session, api_key_id: int) -> bool:
    """Delete an API key."""
    api_key = get_api_key(db, api_key_id)
    if not api_key:
        return False

    db.delete(api_key)
    db.commit()
    return True

# ============================================================================
# Audit Log CRUD
# ============================================================================

def log_audit(
    db: Session,
    action: str,
    summary: str,
    actor_id: Optional[int] = None,
    actor_username: Optional[str] = None,
    target_type: Optional[str] = None,
    target_id: Optional[int] = None,
    target_label: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> AuditLogModel:
    """Append one entry to the audit log (never stores changed values)."""
    entry = AuditLogModel(
        action=action,
        summary=summary,
        actor_id=actor_id,
        actor_username=actor_username,
        target_type=target_type,
        target_id=target_id,
        target_label=target_label,
        ip_address=ip_address,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def _audit_query(
    db: Session,
    actor_username: Optional[str] = None,
    action: Optional[str] = None,
    target_type: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
):
    """Build the shared audit-log query with all optional filters applied."""
    query = db.query(AuditLogModel)
    if actor_username:
        query = query.filter(AuditLogModel.actor_username == actor_username)
    if action:
        query = query.filter(AuditLogModel.action == action)
    if target_type:
        query = query.filter(AuditLogModel.target_type == target_type)
    if date_from:
        query = query.filter(AuditLogModel.created_at >= date_from)
    if date_to:
        query = query.filter(AuditLogModel.created_at <= date_to)
    return query


def get_audit_logs(
    db: Session,
    limit: int = 100,
    offset: int = 0,
    actor_username: Optional[str] = None,
    action: Optional[str] = None,
    target_type: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
) -> list[AuditLogModel]:
    """Get audit entries, newest first, with optional filters."""
    return (
        _audit_query(db, actor_username, action, target_type, date_from, date_to)
        .order_by(AuditLogModel.created_at.desc(), AuditLogModel.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def count_audit_logs(
    db: Session,
    actor_username: Optional[str] = None,
    action: Optional[str] = None,
    target_type: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
) -> int:
    """Count audit entries matching the same filters as get_audit_logs."""
    return _audit_query(db, actor_username, action, target_type, date_from, date_to).count()


def iter_audit_logs(
    db: Session,
    actor_username: Optional[str] = None,
    action: Optional[str] = None,
    target_type: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    batch_size: int = 1000,
):
    """Yield every matching audit entry (newest first) in batches for export.

    Unlike get_audit_logs this has no page limit, so a full export of the
    append-only log stays memory-bounded.
    """
    offset = 0
    while True:
        batch = get_audit_logs(
            db, limit=batch_size, offset=offset,
            actor_username=actor_username, action=action, target_type=target_type,
            date_from=date_from, date_to=date_to,
        )
        if not batch:
            return
        yield from batch
        if len(batch) < batch_size:
            return
        offset += batch_size


# ============================================================================
# Request Trace CRUD (content-free)
# ============================================================================

def create_request_trace(
    db: Session,
    source: str,
    input_length: int,
    mask_count: int,
    entity_counts: Optional[str] = None,
    latency_ms: Optional[float] = None,
    success: bool = True,
    api_key_prefix: Optional[str] = None,
    input_hmac: Optional[str] = None,
) -> RequestTraceModel:
    """Append one content-free request trace row."""
    trace = RequestTraceModel(
        source=source,
        input_length=input_length,
        mask_count=mask_count,
        entity_counts=entity_counts,
        latency_ms=latency_ms,
        success=success,
        api_key_prefix=api_key_prefix,
        input_hmac=input_hmac,
    )
    db.add(trace)
    db.commit()
    db.refresh(trace)
    return trace


def get_request_traces(
    db: Session,
    limit: int = 100,
    offset: int = 0,
    source: Optional[str] = None,
) -> list[RequestTraceModel]:
    """Get trace rows, newest first, with an optional source filter."""
    query = db.query(RequestTraceModel)
    if source:
        query = query.filter(RequestTraceModel.source == source)
    return (
        query.order_by(RequestTraceModel.created_at.desc(), RequestTraceModel.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def count_request_traces(db: Session, source: Optional[str] = None) -> int:
    """Count trace rows matching the same filters as get_request_traces."""
    query = db.query(RequestTraceModel)
    if source:
        query = query.filter(RequestTraceModel.source == source)
    return query.count()


def delete_old_request_traces(db: Session, cutoff: datetime) -> int:
    """Delete trace rows created before `cutoff`; returns the number removed."""
    deleted = (
        db.query(RequestTraceModel)
        .filter(RequestTraceModel.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    db.commit()
    return deleted
