# PharmAgent V6 development plan

The V6 deliverable uses the existing FastAPI, SQLite and Jinja application on the `v6-system-redesign` branch. The verified starting commit was `9f022ca8ce542f7a96078d23df9637812b81f804`. Work and evidence are recorded in [V6 progress](v6-progress.md).

| Phase | Exit criteria |
| --- | --- |
| 3. Testing | Green isolated suite on a fresh disposable store. Report independent live model checks and any exclusions. |
| 4. Database | Verify fresh startup, copied legacy upgrade, safe rollback, concurrency and backup integrity. |
| 5. Backend | Exercise shared cart, prescription and payment paths. Verify authorization, session invalidation and recovery. |
| 6. Frontend | Exercise three roles and customer workflows against the running Jinja application on mobile and desktop. |
| 7. Agent workflows | Verify authoritative cart actions, medicine ambiguity, confirmation, language handling and model outage. |
| 8. Deployment | Verify the existing EC2 staging host, systemd health, version, private access and tested rollback. |
| 9. Verification | Review actual evidence for each workflow, record external integration results and identify open readiness gates. |

Run isolated checks with synthetic inventory, credentials and customer records. Use Razorpay test mode for any provider-backed demonstration. Keep staging on AWS private and preserve the original project directory and historical databases.
