import json
from revenue_forecaster import SyntheticCRMDataGenerator, HybridRevenueForecaster


def run_forecast_experiment():
    results = []
    for scenario_name, noshow in [("Без передоплати (неявки 18%)", 0.18), ("З онлайн-оплатою LiqPay (неявки 6%)", 0.06)]:
        hist_df, fut_df = SyntheticCRMDataGenerator.generate_history_and_calendar(
            days_history=365,
            forecast_horizon=14,
            base_daily_bookings=16.0,
            avg_ticket=900.0,
            no_show_rate=noshow,
            seed=2026,
        )
        res = HybridRevenueForecaster.forecast_and_evaluate(hist_df, fut_df, expected_no_show_rate=noshow)
        results.append({
            "scenario": scenario_name,
            "mape": res["metrics_mape_percent"],
            "total_forecast_uah": res["total_forecasted_revenue"],
            "confirmed_part_uah": res["confirmed_component_total"],
            "ml_walkin_part_uah": res["ml_unbooked_component_total"],
        })
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_forecast_experiment()
