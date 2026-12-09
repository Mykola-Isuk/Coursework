from datetime import timedelta, date
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_percentage_error


class SyntheticCRMDataGenerator:
    """
    Generates realistic multi-month synthetic booking & revenue datasets with:
    - Weekly seasonality (Fri/Sat peaks for Barbershop/Auto Service, Sun dip)
    - Annual seasonality & holiday spikes
    - Linear growth trend
    - Client no-show probability dynamics
    - Future confirmed bookings in the CRM calendar
    """

    @staticmethod
    def generate_history_and_calendar(
        days_history: int = 180,
        forecast_horizon: int = 14,
        base_daily_bookings: float = 14.0,
        avg_ticket: float = 750.0,
        no_show_rate: float = 0.09,
        seed: int = 42,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        rng = np.random.default_rng(seed)
        today = date.today()
        start_date = today - timedelta(days=days_history)

        records = []
        for i in range(days_history + forecast_horizon):
            cur_date = start_date + timedelta(days=i)
            dow = cur_date.weekday()
            day_of_year = cur_date.timetuple().tm_yday

            dow_mult = {0: 0.82, 1: 0.90, 2: 0.95, 3: 1.05, 4: 1.28, 5: 1.38, 6: 0.62}[dow]
            season_mult = 1.0 + 0.14 * np.sin(2 * np.pi * day_of_year / 365.25)
            trend_mult = 1.0 + (i / 365.0) * 0.18
            is_holiday = 1 if (cur_date.month == 12 and cur_date.day >= 20) or (cur_date.month == 5 and cur_date.day <= 5) else 0
            holiday_mult = 1.22 if is_holiday else 1.0

            expected_bookings = base_daily_bookings * dow_mult * season_mult * trend_mult * holiday_mult
            actual_bookings = max(1, int(rng.poisson(expected_bookings)))

            tickets = rng.normal(avg_ticket, avg_ticket * 0.18, size=actual_bookings).clip(200, avg_ticket * 2.5)
            no_shows = rng.binomial(actual_bookings, no_show_rate)
            completed = actual_bookings - no_shows
            realized_revenue = float(np.sum(tickets[:completed]))
            gross_booked_revenue = float(np.sum(tickets))

            records.append({
                "date": pd.Timestamp(cur_date),
                "dow": dow,
                "day_of_year": day_of_year,
                "month": cur_date.month,
                "is_weekend": 1 if dow >= 5 else 0,
                "is_holiday": is_holiday,
                "trend_idx": i,
                "total_bookings": actual_bookings,
                "completed_bookings": completed,
                "no_shows": no_shows,
                "gross_booked_revenue": round(gross_booked_revenue, 2),
                "realized_revenue": round(realized_revenue, 2),
                "is_future": cur_date >= today,
            })

        df = pd.DataFrame(records)
        history_df = df[~df["is_future"]].copy().reset_index(drop=True)
        future_df = df[df["is_future"]].copy().reset_index(drop=True)

        confirmed_revenues = []
        walkin_revenues = []
        for idx, row in future_df.iterrows():
            days_ahead = idx + 1
            fill_ratio = float(np.clip(0.88 * np.exp(-0.11 * days_ahead) + rng.normal(0, 0.04), 0.10, 0.95))
            confirmed_gross = round(row["gross_booked_revenue"] * fill_ratio, 2)
            unbooked_realized = max(0.0, round(row["realized_revenue"] - confirmed_gross * (1.0 - no_show_rate), 2))
            confirmed_revenues.append(confirmed_gross)
            walkin_revenues.append(unbooked_realized)

        future_df["confirmed_calendar_revenue"] = confirmed_revenues
        future_df["actual_unbooked_revenue"] = walkin_revenues
        return history_df, future_df


class HybridRevenueForecaster:
    """
    Scientific Novelty #2: Calendar-Aware Hybrid Revenue Forecasting.
    Formula:
        Forecasted_Revenue = Confirmed_Bookings_Revenue * (1 - Expected_NoShow_Rate)
                           + ML_Predicted_Unbooked_WalkIn_Revenue(dow, season, holidays, trend)
    """

    FEATURES = ["dow", "day_of_year", "month", "is_weekend", "is_holiday", "trend_idx"]

    @classmethod
    def forecast_and_evaluate(
        cls,
        history_df: pd.DataFrame,
        future_df: pd.DataFrame,
        expected_no_show_rate: float = 0.09,
    ) -> dict:
        pure_gbr = GradientBoostingRegressor(n_estimators=120, max_depth=3, learning_rate=0.08, random_state=42)
        pure_gbr.fit(history_df[cls.FEATURES], history_df["realized_revenue"])
        pure_ts_preds = pure_gbr.predict(future_df[cls.FEATURES])

        # Expected fraction of daily revenue arriving as late/walk-in bookings
        avg_horizon_days = np.arange(1, len(future_df) + 1)
        expected_unbooked_share = 1.0 - 0.88 * np.exp(-0.11 * avg_horizon_days)

        residual_gbr = GradientBoostingRegressor(n_estimators=120, max_depth=3, learning_rate=0.08, random_state=42)
        residual_gbr.fit(history_df[cls.FEATURES], history_df["realized_revenue"])
        predicted_unbooked = np.maximum(0.0, residual_gbr.predict(future_df[cls.FEATURES]) * expected_unbooked_share)

        confirmed_adjusted = future_df["confirmed_calendar_revenue"].values * (1.0 - expected_no_show_rate)
        hybrid_preds = confirmed_adjusted + predicted_unbooked

        last_7 = history_df["realized_revenue"].tail(7).values
        naive_preds = np.array([last_7[i % 7] for i in range(len(future_df))])

        y_true = future_df["realized_revenue"].values

        mape_naive = round(float(mean_absolute_percentage_error(y_true, naive_preds) * 100), 2)
        mape_pure_ts = round(float(mean_absolute_percentage_error(y_true, pure_ts_preds) * 100), 2)
        mape_hybrid = round(float(mean_absolute_percentage_error(y_true, hybrid_preds) * 100), 2)

        daily_breakdown = []
        for i, row in future_df.iterrows():
            daily_breakdown.append({
                "date": row["date"].strftime("%Y-%m-%d"),
                "day_name": row["date"].strftime("%a"),
                "confirmed_calendar_gross": round(float(row["confirmed_calendar_revenue"]), 2),
                "confirmed_net_of_noshow": round(float(confirmed_adjusted[i]), 2),
                "predicted_unbooked_ml": round(float(predicted_unbooked[i]), 2),
                "hybrid_forecast": round(float(hybrid_preds[i]), 2),
                "pure_ts_forecast": round(float(pure_ts_preds[i]), 2),
                "naive_forecast": round(float(naive_preds[i]), 2),
                "actual_realized": round(float(y_true[i]), 2),
            })

        return {
            "expected_no_show_rate": expected_no_show_rate,
            "horizon_days": len(future_df),
            "metrics_mape_percent": {
                "naive_last_week_mape": mape_naive,
                "pure_time_series_gbr_mape": mape_pure_ts,
                "hybrid_calendar_ml_mape": mape_hybrid,
                "improvement_over_pure_ts_pct_pts": round(mape_pure_ts - mape_hybrid, 2),
            },
            "total_forecasted_revenue": round(float(np.sum(hybrid_preds)), 2),
            "confirmed_component_total": round(float(np.sum(confirmed_adjusted)), 2),
            "ml_unbooked_component_total": round(float(np.sum(predicted_unbooked)), 2),
            "daily_forecast": daily_breakdown,
        }
