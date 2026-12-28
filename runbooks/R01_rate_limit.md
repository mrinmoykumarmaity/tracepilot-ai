# R01: Rate Limiting (HTTP 429)
version: v1
class: rate_limit
runbook_id: R01

## 1. Symptoms & Scope
Requests receive HTTP 429 (Too Many Requests) responses from the upstream API or gateway. Counts in TracePilot reflect unique request attempts including retries, not unique users.

## 2. Immediate Checks & Safe Retry
Check the provider's quota and client request rate across the affected UTC window. For a safe retry of a throttled attempt, respect the Retry-After header delay in seconds (for example, wait the reported 30-second delay before retrying). Avoid immediate tight retry loops that amplify quota exhaustion. The exact quota limit cannot be determined from the application log alone.

## 3. Deeper Investigation
Inspect token/request-per-minute dashboards, client concurrency limits, and burst traffic sources. Confirm whether retries or batch jobs amplified the request rate after the first affected minute. Review exponential backoff with jitter on non-idempotent-safe paths.
