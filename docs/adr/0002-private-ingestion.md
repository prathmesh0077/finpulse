# ADR 0002 · Private ingestion and PostgreSQL cache

**Accepted · 2026-12-13**

Cache permitted Finnhub data privately using the existing database. Limit the stored payload to a headline, outbound URL, source, publication and ingestion timestamps, identifiers, company links and model outputs. Match provider ID, canonical URL or normalized headline and UTC publication day. Enforce uniqueness in PostgreSQL. Throttle upstream requests and persist rate-limit cooldowns. Use an explicit refresh action so browsing remains predictable.

The tradeoffs are missed rewrites and occasional same-day false matches. Fuzzy matching can be added if measured duplicate rates justify it. Apply configured expiry and purge provider data and dependent predictions on termination. Ship fictional fixtures with the code.
