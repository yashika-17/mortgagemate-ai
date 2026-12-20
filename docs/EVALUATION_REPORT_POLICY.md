# Policy search evaluation

Made by `python -m app.eval_policy`. The policies are fictional, and the questions were written by the same
author as the policies, so real users' wording will score lower than this.
Settings were chosen on the dev half only (coverage limit 0.4). **Judge by the test half.**

53 sections are searched.

## Is the right section found?

| Split | Search | Questions | 1st place | in first 3 | in first 4 | MRR |
|---|---|--:|--:|--:|--:|--:|
| dev | keyword | 24 | 92% | 96% | 96% | 0.95 |
| dev | vector | 24 | 88% | 96% | 96% | 0.92 |
| dev | hybrid | 24 | 88% | 96% | 96% | 0.92 |
| test | keyword | 28 | 75% | 89% | 89% | 0.82 |
| test | vector | 28 | 79% | 89% | 89% | 0.83 |
| test | hybrid | 28 | 75% | 89% | 89% | 0.83 |

## Does it know when not to answer?

- **dev**: answered 23 of 24 answerable questions; said "not found" to 7 of 8 unanswerable ones.
  - wrongly turned away: I think this pay stub is fake, what do I do?
  - should have said not found: What credit score does a borrower need?
- **test**: answered 24 of 28 answerable questions; said "not found" to 7 of 8 unanswerable ones.
  - wrongly turned away: The statement is in Spanish. Is that fine?
  - wrongly turned away: The applicant was out of work for three months. Do we need anything?
  - wrongly turned away: The car loan has only six payments left. Do we include it?
  - wrongly turned away: The bank statement totals are wrong. What should happen?
  - should have said not found: What is the minimum down payment percentage?
