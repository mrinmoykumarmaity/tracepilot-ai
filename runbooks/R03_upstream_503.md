# R03: Upstream Unavailable (HTTP 503)
version: v1
class: upstream_503
runbook_id: R03

## 1. Symptoms & Scope
Requests fail with HTTP 503 Service Unavailable returned by a named upstream dependency. This indicates the dependency temporarily refused or failed to serve the request.

## 2. Immediate Checks
Check the upstream dependency's status page or corresponding service log covering the same UTC window. Confirm whether a scheduled deployment, maintenance window, or capacity incident overlapped the first affected minute.

## 3. Deeper Investigation
Correlate upstream 503 bursts with dependency health checks, circuit-breaker state transitions, and overload shedding metrics. Verify client retry budgets prevent cascading pressure on the recovering service.
