# Accounts department guide

## Upload a month

1. Open the local application and choose **Monthly upload**.
2. Enter the month as `YYYY-MM` and choose the correct site.
3. Upload the records together. Text PDFs, Excel and the supplied CSV structure are supported. Use a single representation of each register. Do not upload the PDF, Excel and CSV copies of the same wages together.
4. Leave document type on Automatic for known PDFs, the supported workbook and standard CSV filenames. Choose the type for a renamed CSV.
5. Preview extraction. Open each file to inspect employee identifiers, numbers, page/row references and warnings.
6. If a document does not print a recognizable site, confirm the site only after checking its context. A printed conflicting site or period is rejected.
7. Enter your reviewer identity and a meaningful review note, check the review confirmation, and approve.
8. Watch processing status. Open the dashboard after the batch says **published**.

Rejected files are clearly listed and excluded. Valid files can proceed; missing registers remain visible as incomplete submissions. NIL and NA are recorded as submitted declarations with no transactions. NA does not establish that no activity occurred.

## Employee matching

Employee codes are the preferred key. Documents without codes are retained with an unmatched identity until reviewed; similar names are not automatically joined. If you can confirm an identity against the master, enter a mapping in the approval box:

```json
{"bonus|Name exactly as extracted": "employee-code"}
```

The key uses register type, a `|`, then the exact extracted name. Accepted register types include `bonus`, `attendance`, `attendance_totals`, `leave`, `overtime`, `fines`, `advances` and `damage`. For a code-less muster entry, enter both `attendance|Name` and `attendance_totals|Name`. The destination must exist in the employee master for the batch or its previous monthly version. The mapping and reviewer note stay with that batch. Re-upload the affected source when reviewing an earlier unmatched file; a reviewed mapping causes that file to be reprocessed.

Codes must be stable within an environment. The anonymized workbook and the raw PDFs use different identifier namespaces; do not combine them without an explicitly reviewed crosswalk.

## Understand exceptions

- Attendance and payroll DAYS can differ because the source fields may have different meanings. The application requests review rather than declaring an overpayment.
- Numeric muster annotations are retained separately from P/A counts. In the private environment no overtime meaning is assigned without confirmed policy.
- Printed gross in the inspected wage format is compared with earned BASIC plus HRS+Allow+Leave. Bonus, leave amount and washing/arrear remain separate additional benefits.
- Money tolerance defaults to INR 1.00; day tolerance defaults to 0.01. Tolerances are recorded on each version and can be changed for future processing in the environment settings.
- A missing payslip is different from a payslip amount mismatch. Both appear separately.
- Reconciliation status **reviewed** means someone recorded an explanation. It does not alter payroll or authorize payment.

Use Reconciliation to record a reviewer and explanation. Download CSV or Excel for follow-up. Raw source files and printed values remain unchanged.

## Corrections

A full corrected register replaces that register for the chosen month and site. Earlier versions remain available in payroll history. Other registers are carried forward. Individual payslips replace only the matching employees, preserving other payslips. Duplicate employee rows within a batch must be resolved before processing.

If the month changed after a preview was created, the stale preview cannot publish. Start a fresh preview and review the current version.

## Demonstration sequence

1. Upload all CSVs in `demo/monthly/2022-06/SIM-SITE-01` and approve.
2. Upload July for the same site. June stays available.
3. Re-upload July. The batch should finish as **noop** without adding facts.
4. Upload `demo/scenarios/corrected_june_wages.csv`, select June 2022, SIM-SITE-01 and type `wages`. Review the correction. It increases one simulated bonus and net payment by INR 50 while leaving the old bonus register and payslip unchanged; those differences should be flagged.
5. Upload another site or later month. The generator includes a joining employee, a site transfer, a departure and a salary revision.
6. Try `malformed.csv`. It must be rejected.
7. For a missing-document example, upload only wages into a month/site that has not been processed. Missing registers should be listed.

The PDF/Excel alternatives are under `demo/formats`. The forms workbook includes workforce and payroll registers. Add the corresponding `Client_Billing.csv` separately for simulated client operations.

## Recovery

After an environmental failure, use **Queue safe restart**. Successful stages are retained; interrupted stages can replay. If a task still holds the processing lock, restarting is rejected. Never edit files in the raw archive. For a source correction, create and approve a new batch.

This local application has no login system. Keep it on the configured localhost address. Before sharing it with an accounts team, add authentication, authorization, encrypted transport, role separation and operational backups, then validate the deployment.
