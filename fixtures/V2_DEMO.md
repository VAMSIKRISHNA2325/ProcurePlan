# Portable V2 demo fixture

This is the minimal CSV/manifest input required by `scripts/import_v2_demo.py`.
It is included so a clean clone can create the working V2 accounts, directory,
equipment catalog, BOM rules and supplier offers without the private source package.
The owner requested publishing the files needed to run the platform on another laptop.

The 19 canonical CSV tables and manifest preserve their supplied bytes, hashes and IDs.
The importer validates the sample/expected tables but does not create transactional
sample projects. Workbooks, source reference documents, runtime archives, local
environment secrets and database backups are not part of this fixture.

All data, account credentials, offers and expected calculations are simulated academic
examples. `python scripts/dev.py start` imports this directory inside the API container
and applies the existing idempotent Punjab demo location update. Repeating startup
preserves existing accounts, passwords and projects.
