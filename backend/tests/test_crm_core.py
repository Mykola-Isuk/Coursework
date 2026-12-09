import uuid
import pytest
from app.services.booking_payment_service import ALLOWED_TRANSITIONS, PaymentGatewayService
from app.services.report_builder import DynamicReportBuilder
from ml.revenue_forecaster import SyntheticCRMDataGenerator, HybridRevenueForecaster


def test_state_machine_transitions_lr5():
    assert "CONFIRMED" in ALLOWED_TRANSITIONS["PENDING"]
    assert "IN_PROGRESS" not in ALLOWED_TRANSITIONS["PENDING"]
    assert "CANCELLED" not in ALLOWED_TRANSITIONS["IN_PROGRESS"]
    assert len(ALLOWED_TRANSITIONS["COMPLETED"]) == 0


def test_sql_injection_guard_in_report_builder():
    with pytest.raises(ValueError):
        DynamicReportBuilder._validate_identifier("car_brand; DROP TABLE bookings;--")


def test_payment_invoice_generation():
    inv = PaymentGatewayService.create_invoice(uuid.uuid4(), uuid.uuid4(), 850.0, "LIQPAY")
    assert inv.status == "CREATED"
    assert "liqpay.ua" in inv.checkout_url


def test_hybrid_forecast_beats_baselines_mape():
    hist, fut = SyntheticCRMDataGenerator.generate_history_and_calendar(days_history=240, forecast_horizon=14, no_show_rate=0.08)
    res = HybridRevenueForecaster.forecast_and_evaluate(hist, fut, expected_no_show_rate=0.08)
    m = res["metrics_mape_percent"]
    assert m["hybrid_calendar_ml_mape"] < m["pure_time_series_gbr_mape"]
    assert m["hybrid_calendar_ml_mape"] < m["naive_last_week_mape"]
