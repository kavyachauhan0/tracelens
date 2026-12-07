"""Questions supplied in the user screenshot review; expected answer coverage."""
CASES=[
    dict(id="students_average",dataset="student_grades",question="What is the average score, and which subject has the highest average score?",metric="score",stat="mean",required=["69.42","English","70.43"]),
    dict(id="students_factors",dataset="student_grades",question="How are study hours and attendance associated with scores? Compare the highest and lowest quartile groups and explain the limitations.",metric="score",stat="mean",required=["72.84","66.47","69.38","68.77"]),
    dict(id="teachers",dataset="student_grades",question="Could subject mix account for average score differences between teachers? Compare the observed gap with the benchmark and explain what cannot be concluded.",metric="score",stat="mean",selections={"metric":"score","group":"teacher","control":"subject"},required=["2.68","no subjects in common","reusing each group"]),
    dict(id="region_totals",dataset="ecommerce_orders",question="What is the total total_amount by region? Which region contributes the most?",metric="total_amount",stat="total",required=["334,011.09","North","106,188.36","East","West","South","Central"]),
    dict(id="region_mix",dataset="ecommerce_orders",question="How does average total_amount vary by region, and how does the product-category mix benchmark compare with the observed gap?",metric="total_amount",stat="mean",selections={"metric":"total_amount","group":"region","control":"product_category"},required=["495.58","635.86","140.28","72.75","67.53"]),
    dict(id="missing_tickets",dataset="support_tickets",question="How many tickets have missing resolution_time_hours, and what percentage of all tickets does that represent?",metric="resolution_time_hours",stat="missing_percent",required=["139","27.8%","500"]),
    dict(id="churn",dataset="subscription_churn",question="What percentage of subscriptions have churned?",metric="is_churned",stat="mean",required=["22.71%","159","700"]),
    dict(id="traffic",dataset="website_traffic",question="Which Traffic Source has the highest average Conversions? Does this establish that the source causes more conversions?",metric="Conversions",stat="mean",required=["Paid Ads","125.22","doesn't prove that one causes the other"]),
    dict(id="forecast",dataset="subscription_churn",question="Predict next month's Conversions.",status="unsupported",required=["can't predict future results"]),
]

for case in CASES:
    case["level"]="unsupported" if case.get("status") else "hard" if case.get("selections") or case["id"]=="students_factors" else "easy"
    case["live"]=True
