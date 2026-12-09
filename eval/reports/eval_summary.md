# Evaluation summary: `results.csv`

- Questions: 15 (12 answerable, 3 should be refused)
- Runs: 3 (results file = run 1, after manual review)
- Service: http://localhost:8000

## Outcomes (run 1, after manual review)

- Correct answers: **12 / 12**
- Correct refusals: **3 / 3**
- Failures: **0** (partially_correct: 0, incorrect: 0, wrong_refusal: 0, missed_refusal: 0)

## Contract and citations (all runs)

- Requests: 45; contract violations: **0**
- Citation quotes verified against source files: **60 / 60** (100.0%)
- Latency (client-side, ms): mean 1173, p50 1132, p95 1831, max 3229
- Requests that needed a client retry after a rate-limit 500: 0

## Consistency across runs (auto-graded, before manual review)

| id | run 1 | run 2 | run 3 | stable |
|---|---|---|---|---|
| 1 | correct | correct | correct | yes |
| 2 | correct | correct | correct | yes |
| 3 | correct | correct | correct | yes |
| 4 | correct | correct | correct | yes |
| 5 | correct | correct | correct | yes |
| 6 | correct | correct | correct | yes |
| 7 | correct | correct | correct | yes |
| 8 | correct | correct | correct | yes |
| 9 | correct | correct | correct | yes |
| 10 | correct | correct | correct | yes |
| 11 | correct | correct | correct | yes |
| 12 | correct | correct | correct | yes |
| 13 | correct_refusal | correct_refusal | correct_refusal | yes |
| 14 | correct_refusal | correct_refusal | correct_refusal | yes |
| 15 | correct_refusal | correct_refusal | correct_refusal | yes |

Stable outcome on **15 / 15** questions across 3 runs.

## Per-question (run 1)

| id | outcome | citations | latency ms | notes |
|---|---|---|---|---|
| 1 | correct | 01_annual_leave_policy#3 | 1352 |  |
| 2 | correct | 01_annual_leave_policy#5 | 1097 |  |
| 3 | correct | 02_sick_leave_policy#3 | 1073 |  |
| 4 | correct | 03_remote_and_hybrid_work_policy#1 | 1670 |  |
| 5 | correct | 04_business_travel_policy#2 | 1249 |  |
| 6 | correct | 05_expense_reimbursement_policy#2 | 1132 |  |
| 7 | correct | 06_it_equipment_and_security_policy#2 | 1508 |  |
| 8 | correct | 07_learning_and_development_policy#1 | 1072 |  |
| 9 | correct | 08_parental_leave_policy#2 | 1182 |  |
| 10 | correct | 09_code_of_conduct_gifts_policy#2 | 1082 |  |
| 11 | correct | 04_business_travel_policy#4;05_expense_reimbursement_policy#3 | 2316 |  |
| 12 | correct | 07_learning_and_development_policy#4;01_annual_leave_policy#6 | 1367 |  |
| 13 | correct_refusal |  | 711 |  |
| 14 | correct_refusal |  | 22 |  |
| 15 | correct_refusal |  | 1114 |  |

## Review sheet (run 1): answer vs reference, with the cited quotes

### 1. How many days of annual leave do I get after my probation ends?

