import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, and_, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.crm_models import Booking, Payment, User, Service, CustomFieldDefinition
from app.core.config import settings


ALLOWED_TRANSITIONS = {
    "PENDING": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"IN_PROGRESS", "CANCELLED", "RESCHEDULING", "NO_SHOW"},
    "RESCHEDULING": {"CONFIRMED", "CANCELLED"},
    "IN_PROGRESS": {"COMPLETED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
    "NO_SHOW": set(),
}


class BookingDispatchService:
    """
    Implements formal invariants from LR5 (State Machine), LR6 (Sequence Diagrams),
    LR7 (Z/VDM-SL specification), and LR8 (Alloy verification).
    """

    @staticmethod
    async def find_available_staff(
        db: AsyncSession, tenant_id: str, start_time: datetime, end_time: datetime
    ) -> User | None:
        staff_stmt = select(User).where(
            User.tenant_id == tenant_id, User.role == "STAFF", User.is_available == True
        )
        specialists = (await db.execute(staff_stmt)).scalars().all()

        for sp in specialists:
            overlap_stmt = select(Booking).where(
                Booking.tenant_id == tenant_id,
                Booking.staff_id == sp.id,
                Booking.status.in_(["PENDING", "CONFIRMED", "IN_PROGRESS"]),
                and_(Booking.start_time < end_time, Booking.end_time > start_time),
            )
            conflict = (await db.execute(overlap_stmt)).scalar_one_or_none()
            if not conflict:
                return sp
        return None

    @classmethod
    async def create_booking(
        cls,
        db: AsyncSession,
        tenant_id: str,
        client_id: str,
        service_id: str,
        start_time: datetime,
        staff_id: str | None = None,
        custom_attributes: dict | None = None,
        provider: str = "LIQPAY",
    ) -> tuple[Booking, Payment]:
        custom_attributes = custom_attributes or {}
        srv = (await db.execute(select(Service).where(Service.id == service_id, Service.tenant_id == tenant_id))).scalar_one()
        end_time = start_time + timedelta(minutes=srv.duration_minutes)

        if not staff_id:
            specialist = await cls.find_available_staff(db, tenant_id, start_time, end_time)
            if not specialist:
                raise ValueError("Немає вільних майстрів на обраний часовий слот")
            staff_id = specialist.id

        cf_stmt = select(CustomFieldDefinition).where(CustomFieldDefinition.tenant_id == tenant_id)
        cf_defs = (await db.execute(cf_stmt)).scalars().all()
        for cf in cf_defs:
            if cf.is_required and cf.field_key not in custom_attributes:
                raise ValueError(f"Обов'язкове поле '{cf.label}' ({cf.field_key}) не заповнено")

        booking = Booking(
            tenant_id=tenant_id,
            client_id=client_id,
            staff_id=staff_id,
            service_id=service_id,
            start_time=start_time,
            end_time=end_time,
            status="PENDING",
            total_price=srv.base_price,
            custom_attributes=custom_attributes,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
        db.add(booking)
        await db.flush()

        for cf in cf_defs:
            if (
                cf.storage_tier in ("INDEXED_COLUMN", "MIGRATING_TO_COL")
                and cf.physical_column_name
                and cf.field_key in custom_attributes
            ):
                await db.execute(
                    text(f"UPDATE bookings SET {cf.physical_column_name} = :val WHERE id = :bid"),
                    {"val": custom_attributes[cf.field_key], "bid": str(booking.id)},
                )

        payment = PaymentGatewayService.create_invoice(tenant_id, booking.id, float(srv.base_price), provider)
        db.add(payment)
        await db.commit()
        await db.refresh(booking)
        await db.refresh(payment)
        return booking, payment

    @staticmethod
    async def transition_booking(
        db: AsyncSession, tenant_id: str, booking_id: str, target_status: str
    ) -> Booking:
        stmt = select(Booking).where(Booking.id == booking_id, Booking.tenant_id == tenant_id)
        booking = (await db.execute(stmt)).scalar_one_or_none()
        if not booking:
            raise ValueError("Бронювання не знайдено")

        if target_status not in ALLOWED_TRANSITIONS.get(booking.status, set()):
            raise ValueError(f"Недозволений перехід стану: {booking.status} -> {target_status}")

        booking.status = target_status
        booking.updated_at = datetime.now(timezone.utc)

        client = (await db.execute(select(User).where(User.id == booking.client_id))).scalar_one()
        if target_status == "COMPLETED":
            client.total_visits += 1
        elif target_status == "NO_SHOW":
            client.total_visits += 1
            client.no_show_count += 1
        elif target_status == "CANCELLED":
            pay = (await db.execute(select(Payment).where(Payment.booking_id == booking.id))).scalar_one_or_none()
            if pay and pay.status == "PAID":
                pay.status = "REFUNDED"

        await db.commit()
        await db.refresh(booking)
        return booking


class PaymentGatewayService:
    """Sandbox integration for LiqPay and WayForPay (Strategy pattern, C3 in LR9)."""

    @staticmethod
    def create_invoice(tenant_id: str, booking_id: str, amount: float, provider: str = "LIQPAY") -> Payment:
        tx_id = f"{provider.lower()}_{uuid.uuid4().hex[:12]}"
        if provider == "LIQPAY":
            payload = {
                "public_key": settings.LIQPAY_PUBLIC_KEY,
                "version": "3",
                "action": "pay",
                "amount": amount,
                "currency": "UAH",
                "description": f"Оплата бронювання #{str(booking_id)[:8]}",
                "order_id": str(booking_id),
            }
            data_b64 = base64.b64encode(json.dumps(payload).encode()).decode()
            sign_str = settings.LIQPAY_PRIVATE_KEY + data_b64 + settings.LIQPAY_PRIVATE_KEY
            signature = base64.b64encode(hashlib.sha1(sign_str.encode()).digest()).decode()
            checkout_url = f"https://www.liqpay.ua/api/3/checkout?data={data_b64}&signature={signature}"
        else:
            msg = f"{settings.WAYFORPAY_MERCHANT};crm.local;{booking_id};1700000000;{amount};UAH".encode()
            sig = hmac.new(settings.WAYFORPAY_SECRET.encode(), msg, hashlib.md5).hexdigest()
            checkout_url = f"https://secure.wayforpay.com/pay?orderReference={booking_id}&merchantSignature={sig}"

        return Payment(
            tenant_id=tenant_id,
            booking_id=booking_id,
            provider=provider,
            external_transaction_id=tx_id,
            amount=amount,
            currency="UAH",
            status="CREATED",
            checkout_url=checkout_url,
        )

    @staticmethod
    async def process_webhook(db: AsyncSession, booking_id: str, success: bool = True) -> dict:
        pay = (await db.execute(select(Payment).where(Payment.booking_id == booking_id))).scalar_one_or_none()
        booking = (await db.execute(select(Booking).where(Booking.id == booking_id))).scalar_one_or_none()
        if not pay or not booking:
            raise ValueError("Платіж або бронювання не знайдено")

        if success:
            pay.status = "PAID"
            pay.paid_at = datetime.now(timezone.utc)
            booking.status = "CONFIRMED"
        else:
            pay.status = "FAILED"
            booking.status = "CANCELLED"

        await db.commit()
        return {"booking_id": str(booking_id), "payment_status": pay.status, "booking_status": booking.status}
