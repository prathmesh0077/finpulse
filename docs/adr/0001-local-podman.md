# ADR 0001 · Local modular monolith and native Podman

**Accepted · 2026-12-13**

The app serves one local user and requires a database and CPU inference. Run Nginx, FastAPI and PostgreSQL in a native rootless Podman pod. Nginx proxies the API and serves the static SPA. Publish a loopback port. Use separate volumes per data mode and a single backend worker to keep one model instance in memory.

Compose is an alternative when a provider is installed. A remote deployment would add hosting, authentication and data licensing requirements. Review the single-worker decision if refresh or benchmark measurements show significant contention.
