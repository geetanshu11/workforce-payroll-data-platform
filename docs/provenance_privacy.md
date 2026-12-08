# Data and privacy

The included demo uses independently generated fictional records for nine reporting months.

## Synthetic calculation assumptions

These are test assumptions, not company policy or statutory advice:

- Twenty fictional employee identifiers; two fictional clients and sites. Monthly headcount varies with joining and departure dates.
- P = present, A = absent, L = simulated paid leave, NA = outside employment. Extra simulated hours appear only on P days.
- Earned units = P days + L days + extra hours / 8, rounded half-up to two decimals.
- Basic and HRA are prorated using P / 26. Leave amount uses (monthly basic + HRA) / 26 per simulated leave day.
- Bonus = 8.33% of earned basic. PF = 12% of earned basic. ESI = 0.75% of gross + leave + overtime. WF = INR 10. These are illustrative constants.
- Overtime rate = 1.5 × (monthly basic + HRA) / 26 / 8. The hourly rate is rounded to two decimals; each day's payment is rounded and then summed into arrear.
- Gross = earned basic + HRA. Total earnings = gross + bonus + leave + arrear. Net = total earnings minus the printed deductions.
- One advance is simulated; other fines/damage registers are NIL. A separate correction fixture changes one bonus and net amount while the other documents remain unchanged.
- Billing is fictional active headcount × INR 26,000, with simulated partial payments. Employer contributions, taxes, actual contracts and full business profitability are unavailable and are not invented for private reports.

## Separation

Use different Compose project names, databases and record volumes for demo and internal modes. `ops.environment` and the storage marker refuse cross-mode reuse. Demo rejects records without SYNTHETIC provenance; internal rejects synthetic records. Mixed provenance in a workbook/CSV is rejected. Every synthetic PDF page is labeled. Provenance labels are a data-control convention, not cryptographic proof of origin.

Anonymized payroll records can still identify employees and should remain private. Raw PDFs can contain identifiers and signatures even when the warehouse deliberately omits those fields. Keep raw archives and backups private.

## Release controls

`runtime/`, `private/`, upload folders, local environment files, logs and database files are ignored by Git and excluded from container builds. `scripts/package_release.py` packages an explicit project allowlist and checks that demonstration files carry synthetic markers. It never recursively archives the working directory. Real payroll documents and reports must not be committed.

Before any later public commit, inspect `git status` and the actual staged files. Git ignore rules alone cannot stop someone deliberately force-adding a confidential file. Keep real uploads outside the repository and use the release script to create a public package.

## Deployment boundary

This is a local prototype with a review workflow, not a live payroll/payment system. Localhost binding is configured by default. A shared deployment needs authentication, per-user authorization, protected secrets, encrypted transport, backup/restore testing and a confirmed company-policy rule set. There is no payment execution, payroll approval authority or statutory certification.

Audit records use actual execution times.
