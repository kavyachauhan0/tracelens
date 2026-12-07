# Bounded workflow reliability evaluation

Offline checks with actual CSV calculations and injected quota failures. No real API calls.

| Schema | Mode | Mean matches independent Python calculation | Provider attempts |
|---|---|---|---|
| ecommerce_orders | local | True | 0 |
| ecommerce_orders | quota_exhausted | True | 1 |
| support_tickets | local | True | 0 |
| support_tickets | quota_exhausted | True | 1 |
| student_grades | local | True | 0 |
| student_grades | quota_exhausted | True | 1 |
| subscription_churn | local | True | 0 |
| subscription_churn | quota_exhausted | True | 1 |
| website_traffic | local | True | 0 |
| website_traffic | quota_exhausted | True | 1 |

This measures arithmetic correctness and graceful quota failure on five bundled schemas. It does not measure general reasoning accuracy, causal identification, or hosting uptime.
