# R04: Request Timeout
version: v1
class: request_timeout
runbook_id: R04

## 1. Symptoms & Scope
Requests fail with error_code TIMEOUT when no complete response arrives before the client's configured deadline expires.

## 2. Immediate Checks
Compare the observed request latency against the configured client timeout deadline. Determine whether timeouts are sudden (stalled sockets/network loss) or gradual (rising latency approaching the cutoff).

## 3. Deeper Investigation
Inspect downstream dependency logs, queue wait times, and network path latency. Check whether timeout retries overlap with still-running server work and consider aligning deadlines across service hops.
