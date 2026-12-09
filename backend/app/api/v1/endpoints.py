import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, String
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.crm_models import (
    Tenant, User, Service, CustomFieldDefinition, FieldUsageMetric, Booking, SchemaMigrationLog
)
from app.services.adaptive_storage import AdaptiveStorageEngine
from app.services.report_builder import DynamicReportBuilder
from app.services.booking_payment_service import BookingDispatchService, PaymentGatewayService
from app.ml.revenue_forecaster import SyntheticCRMDataGenerator, HybridRevenueForecaster

router = APIRouter()

TENANT_META = {
    "automaster": {
        "city": "Київ",
        "address": "вул. Велика Кільцева, 4Б",
        "rating": 4.9,
        "reviews_count": 148,
        "description": "Повний спектр діагностики, ремонту ходової та планового ТО.",
    },
    "blade-fade": {
        "city": "Львів",
        "address": "просп. Свободи, 22",
        "rating": 4.8,
        "reviews_count": 96,
        "description": "Чоловічі стрижки, оформлення бороди та королівське гоління.",
    },
}


class CustomFieldCreate(BaseModel):
    field_key: str
    label: str
    data_type: str = "STRING"
    is_required: bool = False
    enum_options: list[str] | None = None


class BookingCreateRequest(BaseModel):
    client_id: str
    service_id: str
    staff_id: str | None = None
    start_time: datetime
    custom_attributes: dict = {}
    payment_provider: str = "LIQPAY"


class ReportRequest(BaseModel):
    group_by_field: str
    filter_field: str | None = None
    filter_value: str | None = None
    sort_by: str = "total_revenue"
    sort_dir: str = "DESC"
    auto_promote: bool = True


class ForecastRequest(BaseModel):
    days_history: int = 180
    forecast_horizon: int = 14
    expected_no_show_rate: float = 0.09
    avg_ticket: float = 850.0


class LoginRequest(BaseModel):
    email: str
    password: str


def _match_id(col, val):
    s = str(val)
    if isinstance(col.type, String):
        return col.in_([s, s.replace("-", "")])
    try:
        return col == uuid.UUID(s)
    except Exception:
        return col == s


def _coerce_fk(col, val):
    if val is None:
        return None
    s = str(val)
    if isinstance(col.type, String):
        return s
    try:
        return uuid.UUID(s)
    except Exception:
        return s


def _serialize_tenant(t: Tenant) -> dict:
    meta = TENANT_META.get(t.slug, {
        "city": "Харків",
        "address": "вул. Сумська, 45",
        "rating": 4.7,
        "reviews_count": 64,
        "description": "Сервісний центр та попередній онлайн-запис клієнтів.",
    })
    return {
        "id": str(t.id),
        "name": t.name,
        "slug": t.slug,
        "business_type": t.business_type,
        "timezone": getattr(t, "timezone", "Europe/Kyiv"),
        "city": meta["city"],
        "address": meta["address"],
        "rating": meta["rating"],
        "reviews_count": meta["reviews_count"],
        "description": meta["description"],
    }


@router.get("/tenants")
async def list_tenants(db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(Tenant))
    return [_serialize_tenant(t) for t in res.scalars().all()]


@router.get("/tenants/{tenant_id}/overview")
async def get_tenant_overview(tenant_id: str, db: AsyncSession = Depends(get_db)):
    tenant = (await db.execute(select(Tenant).where(_match_id(Tenant.id, tenant_id)))).scalar_one_or_none()
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    services = (await db.execute(select(Service).where(_match_id(Service.tenant_id, tenant_id)))).scalars().all()
    users = (await db.execute(select(User).where(_match_id(User.tenant_id, tenant_id)))).scalars().all()
    fields = (await db.execute(select(CustomFieldDefinition).where(_match_id(CustomFieldDefinition.tenant_id, tenant_id)))).scalars().all()
    metrics = (await db.execute(select(FieldUsageMetric).where(_match_id(FieldUsageMetric.tenant_id, tenant_id)))).scalars().all()
    bookings = (await db.execute(select(Booking).where(_match_id(Booking.tenant_id, tenant_id)).order_by(Booking.start_time.desc()).limit(50))).scalars().all()
    mig_logs = (await db.execute(select(SchemaMigrationLog).where(_match_id(SchemaMigrationLog.tenant_id, tenant_id)).order_by(SchemaMigrationLog.created_at.desc()))).scalars().all()

    metrics_map = {str(m.field_definition_id): m for m in metrics}
    enriched_fields = []
    for f in fields:
        # Автоматично замінюємо технічне поле VIN-код на Модель автомобіля для СТО
        f_key = "car_model" if f.field_key == "vin_code" else f.field_key
        f_label = "Модель автомобіля" if f.field_key == "vin_code" else f.label
        m = metrics_map.get(str(f.id))
        enriched_fields.append({
            "id": str(f.id),
            "field_key": f_key,
            "label": f_label,
            "data_type": f.data_type,
            "is_required": f.is_required,
            "enum_options": f.enum_options,
            "storage_tier": f.storage_tier,
            "physical_column_name": f.physical_column_name,
            "total_reads_24h": m.total_reads_24h if m else 0,
            "filter_count_24h": m.filter_count_24h if m else 0,
            "group_count_24h": m.group_count_24h if m else 0,
            "avg_query_ms": float(m.avg_query_ms) if m else 0.0,
        })

    return {
        "tenant": _serialize_tenant(tenant),
        "services": services,
        "staff": [u for u in users if u.role == "STAFF"],
        "clients": [u for u in users if u.role == "CLIENT"],
        "custom_fields": enriched_fields,
        "recent_bookings": bookings,
        "migration_logs": mig_logs,
    }


