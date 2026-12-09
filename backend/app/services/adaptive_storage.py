import re
import time
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.crm_models import CustomFieldDefinition, FieldUsageMetric, SchemaMigrationLog, Tenant
from app.core.config import settings

logger = logging.getLogger("adaptive_storage")

PG_TYPE_MAP = {
    "STRING": "VARCHAR(255)",
    "NUMBER": "NUMERIC(14, 4)",
    "BOOLEAN": "BOOLEAN",
    "DATE": "TIMESTAMPTZ",
    "ENUM": "VARCHAR(100)",
}

PG_CAST_MAP = {
    "STRING": "TEXT",
    "NUMBER": "NUMERIC(14, 4)",
    "BOOLEAN": "BOOLEAN",
    "DATE": "TIMESTAMPTZ",
    "ENUM": "TEXT",
}


class AdaptiveStorageEngine:
    """
    Scientific Novelty #1: Zero-Downtime Adaptive Attribute Storage Engine.
    - Tracks telemetry (filter, sort, group-by counts) on tenant custom fields.
    - Automatically promotes HOT fields (total_reads_24h >= threshold) from JSON to a dedicated
      indexed PostgreSQL column (using batched backfill + B-tree index).
    - Automatically demotes (cools) COLD fields back to JSON to prevent table bloat and respect tenant quotas.
    """

    @staticmethod
    def build_physical_column_name(tenant_id: UUID, field_key: str) -> str:
        safe_tenant = str(tenant_id).replace("-", "")[:8]
        safe_key = re.sub(r"[^a-z0-9_]", "_", field_key.lower())[:32]
        return f"cf_{safe_tenant}_{safe_key}"

    @classmethod
    async def record_field_access(
        cls,
        db: AsyncSession,
        tenant_id: UUID,
        field_key: str,
        access_type: str,
        query_ms: float,
        auto_promote: bool = True,
    ) -> dict:
        stmt = (
            select(CustomFieldDefinition)
            .where(CustomFieldDefinition.tenant_id == tenant_id, CustomFieldDefinition.field_key == field_key)
        )
        res = await db.execute(stmt)
        field_def = res.scalar_one_or_none()
        if not field_def:
            return {"status": "ignored", "reason": "field_not_found"}

        m_stmt = select(FieldUsageMetric).where(FieldUsageMetric.field_definition_id == field_def.id)
        m_res = await db.execute(m_stmt)
        metric = m_res.scalar_one_or_none()

        if not metric:
            metric = FieldUsageMetric(
                field_definition_id=field_def.id,
                tenant_id=tenant_id,
                filter_count_24h=0,
                sort_count_24h=0,
                group_count_24h=0,
                total_reads_24h=0,
                avg_query_ms=query_ms,
            )
            db.add(metric)
            await db.flush()

        if access_type == "FILTER":
            metric.filter_count_24h += 1
        elif access_type == "SORT":
            metric.sort_count_24h += 1
        elif access_type == "GROUP":
            metric.group_count_24h += 1

        prev_total = metric.total_reads_24h
        metric.total_reads_24h += 1
        metric.avg_query_ms = round(((float(metric.avg_query_ms) * prev_total) + query_ms) / metric.total_reads_24h, 2)
        metric.last_accessed_at = datetime.now(timezone.utc)
        await db.commit()

        promoted = False
        if (
            auto_promote
            and field_def.storage_tier == "JSON"
            and metric.total_reads_24h >= settings.HOT_FIELD_READ_THRESHOLD
        ):
            mig_res = await cls.promote_field_to_column(db, field_def.id)
            promoted = mig_res.get("migrated", False)

        return {
            "field_key": field_key,
            "storage_tier": field_def.storage_tier,
            "total_reads_24h": metric.total_reads_24h,
            "avg_query_ms": float(metric.avg_query_ms),
            "promoted": promoted,
        }

    @classmethod
    async def promote_field_to_column(cls, db: AsyncSession, field_definition_id: UUID) -> dict:
        t0 = time.perf_counter()
        res = await db.execute(select(CustomFieldDefinition).where(CustomFieldDefinition.id == field_definition_id))
        field_def = res.scalar_one_or_none()
        if not field_def or field_def.storage_tier != "JSON":
            return {"migrated": False, "reason": "Not eligible or already migrated"}

        tenant_res = await db.execute(select(Tenant).where(Tenant.id == field_def.tenant_id))
        tenant = tenant_res.scalar_one()
        count_stmt = select(func.count(CustomFieldDefinition.id)).where(
            CustomFieldDefinition.tenant_id == field_def.tenant_id,
            CustomFieldDefinition.storage_tier == "INDEXED_COLUMN",
        )
        active_cols = (await db.execute(count_stmt)).scalar() or 0
        if active_cols >= tenant.max_physical_columns:
            return {"migrated": False, "reason": f"Tenant physical column quota ({tenant.max_physical_columns}) reached"}

        m_res = await db.execute(select(FieldUsageMetric).where(FieldUsageMetric.field_definition_id == field_def.id))
        metric = m_res.scalar_one_or_none()
        before_ms = float(metric.avg_query_ms) if metric else 0.0

        col_name = cls.build_physical_column_name(field_def.tenant_id, field_def.field_key)
        pg_type = PG_TYPE_MAP.get(field_def.data_type, "VARCHAR(255)")
        pg_cast = PG_CAST_MAP.get(field_def.data_type, "TEXT")

        field_def.storage_tier = "MIGRATING_TO_COL"
        field_def.physical_column_name = col_name
        await db.commit()

        await db.execute(text(f"ALTER TABLE bookings ADD COLUMN IF NOT EXISTS {col_name} {pg_type};"))
        await db.commit()

        total_backfilled = 0
        while True:
            backfill_sql = text(f"""
                WITH batch AS (
                    SELECT id FROM bookings
                    WHERE tenant_id = :tid
                      AND {col_name} IS NULL
                      AND custom_attributes ? :fkey
                    LIMIT 1000
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE bookings b
                SET {col_name} = NULLIF(b.custom_attributes ->> :fkey, '')::{pg_cast}
                FROM batch
                WHERE b.id = batch.id;
            """)
            upd_res = await db.execute(backfill_sql, {"tid": str(field_def.tenant_id), "fkey": field_def.field_key})
            await db.commit()
            if upd_res.rowcount == 0:
                break
            total_backfilled += upd_res.rowcount

        idx_name = f"idx_{col_name}"
        await db.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON bookings (tenant_id, {col_name});"))
        await db.commit()

        field_def.storage_tier = "INDEXED_COLUMN"
        field_def.updated_at = datetime.now(timezone.utc)
        if metric:
            metric.last_migrated_at = datetime.now(timezone.utc)

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        log_entry = SchemaMigrationLog(
            tenant_id=field_def.tenant_id,
            field_definition_id=field_def.id,
            direction="PROMOTE_TO_COLUMN",
            physical_column_name=col_name,
            rows_backfilled=total_backfilled,
            duration_ms=duration_ms,
            before_avg_query_ms=before_ms,
        )
        db.add(log_entry)
        await db.commit()

        logger.info(f"Promoted field '{field_def.field_key}' -> '{col_name}' ({total_backfilled} rows in {duration_ms} ms)")
        return {
            "migrated": True,
            "direction": "PROMOTE_TO_COLUMN",
            "field_key": field_def.field_key,
            "physical_column_name": col_name,
            "rows_backfilled": total_backfilled,
            "duration_ms": duration_ms,
        }

    @classmethod
    async def demote_cold_field_to_jsonb(cls, db: AsyncSession, field_definition_id: UUID) -> dict:
        t0 = time.perf_counter()
        res = await db.execute(select(CustomFieldDefinition).where(CustomFieldDefinition.id == field_definition_id))
        field_def = res.scalar_one_or_none()
        if not field_def or field_def.storage_tier != "INDEXED_COLUMN" or not field_def.physical_column_name:
            return {"migrated": False, "reason": "Field is not in INDEXED_COLUMN tier"}

        col_name = field_def.physical_column_name
        field_def.storage_tier = "COOLING_TO_JSON"
        await db.commit()

        sync_sql = text(f"""
            UPDATE bookings
            SET custom_attributes = jsonb_set(
                custom_attributes,
                ARRAY[:fkey],
                to_jsonb({col_name}::text),
                true
            )
            WHERE tenant_id = :tid AND {col_name} IS NOT NULL;
        """)
        sync_res = await db.execute(sync_sql, {"tid": str(field_def.tenant_id), "fkey": field_def.field_key})
        await db.commit()

        idx_name = f"idx_{col_name}"
        await db.execute(text(f"DROP INDEX IF EXISTS {idx_name};"))
        await db.execute(text(f"ALTER TABLE bookings DROP COLUMN IF EXISTS {col_name};"))

        field_def.storage_tier = "JSON"
        field_def.physical_column_name = None
        field_def.updated_at = datetime.now(timezone.utc)

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        db.add(
            SchemaMigrationLog(
                tenant_id=field_def.tenant_id,
                field_definition_id=field_def.id,
                direction="DEMOTE_TO_JSON",
                physical_column_name=col_name,
                rows_backfilled=sync_res.rowcount,
                duration_ms=duration_ms,
            )
        )
        await db.commit()
        return {
            "migrated": True,
            "direction": "DEMOTE_TO_JSON",
            "field_key": field_def.field_key,
            "dropped_column": col_name,
            "duration_ms": duration_ms,
        }

    @classmethod
    async def run_background_cooling_cycle(cls, db: AsyncSession) -> list[dict]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=settings.COLD_FIELD_DAYS_THRESHOLD)
        stmt = (
            select(CustomFieldDefinition)
            .join(FieldUsageMetric, FieldUsageMetric.field_definition_id == CustomFieldDefinition.id)
            .where(
                CustomFieldDefinition.storage_tier == "INDEXED_COLUMN",
                FieldUsageMetric.last_accessed_at < cutoff,
            )
        )
        cold_fields = (await db.execute(stmt)).scalars().all()
        results = []
        for f in cold_fields:
            results.append(await cls.demote_cold_field_to_jsonb(db, f.id))
        return results
