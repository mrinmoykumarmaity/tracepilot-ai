# R06: TCP Connection Refused
version: v1
class: tcp_refused
runbook_id: R06

## 1. Symptoms & Scope
Requests fail with error_code ECONNREFUSED when the destination host actively refuses the TCP connection attempt.

## 2. Immediate Checks
Confirm the target service address, configured port, and whether the destination listener process is running and bound to the expected interface.

## 3. Deeper Investigation
Check process crash-loop logs, recent port reassignments, and local firewall or security-group rules. Verify container networking and health-check readiness before routing traffic.
