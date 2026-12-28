# R07: TLS Certificate Error
version: v1
class: tls_cert_error
runbook_id: R07

## 1. Symptoms & Scope
Requests fail with error_code CERT_VERIFY_FAILED during the TLS handshake when the client cannot verify the peer certificate.

## 2. Immediate Checks
Check the target hostname against the certificate SAN/CN entries, inspect certificate validity dates (notBefore/notAfter), and confirm client system clock synchronization.

## 3. Deeper Investigation
Verify the full intermediate certificate chain and confirm the client runtime's CA trust bundle is up to date. Check automated renewal logs for expired or mis-issued certificates.
