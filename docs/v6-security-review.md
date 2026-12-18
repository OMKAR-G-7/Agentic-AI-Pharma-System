# PharmAgent V6 security review

- Customer sessions use revocable, expiring database records. Staff sessions use their existing server-side records and role checks. Customers with pre-V6 browser sessions must sign in again after upgrading.
- A process-local login limit is shared across customer, administrator and pharmacist entry points. Deploy one application worker as configured in staging. A multi-instance deployment would need a shared limiter.
- The isolated test runner drops credential environment variables and blocks Python network calls. Browser checks use synthetic accounts and block external requests.
- Staging sets simulated inventory, disables SMTP and keeps Razorpay limited to test-mode configuration. Readiness reveals a version and coarse status. Worker and recovery details require administrator access.
- Prescription uploads and staged database snapshots contain synthetic records during verification. Keep backups, documents, payment credentials and database files outside Git.

The public deployment gate remains open until the owner approves exposure and verifies the public authentication, HTTPS and operational controls. Review remaining integration evidence in [V6 final verification](v6-final-verification.md).
