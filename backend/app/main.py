import random
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine, Base
from app.api.v1.endpoints import router as api_router
from app.models.crm_models import Tenant, User, Service, CustomFieldDefinition, FieldUsageMetric, Booking

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Мультиорендна CRM-система для малого бізнесу з адаптивним зберіганням атрибутів та гібридним прогнозуванням доходу",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.API_V1_STR)


@app.on_event("startup")
async def seed_initial_data():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        existing = (await db.execute(select(Tenant))).scalars().first()
        if existing:
            return

        sto = Tenant(slug="sto-automaster", name="СТО «АвтоМайстер»", business_type="AUTO_SERVICE", max_physical_columns=15)
        barber = Tenant(slug="blade-and-fade", name="Барбершоп «Blade & Fade»", business_type="BARBERSHOP", max_physical_columns=15)
        db.add_all([sto, barber])
        await db.flush()

        sto_owner = User(tenant_id=sto.id, role="TENANT_OWNER", full_name="Олександр Ковальчук", email="owner@automaster.ua", password_hash="hashed")
        sto_staff1 = User(tenant_id=sto.id, role="STAFF", full_name="Ігор Мельник (Моторист)", email="igor@automaster.ua", specialization="Двигун та ходова", password_hash="hashed")
        sto_staff2 = User(tenant_id=sto.id, role="STAFF", full_name="Тарас Бондар (Автоелектрик)", email="taras@automaster.ua", specialization="Діагностика ЕБУ", password_hash="hashed")
        sto_client = User(tenant_id=sto.id, role="CLIENT", full_name="Петренко Сергій", email="petrenko@gmail.com", phone="+380671112233", total_visits=4, no_show_count=0, password_hash="hashed")

        b_owner = User(tenant_id=barber.id, role="TENANT_OWNER", full_name="Максим Савченко", email="owner@bladefade.ua", password_hash="hashed")
        b_staff1 = User(tenant_id=barber.id, role="STAFF", full_name="Артем Кравчук (Топ-барбер)", email="artem@bladefade.ua", specialization="Fade & Борода", password_hash="hashed")
        b_client = User(tenant_id=barber.id, role="CLIENT", full_name="Дмитро Лисенко", email="d.lysenko@gmail.com", phone="+380934445566", total_visits=6, no_show_count=1, password_hash="hashed")
        db.add_all([sto_owner, sto_staff1, sto_staff2, sto_client, b_owner, b_staff1, b_client])
        await db.flush()

        s_diag = Service(tenant_id=sto.id, name="Комп'ютерна діагностика", duration_minutes=60, base_price=850.00)
        s_oil = Service(tenant_id=sto.id, name="Заміна мастила та фільтрів", duration_minutes=90, base_price=1450.00)
        s_hair = Service(tenant_id=barber.id, name="Чоловіча стрижка + укладка", duration_minutes=45, base_price=600.00)
        s_combo = Service(tenant_id=barber.id, name="Комплекс: Стрижка + Борода", duration_minutes=75, base_price=950.00)
        db.add_all([s_diag, s_oil, s_hair, s_combo])
        await db.flush()

        cf_brand = CustomFieldDefinition(tenant_id=sto.id, field_key="car_brand", label="Марка автомобіля", data_type="ENUM", is_required=True, enum_options=["Toyota", "Volkswagen", "BMW", "Audi", "Renault", "Skoda"])
        cf_vin = CustomFieldDefinition(tenant_id=sto.id, field_key="vin_code", label="VIN-код кузова", data_type="STRING", is_required=False)
        cf_mileage = CustomFieldDefinition(tenant_id=sto.id, field_key="mileage_km", label="Пробіг (тис. км)", data_type="NUMBER", is_required=False)

        cf_style = CustomFieldDefinition(tenant_id=barber.id, field_key="haircut_style", label="Тип стрижки", data_type="ENUM", is_required=True, enum_options=["Crop", "Low Fade", "Undercut", "Classic"])
        cf_drink = CustomFieldDefinition(tenant_id=barber.id, field_key="complimentary_drink", label="Напій клієнту", data_type="STRING", is_required=False)
        db.add_all([cf_brand, cf_vin, cf_mileage, cf_style, cf_drink])
        await db.flush()

        db.add_all([
            FieldUsageMetric(field_definition_id=cf_brand.id, tenant_id=sto.id, group_count_24h=32, filter_count_24h=15, total_reads_24h=47, avg_query_ms=18.4),
            FieldUsageMetric(field_definition_id=cf_vin.id, tenant_id=sto.id, filter_count_24h=3, total_reads_24h=3, avg_query_ms=12.1),
            FieldUsageMetric(field_definition_id=cf_mileage.id, tenant_id=sto.id, sort_count_24h=5, total_reads_24h=5, avg_query_ms=14.0),
            FieldUsageMetric(field_definition_id=cf_style.id, tenant_id=barber.id, group_count_24h=28, total_reads_24h=28, avg_query_ms=15.2),
            FieldUsageMetric(field_definition_id=cf_drink.id, tenant_id=barber.id, total_reads_24h=1, avg_query_ms=9.5),
        ])

        now = datetime.now(timezone.utc)
        brands = ["Toyota", "Volkswagen", "BMW", "Audi", "Skoda", "Renault"]
        for i in range(60):
            b_brand = random.choice(brands)
            srv = s_diag if i % 2 == 0 else s_oil
            st = now - timedelta(days=random.randint(1, 30), hours=random.randint(1, 6))
            bk = Booking(
                tenant_id=sto.id,
                client_id=sto_client.id,
                staff_id=sto_staff1.id if i % 2 == 0 else sto_staff2.id,
                service_id=srv.id,
                start_time=st,
                end_time=st + timedelta(minutes=srv.duration_minutes),
                status="COMPLETED",
                total_price=srv.base_price,
                custom_attributes={"car_brand": b_brand, "mileage_km": random.randint(45, 240)},
            )
            db.add(bk)

        styles = ["Low Fade", "Crop", "Undercut", "Classic"]
        for i in range(40):
            st_name = random.choice(styles)
            srv = s_hair if i % 2 == 0 else s_combo
            st = now - timedelta(days=random.randint(1, 25), hours=random.randint(1, 5))
            bk = Booking(
                tenant_id=barber.id,
                client_id=b_client.id,
                staff_id=b_staff1.id,
                service_id=srv.id,
                start_time=st,
                end_time=st + timedelta(minutes=srv.duration_minutes),
                status="COMPLETED",
                total_price=srv.base_price,
                custom_attributes={"haircut_style": st_name, "complimentary_drink": "Еспресо"},
            )
            db.add(bk)

        await db.commit()


@app.get("/health")
async def health():
    return {"status": "ok"}