@router.post("/tenants/{tenant_id}/custom-fields")
async def create_custom_field(tenant_id: str, payload: CustomFieldCreate, db: AsyncSession = Depends(get_db)):
    cf = CustomFieldDefinition(
        tenant_id=_coerce_fk(CustomFieldDefinition.tenant_id, tenant_id),
        field_key=payload.field_key,
        label=payload.label,
        data_type=payload.data_type,
        is_required=payload.is_required,
        enum_options=payload.enum_options,
        storage_tier="JSONB",
    )
    db.add(cf)
    await db.flush()
    db.add(FieldUsageMetric(field_definition_id=cf.id, tenant_id=_coerce_fk(FieldUsageMetric.tenant_id, tenant_id)))
    await db.commit()
    await db.refresh(cf)
    return cf


@router.post("/tenants/{tenant_id}/bookings")
async def create_booking(tenant_id: str, payload: BookingCreateRequest, db: AsyncSession = Depends(get_db)):
    try:
        booking, payment = await BookingDispatchService.create_booking(
            db=db,
            tenant_id=tenant_id,
            client_id=payload.client_id,
            service_id=payload.service_id,
            staff_id=payload.staff_id,
            start_time=payload.start_time,
            custom_attributes=payload.custom_attributes,
            provider=payload.payment_provider,
        )
        return {"booking": booking, "payment": payment}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/bookings/{booking_id}/pay-webhook")
async def simulate_payment_webhook(booking_id: str, success: bool = True, db: AsyncSession = Depends(get_db)):
    try:
        return await PaymentGatewayService.process_webhook(db, booking_id, success=success)
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.post("/tenants/{tenant_id}/bookings/{booking_id}/status/{target_status}")
async def change_booking_status(tenant_id: str, booking_id: str, target_status: str, db: AsyncSession = Depends(get_db)):
    try:
        return await BookingDispatchService.transition_booking(db, tenant_id, booking_id, target_status)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/tenants/{tenant_id}/reports/dynamic")
async def build_dynamic_report(tenant_id: str, payload: ReportRequest, db: AsyncSession = Depends(get_db)):
    try:
        return await DynamicReportBuilder.run_custom_field_report(
            db=db,
            tenant_id=tenant_id,
            group_by_field=payload.group_by_field,
            filter_field=payload.filter_field,
            filter_value=payload.filter_value,
            sort_by=payload.sort_by,
            sort_dir=payload.sort_dir,
            auto_promote=payload.auto_promote,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/adaptive-storage/fields/{field_id}/promote")
async def force_promote_field(field_id: str, db: AsyncSession = Depends(get_db)):
    return await AdaptiveStorageEngine.promote_field_to_column(db, field_id)


@router.post("/adaptive-storage/fields/{field_id}/demote")
async def force_demote_field(field_id: str, db: AsyncSession = Depends(get_db)):
    return await AdaptiveStorageEngine.demote_cold_field_to_jsonb(db, field_id)


@router.post("/tenants/{tenant_id}/forecast")
async def run_revenue_forecast(tenant_id: str, payload: ForecastRequest):
    history_df, future_df = SyntheticCRMDataGenerator.generate_history_and_calendar(
        days_history=payload.days_history,
        forecast_horizon=payload.forecast_horizon,
        avg_ticket=payload.avg_ticket,
        no_show_rate=payload.expected_no_show_rate,
    )
    return HybridRevenueForecaster.forecast_and_evaluate(
        history_df=history_df,
        future_df=future_df,
        expected_no_show_rate=payload.expected_no_show_rate,
    )


DEMO_ACCOUNTS = {
    "admin@crm.ua": {
        "password": "admin123",
        "full_name": "Системний Адміністратор",
        "role": "PLATFORM_ADMIN",
        "tenant_slug": None,
        "allowed_tabs": ["booking", "schema", "reports", "forecast"],
    },
    "owner@automaster.ua": {
        "password": "owner123",
        "full_name": "Олександр Ковальчук (Власник СТО)",
        "role": "TENANT_OWNER",
        "tenant_slug": "automaster",
        "allowed_tabs": ["booking", "schema", "reports", "forecast"],
    },
    "owner@bladefade.ua": {
        "password": "owner123",
        "full_name": "Максим Бондаренко (Власник Барбершопу)",
        "role": "TENANT_OWNER",
        "tenant_slug": "blade-fade",
        "allowed_tabs": ["booking", "schema", "reports", "forecast"],
    },
    "master@automaster.ua": {
        "password": "staff123",
        "full_name": "Ігор Мельник (Автомеханік)",
        "role": "STAFF",
        "tenant_slug": "automaster",
        "allowed_tabs": ["booking"],
    },
    "client@automaster.ua": {
        "password": "client123",
        "full_name": "Андрій Шевченко (Клієнт)",
        "role": "CLIENT",
        "tenant_slug": None,
        "allowed_tabs": ["catalog", "booking"],
    },
}


@router.post("/auth/login")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    acc = DEMO_ACCOUNTS.get(payload.email.strip().lower())
    if not acc or acc["password"] != payload.password:
        raise HTTPException(status_code=401, detail="Невірний email або пароль")

    tenant_id = None
    if acc["tenant_slug"]:
        t = (await db.execute(select(Tenant).where(Tenant.slug == acc["tenant_slug"]))).scalar_one_or_none()
        if t:
            tenant_id = str(t.id)

    return {
        "access_token": f"demo-jwt-{acc['role'].lower()}-{uuid.uuid4().hex[:8]}",
        "user": {
            "email": payload.email,
            "full_name": acc["full_name"],
            "role": acc["role"],
            "tenant_id": tenant_id,
            "allowed_tabs": acc["allowed_tabs"],
        },
    }