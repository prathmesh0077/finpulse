# ADR 0004 · Exchange-session analytics

**Accepted · 2026-12-13**

Use an exchange calendar and adjusted closing prices. Assign news after the close to the next exchange session, including holidays and shortened sessions. Compare aligned contemporaneous and next-session returns. Prefer permitted CSVs and offer yfinance as an authorized opt-in.

Calendar-date grouping is suitable for dashboard exploration. It can mix information available before and after the close in a return analysis. Exchange alignment reduces this timing error. Both correlations remain observational and are sensitive to coverage and sample size.
