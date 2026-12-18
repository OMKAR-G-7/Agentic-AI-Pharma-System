# PharmAgent V6 progress

## Starting point

- GitHub branch `v6-system-redesign` and the existing AWS test checkout both resolved to `9f022ca8ce542f7a96078d23df9637812b81f804`.
- GitHub Actions run `50250364309` and the AWS regression log each recorded 56 passing modules and six failures.
- AWS SSM inspection verified Ubuntu 24.04, Python 3.14.11, UV 0.14.0, 165 installed distributions, Git, invoice fonts and the requested workspace paths. The original project directory was present. SSM command `e572ef57-36ac-479d-b2f9-4b7b6bc6ad55`.

| Task | Phase | Priority | Status | Implementation and files | Evidence and open work |
| --- | --- | --- | --- | --- | --- |
| V6-03 | 3 | High | Targeted checks passed | Repair four conversational fixtures, initialize missing schema, repair recovery fixtures and add isolated JSON reports. | Verify full suite and GitHub Actions. |
| V6-04 | 4 | High | Targeted checks passed | Central versioned, transactional SQLite startup in `app/database` and `app/migrations`. | Five migration tests passed locally. Verify startup with a seeded database and staging snapshot. |
| V6-05 | 5 | High | In verification | Add database-backed customer session expiry and revocation, login limits and shared money calculations. | Verify payment integration, concurrency and all session callers. |
| V6-06 | 6 | High | In verification | Existing Jinja views and scripts, catalogue filters and live browser checks. | Record desktop and mobile evidence. |
| V6-07 | 7 | High | In verification | Resolve medicine ambiguity and follow-ups through the same cart and checkout services. | Run structured Ollama and offline workflow checks independently. |
| V6-08 | 8 | High | In progress | Existing EC2 host, staged release tooling, health, private ports and CI hook. | Apply through SSM and verify rollback, then verify any configured automated trigger. |
| V6-09 | 9 | High | Pending | Cross-check readiness against the complete final verification matrix. | Record actual results, commit hashes and external prerequisites. |
