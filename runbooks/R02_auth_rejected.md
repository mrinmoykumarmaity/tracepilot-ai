# R02: Authentication Rejected (HTTP 401)
version: v1
class: auth_rejected
runbook_id: R02

## 1. Symptoms & Scope
Outbound or inbound requests fail with HTTP 401 Unauthorized. TracePilot removes authorization headers, cookies, tokens, and API keys before storage or display.

## 2. Immediate Checks
Confirm which credential or API token the client selected for the affected service and window. Check whether the credential recently expired, was rotated, or lacks the required scope. Never paste or log raw secrets into incident tickets.

## 3. Deeper Investigation
Inspect token-issuer audit logs and secret-manager deployment timestamps. Check for clock skew affecting short-lived JWTs and verify environment configuration across all replicas serving the affected service.
