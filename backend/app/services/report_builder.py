import re
import time
from uuid import UUID
from sqlalchemy import text, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.crm_models import CustomFieldDefinition
from app.services.adaptive_storage import AdaptiveStorageEngine


class DynamicReportBuilder:
    """
    Dynamic Report Builder on Custom Tenant Fields.
    Automatically switches SQL expression between JSON and physical indexed column
    depending on storage_tier, and feeds real query latency + access telemetry
    back to AdaptiveStorageEngine.
    """

    @staticmethod
    def _validate_identifier(key: str) -> str:
        if not re.match(r"^[a-zA-Z0-9_]{1,64}$", key):
            raise ValueError(f"Unsafe field identifier rejected (SQLi protection): {key}")
        return key

    @classmethod
    async def run_custom_field_report(
        cls,
        db: AsyncSession,
        tenant_id: UUID,
        group_by_field: str,
        filter_field: str | None = None,
        filter_value: str | None = None,
        sort_by: str = "total_revenue",
        sort_dir: str = "DESC",
        auto_promote: bool = True,
    ) -> dict:
        group_by_field = cls._validate_identifier(group_by_field)
        if sort_by not in ("total_revenue", "booking_count", "dimension"):
            sort_by = "total_revenue"
        sort_dir = "ASC" if sort_dir.upper() == "ASC" else "DESC"

        stmt = select(CustomFieldDefinition).where(CustomFieldDefinition.tenant_id == tenant_id)
        fields = {f.field_key: f for f in (await db.execute(stmt)).scalars().all()}

        group_def = fields.get(group_by_field)
        if group_def and group_def.storage_tier == "INDEXED_COLUMN" and group_def.physical_column_name:
            dim_expr = f"b.{group_def.physical_column_name}"
            dim_source = f"INDEXED_COLUMN ({group_def.physical_column_name})"
        else:
            dim_expr = f"b.custom_attributes ->> '{group_by_field}'"
            dim_source = "JSON (custom_attributes)"

        where_clauses = ["b.tenant_id = :tenant_id", "b.status IN ('CONFIRMED', 'IN_PROGRESS', 'COMPLETED')"]
        params = {"tenant_id": str(tenant_id)}

        filter_def = None
        if filter_field and filter_value is not None:
            filter_field = cls._validate_identifier(filter_field)
            filter_def = fields.get(filter_field)
            if filter_def and filter_def.storage_tier == "INDEXED_COLUMN" and filter_def.physical_column_name:
                f_expr = f"b.{filter_def.physical_column_name}::text"
            else:
                f_expr = f"b.custom_attributes ->> '{filter_field}'"
            where_clauses.append(f"{f_expr} = :filter_val")
            params["filter_val"] = str(filter_value)

        sql = text(f"""
            SELECT
                COALESCE({dim_expr}::text, 'Не вказано') AS dimension,
                COUNT(b.id) AS booking_count,
                COALESCE(SUM(b.total_price), 0)::numeric(12,2) AS total_revenue,
                COALESCE(AVG(b.total_price), 0)::numeric(10,2) AS avg_ticket
            FROM bookings b
            WHERE {' AND '.join(where_clauses)}
            GROUP BY dimension
            ORDER BY {sort_by} {sort_dir}
            LIMIT 100;
        """)

        t0 = time.perf_counter()
        result = await db.execute(sql, params)
        rows = [
            {
                "dimension": r.dimension,
                "booking_count": int(r.booking_count),
                "total_revenue": float(r.total_revenue),
                "avg_ticket": float(r.avg_ticket),
            }
            for r in result.fetchall()
        ]
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)

        telemetry = {}
        if group_def:
            telemetry["group_by"] = await AdaptiveStorageEngine.record_field_access(
                db, tenant_id, group_by_field, "GROUP", elapsed_ms, auto_promote=auto_promote
            )
        if filter_def:
            telemetry["filter"] = await AdaptiveStorageEngine.record_field_access(
                db, tenant_id, filter_field, "FILTER", elapsed_ms, auto_promote=auto_promote
            )

        return {
            "tenant_id": str(tenant_id),
            "group_by_field": group_by_field,
            "storage_engine_used": dim_source,
            "execution_time_ms": elapsed_ms,
            "rows": rows,
            "adaptive_telemetry": telemetry,
        }
