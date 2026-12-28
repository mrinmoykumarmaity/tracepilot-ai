# R05: DNS Name Error (NXDOMAIN)
version: v1
class: dns_name_error
runbook_id: R05

## 1. Symptoms & Scope
Requests fail with error_code DNS_NXDOMAIN when the resolver reports the configured hostname does not exist.

## 2. Immediate Checks
Confirm the configured hostname spelling and inspect DNS resolver responses for the affected UTC window. Check whether recent configuration changes, environment variable updates, or service renames introduced an invalid domain.

## 3. Deeper Investigation
Verify DNS record propagation, search-domain configuration, and resolver cache TTLs. Compare resolution results across containers or hosts experiencing the error versus healthy hosts.
