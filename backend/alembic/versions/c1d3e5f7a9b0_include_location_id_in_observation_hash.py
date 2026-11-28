"""Include monitored location identity in observation deduplication.

Revision ID: c1d3e5f7a9b0
Revises: b2c3d4e5f6a7
Create Date: 2026-11-28 00:00:00.000000
"""

import hashlib
import json
from datetime import timezone
from typing import Sequence, Union

from alembic import op
from sqlalchemy.orm import Session


revision: str = "c1d3e5f7a9b0"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _utc_iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat()


def _compute_hash(row) -> str:
    provenance = row.provenance if isinstance(row.provenance, dict) else {}
    canonical = json.dumps(
        {
            "source": row.source,
            "dataset": row.dataset,
            "product": row.product,
            "scene_id": provenance.get("scene_id"),
            "variable": row.variable,
            "location_id": row.location_id,
            "location": (
                round(float(row.latitude), 5),
                round(float(row.longitude), 5),
            ),
            "observed_at": _utc_iso(row.observed_at),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upgrade() -> None:
    from app.models.environmental_observation import EnvironmentalObservationRecord

    session = Session(bind=op.get_bind())
    try:
        rows = session.query(EnvironmentalObservationRecord).all()
        for row in rows:
            row.observation_hash = _compute_hash(row)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def downgrade() -> None:
    # Location identity cannot be removed from hashes without potentially
    # collapsing distinct observations into the same unique key.
    raise NotImplementedError(
        "Cannot safely remove location identity from observation hashes"
    )
