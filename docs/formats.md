# Document adapters and limits

The source layouts were inspected before implementation. This is a template-based extractor, not a general PDF reader.

| Source | Supported structure | Important behavior |
|---|---|---|
| Form XIII | 16 physical columns including merged/blank cells | Code, name, designation and employment dates; overlapping date text is retained for review |
| Form XVI | Daily columns, 3 or 5 identity columns, separate annotation row | 28/29/30/31 days validated against the period; P/A/L/WO/NA and P/2 supported; numeric annotations preserved |
| Form XVII | 28 or 29 physical columns with three header rows | Column meaning and position checked; original decimal precision retained |
| Form XIX | Five- or six-column payslip tables; multiple slips and net-payment continuation | Repeated metadata and blank/boilerplate pages handled; missing net payment rejected |
| Form C | Nine-column bonus table | Code-less names require reviewed matching; synthetic bracketed codes are explicit identifiers |
| Form J | Thirteen-column leave table | NIL leave placeholders are preserved; leave payments are not inferred from a placeholder |
| Form XXIII | Fourteen-column overtime table | NIL/NA supported; transaction columns exercised with synthetic data |
| Form XXI | Twelve-column fines table | NIL/NA supported; nonempty form requires the observed amount/date columns |
| Form XXII | Eleven-column advances table | NIL/NA supported; unambiguous `YYYY-MM-DD amount` transaction field or structured CSV |
| Form XX | Fourteen-column damage/loss table | NIL/NA supported; transaction amount/date fields preserved |

Nonempty fines, damage and advance variations from a future accounting export need a representative sample if the layout changes; the extractor rejects ambiguous combined fields instead of guessing.

## Workbook and CSV

The original extraction-workbook sheet names are supported: Employees, Wages, Attendance_Daily, Attendance_Totals, Payslips, Bonus, Leave and Register_Status. Reconciliation, Readme, Source_Index and Muster_Wide are descriptive/derived sheets and are not loaded twice. Formula cells in input sheets are rejected because an uncalculated formula is not a reliable source value. The generated `Form_*` worksheets retain the form-table layout and are also supported.

CSV columns follow the same workbook labels or the canonical field names in `facility/extract.py`. Each data row carries `Provenance`, `Month` and `Site ID`. Automatic CSV detection uses the standard filenames; renamed CSVs need an explicit document type. Multi-site monthly files must be split by site before upload. This restriction prevents a user-selected site from silently relabeling other sites.

Each PDF must carry one reporting period. Pages containing a different reporting period are rejected. Text-based extraction is used directly. Scanned documents, encrypted/unreadable PDFs, missing tables, unknown worksheets and unrecognized structural changes are rejected. OCR is not included. File and page limits are 25 MB and 150 pages.

## Meaning and precision

Printed strings remain in the immutable source archive; standardized decimal fields retain up to six fractional digits. Monetary columns use PostgreSQL NUMERIC(18,6) and Parquet DECIMAL(18,6). Blank optional amount cells remain null in storage. Checks treat a blank optional deduction as no printed amount, with this assumption documented here. Required payroll totals cannot be blank.

Attendance totals above the number of calendar days are allowed. No statutory rates, overtime entitlement or legal interpretation are inferred. Demo formulas are separately documented in provenance_privacy.md.

## Synthetic forms

The synthetic PDFs and Excel sheets use the observed column groups and form layouts, with fictional workers, explicit demonstration labels and blank personal/signature fields. Wide PDFs use landscape A3 to keep the columns readable; payslips use A4. These are layout-compatible examples, not official statutory forms. They do not reproduce genuine signatures, client addresses or endorsements.

Numeric data is reproducible with seed 731921. PDF/workbook metadata may use the actual creation time; no software or verification timestamps are backdated.