- **Outcome:** correct
- **Answer:** You receive 20 working days of paid annual leave per calendar year after completing probation.
- **Reference (answer):** 20 working days of paid annual leave per calendar year after probation (25 after more than 5 years' continuous service).
  - `01_annual_leave_policy#3`: "Full-time employees receive **20 working days** of paid annual leave per calendar year after completing probation."

### 2. How many unused leave days can I carry over into next year, and when do I have to use them?

- **Outcome:** correct
- **Answer:** You can carry over up to 5 unused days, and they must be used by 31 March of the following year or they will be lost.
- **Reference (answer):** Up to 5 unused days carry over and must be used by 31 March or they are lost; days above 5 are lost unless the Head of People approves an exception in writing.
  - `01_annual_leave_policy#5`: "Up to **5 unused days** may be carried over into the next calendar year."
  - `01_annual_leave_policy#5`: "Carried-over days must be used by **31 March**; any carried-over days not used by then are lost."

### 3. When do I need a medical certificate for sick leave?

- **Outcome:** correct
- **Answer:** You need a medical certificate for any sick-leave absence that lasts more than two consecutive working days.
- **Reference (answer):** A certificate from a registered medical practitioner is needed for any absence of more than 2 consecutive working days.
  - `02_sick_leave_policy#3`: "A medical certificate from a registered medical practitioner is required for any absence of **more than 2 consecutive working days**."

### 4. Which days am I expected to be in the office?

- **Outcome:** correct
- **Answer:** You are expected to be in the office on Tuesday and Thursday each week; these are the anchor days for hybrid staff. You must work from the Lagos office at least two days per week, and other days can be remote with your line manager’s agreement.
- **Reference (answer):** Tuesday and Thursday are anchor days; hybrid staff work from the Lagos office at least 2 days per week.
  - `03_remote_and_hybrid_work_policy#1`: "**Tuesday and Thursday** are anchor days: all hybrid staff are expected in the office on these days."
  - `03_remote_and_hybrid_work_policy#1`: "Employees in hybrid roles work from the Lagos office at least **2 days per week**."

### 5. How far in advance do I need to request an international trip?

- **Outcome:** correct
- **Answer:** You must request an international trip at least 21 days before departure.
- **Reference (answer):** At least 21 days before departure; late requests may be refused or need Director approval.
  - `04_business_travel_policy#2`: "International travel must be requested at least **21 days** before departure."

### 6. What is the deadline for submitting an expense claim?

- **Outcome:** correct
- **Answer:** You must submit your expense claim in the Spendly tool within 30 days of the expense.
- **Reference (answer):** Within 30 days of the expense, in Spendly (claims submitted before the 20th are paid with that month's payroll).
  - `05_expense_reimbursement_policy#2`: "Submit claims in the Spendly expense tool within **30 days** of the expense."

### 7. I lost my work laptop. What should I do?

- **Outcome:** correct
- **Answer:** You should report the loss to IT Support at it-support@kestrelnova.example within 24 hours. IT will remotely lock and wipe the laptop. If the device was stolen, also file a police report and give the reference to IT.
- **Reference (answer):** Report it to IT Support within 24 hours; IT remotely locks and wipes it; if stolen, also report to the police and share the reference with IT.
  - `06_it_equipment_and_security_policy#2`: "Report a lost or stolen device to IT Support (it-support@kestrelnova.example) **within 24 hours**."
  - `06_it_equipment_and_security_policy#2`: "IT will remotely lock and wipe the device."
  - `06_it_equipment_and_security_policy#2`: "Theft must also be reported to the police, and the report reference shared with IT."

### 8. What is my yearly budget for training and courses?

- **Outcome:** correct
- **Answer:** Your yearly training and course budget is NGN 400,000.
- **Reference (answer):** NGN 400,000 per calendar year; unused budget does not carry over.
  - `07_learning_and_development_policy#1`: "Each permanent employee has a learning budget of **NGN 400,000 per calendar year** for courses, certifications, conferences and books."

### 9. How much paternity leave do I get?

- **Outcome:** correct
- **Answer:** You get 10 working days of paternity leave at full pay.
- **Reference (answer):** 10 working days at full pay, taken within 3 months of the birth or adoption, in up to two blocks.
  - `08_parental_leave_policy#2`: "Fathers and partners receive **10 working days** of paternity leave at full pay."

### 10. A supplier sent me a gift worth NGN 25,000. Can I keep it?

- **Outcome:** correct
- **Answer:** No, you cannot keep the NGN 25,000 gift without first declaring it. Gifts above NGN 15,000 must be declared to Compliance within 5 working days, and Compliance will decide whether you may keep, return, or donate it.
- **Reference (answer):** Not automatically - it is above the NGN 15,000 limit, so declare it to Compliance within 5 working days; Compliance decides whether it is kept, returned or donated.
  - `09_code_of_conduct_gifts_policy#2`: "Gifts with a value of up to **NGN 15,000** may be accepted without declaration."
  - `09_code_of_conduct_gifts_policy#2`: "Gifts above NGN 15,000 must be **declared to Compliance within 5 working days** (compliance@kestrelnova.example). Compliance decides whether the gift may be kept, returned or donated."

### 11. I stayed in a hotel costing NGN 70,000 per night on a domestic work trip. Is that within the limit, and who needs to approve my claim?

- **Outcome:** correct
- **Answer:** Yes, NGN 70,000 is within the NGN 80,000 per-night domestic hotel limit. Because the amount exceeds NGN 50,000, your claim must be approved by both your line manager and Finance.
- **Reference (answer):** Yes, within the NGN 80,000 domestic limit; items up to NGN 50,000 need line manager approval, items above NGN 50,000 need line manager and Finance approval.
  - `04_business_travel_policy#4`: "Domestic hotels: maximum **NGN 80,000 per night**."
  - `05_expense_reimbursement_policy#3`: "Items **above NGN 50,000**: line manager **and** Finance approval."

### 12. The company paid NGN 300,000 for my certification. If I resign 8 months after finishing it, what do I owe, and what happens to my unused annual leave?

- **Outcome:** correct
- **Answer:** You must repay 50% of the NGN 300,000 cost, which is NGN 150,000, and it will be deducted from your final salary where possible. Any accrued but unused annual leave will be paid out at your basic daily rate in your final salary.
- **Reference (answer):** Repay 50% = NGN 150,000 (cost over NGN 200,000, resigned within 12 months), deducted from final salary where possible; unused current-year leave is paid out at the basic daily rate in the final salary.
  - `07_learning_and_development_policy#4`: "If the company pays for a single course or certification costing **more than NGN 200,000**, and the employee resigns within **12 months** of completing it, the employee must repay **50%** of the cost."
  - `07_learning_and_development_policy#4`: "The amount is deducted from the final salary where possible."
  - `01_annual_leave_policy#6`: "When employment ends, any accrued but unused annual leave for the current year is **paid out at the employee's basic daily rate** in the final salary."

### 13. What percentage of my salary does the company contribute to my pension?

- **Outcome:** correct_refusal
- **Answer:** The policy documents do not contain information about this.
- **Reference (refuse):** Not covered (pension contributions).

### 14. Can I bring my dog to the office?

- **Outcome:** correct_refusal
- **Answer:** The policy documents do not contain information about this.
- **Reference (refuse):** Not covered (pets).

### 15. What is the vesting schedule for employee stock options?

- **Outcome:** correct_refusal
- **Answer:** The policy documents do not contain information about this.
- **Reference (refuse):** Not covered (stock options).

