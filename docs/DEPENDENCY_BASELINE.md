# Dependency baseline â€” 14 October 2026

Versions verified against official documentation and the actual package registries during bootstrap, then pinned. The Python environment uses 3.13.14 for the OR-Tools wheel compatibility baseline; the host's Python 3.14.3 remains untouched. Node 24 is an active LTS line and exceeds Next.js's minimum 20.9. TypeScript 5.9.3 is a supported stable baseline (minimum 5.1). Registry newest versions are not an instruction to replace a compatible stable dependency.

| Component | Selected |
| --- | --- |
| Python | 3.13.14 |
| Node | Host 24.13.1; container 24.21.0 |
| Next.js / React | 16.4.0 / 19.3.0 |
| TypeScript | 5.9.3 |
| FastAPI / Uvicorn | 0.143.0 / 0.54.0 |
| SQLAlchemy / Alembic | 2.0.52 / 1.20.0 |
| PostgreSQL | 17.11 (supported branch, current security patch at inspection) |
| psycopg | 3.3.6 |
| NumPy / OR-Tools | 2.5.4 / 9.15.6755 |
| Argon2 | argon2-cffi 25.1.0 |

Sources read: [Next.js installation and compatibility](https://nextjs.org/docs/app/getting-started/installation), [FastAPI release notes](https://fastapi.tiangolo.com/release-notes/), [SQLAlchemy stable release notes](https://docs.sqlalchemy.org/en/20/changelog/changelog_20.html), [PostgreSQL version policy](https://www.postgresql.org/support/versioning/), [PostgreSQL security patches](https://www.postgresql.org/support/security/), [Python releases](https://www.python.org/downloads/), [Node release support](https://nodejs.org/en/about/previous-releases), [OR-Tools Python installation](https://developers.google.com/optimization/install/python).

Bootstrap checked PyPI metadata with urllib and npm view. Exact transitive dependencies are uv.lock, requirements.lock (hashed runtime export), and apps/web/package-lock.json. BUILD_MANIFEST.json records actual runtime observations and container digests after image inspection. Compatibility additionally requires successful imports, migrations, tests and builds; those are recorded separately, never inferred from a version list.

PostgreSQL initially attempted 18.6, then selected the already cached supported 17.11 image to avoid a needless download. It is pinned to its observed repository digest. No database existed before this bootstrap, so this decision caused no data migration.

Security reconciliation: production audit found multipart parser advisories in the initially selected0.0.22. Upgraded to0.0.32, the maintainer release verified at https://pypi.org/project/python-multipart/ . Audit evidence retains the initial finding and final result; upload regressions are rerun.
