-- PostgreSQL 16 Schema for Multi-Tenant Adaptive CRM
-- Matches UML Class Diagram (LR2), State Machine (LR5), Alloy Constraints (LR8) & C4 Architecture (LR9)

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TYPE user_role AS ENUM ('CLIENT', 'STAFF', 'TENANT_OWNER', 'PLATFORM_ADMIN');
CREATE TYPE booking_status AS ENUM ('PENDING', 'CONFIRMED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'NO_SHOW', 'RESCHEDULING');
CREATE TYPE storage_tier AS ENUM ('JSONB', 'MIGRATING_TO_COL', 'INDEXED_COLUMN', 'COOLING_TO_JSONB');
CREATE TYPE field_data_type AS ENUM ('STRING', 'NUMBER', 'BOOLEAN', 'DATE', 'ENUM');
CREATE TYPE payment_provider AS ENUM ('LIQPAY', 'WAYFORPAY', 'STRIPE');
CREATE TYPE payment_status AS ENUM ('CREATED', 'PAID', 'FAILED', 'REFUNDED');

CREATE TABLE tenants (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    slug VARCHAR(100) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    business_type VARCHAR(100) NOT NULL,
    max_physical_columns INT NOT NULL DEFAULT 15,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    role user_role NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL,
    phone VARCHAR(50),
    password_hash VARCHAR(255) NOT NULL,
    no_show_count INT NOT NULL DEFAULT 0,
    total_visits INT NOT NULL DEFAULT 0,
    specialization VARCHAR(255),
    is_available BOOLEAN NOT NULL DEFAULT TRUE,
    work_start_hour INT DEFAULT 9,
    work_end_hour INT DEFAULT 18,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, email)
);

CREATE INDEX idx_users_tenant_role ON users(tenant_id, role);

CREATE TABLE services (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    duration_minutes INT NOT NULL CHECK (duration_minutes > 0 AND duration_minutes <= 240),
    base_price NUMERIC(10, 2) NOT NULL CHECK (base_price >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_services_tenant ON services(tenant_id);

CREATE TABLE custom_field_definitions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    field_key VARCHAR(64) NOT NULL,
    label VARCHAR(255) NOT NULL,
    data_type field_data_type NOT NULL DEFAULT 'STRING',
    is_required BOOLEAN NOT NULL DEFAULT FALSE,
    validation_regex VARCHAR(255),
    enum_options JSONB,
    storage_tier storage_tier NOT NULL DEFAULT 'JSONB',
    physical_column_name VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, field_key)
);

CREATE INDEX idx_cfd_tenant ON custom_field_definitions(tenant_id);

CREATE TABLE field_usage_metrics (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    field_definition_id UUID UNIQUE NOT NULL REFERENCES custom_field_definitions(id) ON DELETE CASCADE,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    filter_count_24h INT NOT NULL DEFAULT 0,
    sort_count_24h INT NOT NULL DEFAULT 0,
    group_count_24h INT NOT NULL DEFAULT 0,
    total_reads_24h INT NOT NULL DEFAULT 0,
    avg_query_ms NUMERIC(8, 2) NOT NULL DEFAULT 0.0,
    last_accessed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_migrated_at TIMESTAMPTZ
);

CREATE INDEX idx_fum_tenant_reads ON field_usage_metrics(tenant_id, total_reads_24h DESC);

CREATE TABLE bookings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    client_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    staff_id UUID REFERENCES users(id) ON DELETE SET NULL,
    service_id UUID NOT NULL REFERENCES services(id) ON DELETE RESTRICT,
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ NOT NULL,
    status booking_status NOT NULL DEFAULT 'PENDING',
    total_price NUMERIC(10, 2) NOT NULL,
    custom_attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    notes TEXT,
    expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_booking_time CHECK (end_time > start_time)
);

CREATE INDEX idx_bookings_tenant_start ON bookings(tenant_id, start_time);
CREATE INDEX idx_bookings_tenant_status ON bookings(tenant_id, status);
CREATE INDEX idx_bookings_staff_time ON bookings(staff_id, start_time, end_time);
CREATE INDEX idx_bookings_custom_gin ON bookings USING GIN (custom_attributes);

CREATE TABLE payments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    booking_id UUID UNIQUE NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    provider payment_provider NOT NULL DEFAULT 'LIQPAY',
    external_transaction_id VARCHAR(255),
    amount NUMERIC(10, 2) NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'UAH',
    status payment_status NOT NULL DEFAULT 'CREATED',
    checkout_url TEXT,
    paid_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE schema_migration_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    field_definition_id UUID NOT NULL REFERENCES custom_field_definitions(id) ON DELETE CASCADE,
    direction VARCHAR(30) NOT NULL,
    physical_column_name VARCHAR(100) NOT NULL,
    rows_backfilled INT NOT NULL DEFAULT 0,
    duration_ms NUMERIC(10, 2) NOT NULL,
    before_avg_query_ms NUMERIC(8, 2),
    after_avg_query_ms NUMERIC(8, 2),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE audit_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    entity_type VARCHAR(50) NOT NULL,
    entity_id UUID NOT NULL,
    action VARCHAR(50) NOT NULL,
    actor_id UUID,
    details JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
