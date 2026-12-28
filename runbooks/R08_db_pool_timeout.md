# R08: Database Pool Timeout
version: v1
class: db_pool_timeout
runbook_id: R08

## 1. Symptoms & Scope
Requests fail with error_code POOL_TIMEOUT when application workers cannot acquire a database connection within the pool wait deadline.

## 2. Immediate Checks
Compare active connection pool usage with wait times, configured max pool size, and long-running or blocked queries during the incident window.

## 3. Deeper Investigation
Inspect lock contention, unclosed transactions, connection leaks, and slow-query logs. Verify pool sizing against worker concurrency and database max_connections limits.
