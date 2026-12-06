"""
Generates sample_data/*.csv — five datasets from unrelated domains, on
purpose, to show the profiling layer is dataset-agnostic: different column
naming conventions, and one (website_traffic) with deliberately messy
"Title Case With Spaces" headers.

Deterministic (fixed seed). Re-run with: python scripts/generate_sample_data.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

RNG = np.random.default_rng(seed=42)
OUT_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def ecommerce_orders(n: int = 600) -> pd.DataFrame:
    categories = ["Electronics", "Home & Kitchen", "Apparel", "Books", "Sports", "Beauty"]
    category_price_range = {
        "Electronics": (40, 900), "Home & Kitchen": (15, 250), "Apparel": (10, 150),
        "Books": (8, 45), "Sports": (12, 300), "Beauty": (6, 90),
    }
    regions = ["North", "South", "East", "West", "Central"]
    region_weights = [0.28, 0.22, 0.2, 0.18, 0.12]
    payment_methods = ["Credit Card", "PayPal", "Debit Card", "Gift Card"]

    dates = pd.date_range("2025-01-01", "2025-09-30", freq="D")
    order_dates = RNG.choice(dates, size=n)
    category = RNG.choice(categories, size=n, p=[0.24, 0.18, 0.22, 0.12, 0.14, 0.10])
    unit_price = np.array([RNG.uniform(*category_price_range[c]) for c in category]).round(2)
    quantity = RNG.integers(1, 6, size=n)
    discount = RNG.choice([0, 0, 0, 0.1, 0.2], size=n)  # mostly no discount
    total_amount = (unit_price * quantity * (1 - discount)).round(2)

    df = pd.DataFrame({
        "order_id": np.arange(100001, 100001 + n),
        "order_date": pd.to_datetime(order_dates).date,
        "customer_id": RNG.integers(5000, 5200, size=n),  # ~200 repeat customers
        "product_category": category,
        "quantity": quantity,
        "unit_price": unit_price,
        "total_amount": total_amount,
        "region": RNG.choice(regions, size=n, p=region_weights),
        "payment_method": RNG.choice(payment_methods, size=n, p=[0.45, 0.25, 0.22, 0.08]),
        "is_returned": RNG.choice([True, False], size=n, p=[0.08, 0.92]),
    })
    return df.sort_values("order_id").reset_index(drop=True)


def support_tickets(n: int = 500) -> pd.DataFrame:
    agents = [f"Agent {c}" for c in "ABCDEFGHIJKL"]
    priorities = ["Low", "Medium", "High", "Urgent"]
    categories = ["Billing", "Technical", "Account", "Shipping", "General"]
    statuses = ["Open", "In Progress", "Resolved", "Closed"]
    channels = ["Email", "Chat", "Phone", "Social Media"]

    start = pd.Timestamp("2025-02-01")
    created_at = start + pd.to_timedelta(RNG.integers(0, 210 * 24, size=n), unit="h")
    priority = RNG.choice(priorities, size=n, p=[0.35, 0.35, 0.22, 0.08])
    status = RNG.choice(statuses, size=n, p=[0.1, 0.15, 0.35, 0.4])

    # Higher priority tends to resolve faster; open/in-progress tickets have no resolution time yet.
    base_resolution = {"Low": 48, "Medium": 30, "High": 12, "Urgent": 4}
    resolution_time = np.array([
        max(0.5, RNG.normal(base_resolution[p], base_resolution[p] * 0.4)) for p in priority
    ]).round(1)
    resolution_time = np.where(np.isin(status, ["Resolved", "Closed"]), resolution_time, np.nan)
    csat = np.where(
        np.isin(status, ["Resolved", "Closed"]),
        RNG.integers(1, 6, size=n),
        np.nan,
    )

    df = pd.DataFrame({
        "ticket_id": np.arange(80001, 80001 + n),
        "created_at": created_at,
        "agent_name": RNG.choice(agents, size=n),
        "priority": priority,
        "category": RNG.choice(categories, size=n, p=[0.22, 0.32, 0.18, 0.16, 0.12]),
        "status": status,
        "resolution_time_hours": resolution_time,
        "customer_satisfaction_score": csat,
        "channel": RNG.choice(channels, size=n, p=[0.4, 0.3, 0.2, 0.1]),
    })
    return df.sort_values("ticket_id").reset_index(drop=True)


def student_grades(n_students: int = 90) -> pd.DataFrame:
    subjects = ["Math", "Science", "English", "History", "Art"]
    teachers = {"Math": ["Mr. Alan", "Ms. Brooks"], "Science": ["Dr. Chen", "Ms. Diaz"],
                "English": ["Mr. Evans"], "History": ["Ms. Foster"], "Art": ["Mr. Grant"]}
    sections = ["A", "B", "C"]

    rows = []
    for student_id in range(1, n_students + 1):
        section = RNG.choice(sections)
        attendance = float(np.clip(RNG.normal(88, 8), 55, 100))
        study_hours = float(np.clip(RNG.normal(6, 2.5), 0.5, 15))
        for subject in subjects:
            base = 60 + 0.25 * study_hours * 4 + 0.15 * (attendance - 60)
            score = float(np.clip(RNG.normal(base, 8), 30, 100))
            grade = "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 70 else "D" if score >= 60 else "F"
            rows.append({
                "student_id": student_id,
                "exam_date": pd.Timestamp("2025-05-01") + pd.Timedelta(days=int(RNG.integers(0, 21))),
                "subject": subject,
                "score": round(score, 1),
                "grade_letter": grade,
                "study_hours_per_week": round(study_hours, 1),
                "attendance_percentage": round(attendance, 1),
                "teacher": RNG.choice(teachers[subject]),
                "class_section": section,
            })
    df = pd.DataFrame(rows)
    df["exam_date"] = df["exam_date"].dt.date
    return df


def subscription_churn(n: int = 700) -> pd.DataFrame:
    plans = ["Basic", "Pro", "Enterprise"]
    countries = ["USA", "UK", "Germany", "India", "Brazil", "Canada", "Australia", "France", "Japan", "Mexico"]
    country_churn_bias = {  # some countries churn more — a plausible thing to "investigate"
        "USA": 0.18, "UK": 0.16, "Germany": 0.12, "India": 0.30, "Brazil": 0.28,
        "Canada": 0.14, "Australia": 0.15, "France": 0.17, "Japan": 0.10, "Mexico": 0.25,
    }

    signup_date = pd.Timestamp("2024-06-01") + pd.to_timedelta(RNG.integers(0, 480, size=n), unit="D")
    country = RNG.choice(countries, size=n)
    churn_prob = np.array([country_churn_bias[c] for c in country])
    support_tickets_count = RNG.poisson(1.2, size=n)
    churn_prob = np.clip(churn_prob + support_tickets_count * 0.03, 0, 0.9)
    is_churned = RNG.uniform(size=n) < churn_prob

    cancel_offsets = RNG.integers(10, 300, size=n)
    cancellation_date = [
        (signup_date[i] + pd.Timedelta(days=int(cancel_offsets[i]))) if is_churned[i] else pd.NaT
        for i in range(n)
    ]

    plan = RNG.choice(plans, size=n, p=[0.5, 0.35, 0.15])
    plan_revenue = {"Basic": (8, 15), "Pro": (25, 45), "Enterprise": (80, 200)}
    monthly_revenue = np.array([RNG.uniform(*plan_revenue[p]) for p in plan]).round(2)

    df = pd.DataFrame({
        "subscription_id": np.arange(300001, 300001 + n),
        "customer_email": [f"user{i}@example.com" for i in range(n)],  # near-100% unique -> identifier
        "signup_date": signup_date.date,
        "cancellation_date": [d.date() if pd.notna(d) else None for d in cancellation_date],
        "plan_type": plan,
        "monthly_revenue": monthly_revenue,
        "user_country": country,
        "is_churned": is_churned,
        "support_tickets_count": support_tickets_count,
        "login_frequency_per_week": np.clip(RNG.normal(4, 2, size=n), 0, 14).round(1),
    })
    return df


def website_traffic(n_days: int = 365) -> pd.DataFrame:
    """Deliberately messy 'Title Case With Spaces' headers — proves the
    quoting layer in ingestion.py/profiling.py handles column names a strict
    hardcoded-name approach would choke on."""
    dates = pd.date_range("2025-01-01", periods=n_days, freq="D")
    day_of_week = dates.dayofweek  # 0=Mon
    weekend_dip = np.where(day_of_week >= 5, 0.7, 1.0)

    base_visitors = 4000 + np.linspace(0, 1500, n_days)  # slow organic growth
    # a deliberate mid-year dip an investigator could dig into
    dip = np.where((dates >= "2025-07-05") & (dates <= "2025-07-20"), 0.55, 1.0)
    unique_visitors = (base_visitors * weekend_dip * dip * RNG.normal(1, 0.05, n_days)).round().astype(int)
    page_views = (unique_visitors * RNG.uniform(2.2, 3.8, n_days)).round().astype(int)
    bounce_rate = np.clip(RNG.normal(42, 6, n_days) + (100 - dip * 100) * 0.1, 15, 85).round(1)
    avg_session_duration = np.clip(RNG.normal(185, 40, n_days), 30, 420).round(0)
    conversions = np.clip((unique_visitors * RNG.uniform(0.015, 0.04, n_days)).round(), 0, None).astype(int)

    sources = ["Organic Search", "Direct", "Social Media", "Referral", "Paid Ads"]
    devices = ["Desktop", "Mobile", "Tablet"]

    df = pd.DataFrame({
        "Date": dates.date,
        "Page Views": page_views,
        "Unique Visitors": unique_visitors,
        "Bounce Rate": bounce_rate,
        "Avg Session Duration": avg_session_duration,
        "Traffic Source": RNG.choice(sources, size=n_days, p=[0.38, 0.24, 0.18, 0.12, 0.08]),
        "Conversions": conversions,
        "Device Type": RNG.choice(devices, size=n_days, p=[0.45, 0.42, 0.13]),
    })
    return df


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    datasets = {
        "ecommerce_orders.csv": ecommerce_orders(),
        "support_tickets.csv": support_tickets(),
        "student_grades.csv": student_grades(),
        "subscription_churn.csv": subscription_churn(),
        "website_traffic.csv": website_traffic(),
    }
    for filename, df in datasets.items():
        path = OUT_DIR / filename
        df.to_csv(path, index=False)
        print(f"wrote {path}  ({len(df)} rows, {len(df.columns)} cols)")


if __name__ == "__main__":
    main()
