import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, Numeric, Boolean, DateTime, ForeignKey, Text, Enum as SAEnum
)
from sqlalchemy import JSON
from sqlalchemy.orm import relationship
from app.db.session import Base


class Tenant(Base):
    __tablename__ = "tenants"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    slug = Column(String(100), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    business_type = Column(String(100), nullable=False)
    max_physical_columns = Column(Integer, nullable=False, default=15)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    users = relationship("User", back_populates="tenant")
    services = relationship("Service", back_populates="tenant")
    custom_fields = relationship("CustomFieldDefinition", back_populates="tenant")


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True)
    role = Column(SAEnum("CLIENT", "STAFF", "TENANT_OWNER", "PLATFORM_ADMIN", name="user_role", create_type=False), nullable=False)
    full_name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    phone = Column(String(50))
    password_hash = Column(String(255), nullable=False)
    no_show_count = Column(Integer, nullable=False, default=0)
    total_visits = Column(Integer, nullable=False, default=0)
    specialization = Column(String(255))
    is_available = Column(Boolean, nullable=False, default=True)
    work_start_hour = Column(Integer, default=9)
    work_end_hour = Column(Integer, default=18)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="users")

    @property
    def no_show_rate(self) -> float:
        if self.total_visits == 0:
            return 0.08
        return round(self.no_show_count / self.total_visits, 4)


class Service(Base):
    __tablename__ = "services"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    duration_minutes = Column(Integer, nullable=False)
    base_price = Column(Numeric(10, 2), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="services")


class CustomFieldDefinition(Base):
    __tablename__ = "custom_field_definitions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    field_key = Column(String(64), nullable=False)
    label = Column(String(255), nullable=False)
    data_type = Column(SAEnum("STRING", "NUMBER", "BOOLEAN", "DATE", "ENUM", name="field_data_type", create_type=False), nullable=False, default="STRING")
    is_required = Column(Boolean, nullable=False, default=False)
    validation_regex = Column(String(255))
    enum_options = Column(JSON)
    storage_tier = Column(
        SAEnum("JSON", "MIGRATING_TO_COL", "INDEXED_COLUMN", "COOLING_TO_JSON", name="storage_tier", create_type=False),
        nullable=False,
        default="JSON"
    )
    physical_column_name = Column(String(100))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="custom_fields")
    metrics = relationship("FieldUsageMetric", back_populates="field_definition", uselist=False)


class FieldUsageMetric(Base):
    __tablename__ = "field_usage_metrics"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    field_definition_id = Column(String(36), ForeignKey("custom_field_definitions.id", ondelete="CASCADE"), unique=True, nullable=False)
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    filter_count_24h = Column(Integer, nullable=False, default=0)
    sort_count_24h = Column(Integer, nullable=False, default=0)
    group_count_24h = Column(Integer, nullable=False, default=0)
    total_reads_24h = Column(Integer, nullable=False, default=0)
    avg_query_ms = Column(Numeric(8, 2), nullable=False, default=0.0)
    last_accessed_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    last_migrated_at = Column(DateTime(timezone=True))

    field_definition = relationship("CustomFieldDefinition", back_populates="metrics")


class Booking(Base):
    __tablename__ = "bookings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    staff_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    service_id = Column(String(36), ForeignKey("services.id", ondelete="RESTRICT"), nullable=False)
    start_time = Column(DateTime(timezone=True), nullable=False)
    end_time = Column(DateTime(timezone=True), nullable=False)
    status = Column(
        SAEnum("PENDING", "CONFIRMED", "IN_PROGRESS", "COMPLETED", "CANCELLED", "NO_SHOW", "RESCHEDULING", name="booking_status", create_type=False),
        nullable=False,
        default="PENDING"
    )
    total_price = Column(Numeric(10, 2), nullable=False)
    custom_attributes = Column(JSON, nullable=False, default=dict)
    notes = Column(Text)
    expires_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow)


class Payment(Base):
    __tablename__ = "payments"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    booking_id = Column(String(36), ForeignKey("bookings.id", ondelete="CASCADE"), unique=True, nullable=False)
    provider = Column(SAEnum("LIQPAY", "WAYFORPAY", "STRIPE", name="payment_provider", create_type=False), nullable=False, default="LIQPAY")
    external_transaction_id = Column(String(255))
    amount = Column(Numeric(10, 2), nullable=False)
    currency = Column(String(10), nullable=False, default="UAH")
    status = Column(SAEnum("CREATED", "PAID", "FAILED", "REFUNDED", name="payment_status", create_type=False), nullable=False, default="CREATED")
    checkout_url = Column(Text)
    paid_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)


class SchemaMigrationLog(Base):
    __tablename__ = "schema_migration_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    field_definition_id = Column(String(36), ForeignKey("custom_field_definitions.id", ondelete="CASCADE"), nullable=False)
    direction = Column(String(30), nullable=False)
    physical_column_name = Column(String(100), nullable=False)
    rows_backfilled = Column(Integer, nullable=False, default=0)
    duration_ms = Column(Numeric(10, 2), nullable=False)
    before_avg_query_ms = Column(Numeric(8, 2))
    after_avg_query_ms = Column(Numeric(8, 2))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
