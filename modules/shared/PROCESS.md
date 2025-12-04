# PROCESS

## 2025-12-04
- Added S3 blob store pagination-aware retention listing so retention policies apply beyond first 1,000 objects.
- Added unit coverage to ensure paginated listings feed retention logic.
- Tests: `PYTHONPATH=. uv run pytest modules/shared/tests/unit/test_s3_blob_store_pagination.py -q`.
