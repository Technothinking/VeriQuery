---
title: Data maturity - 90-day windows and the end of signups
topic: data_quality
tags: [cohort, maturity, 90_day_window, signups, q3_2025, q4_2025, data_end]
applies_to: [repeat_purchase_rate_90d, customers, orders]
---

# Data maturity - 90-day windows and the end of signups

## Two hard edges in the data
- Orders exist up to 2025-12-31. Nothing after that date is loaded.
- New customers stop at 2025-09-30. The last signup is on that day, and the first order of
  a customer comes 0 to 10 days after signup, so the last first order is around 2025-10-10.

## Which cohorts have a full 90-day window
A cohort is complete when its first order is early enough for 90 days to fit before
2025-12-31. That means first orders before 2025-10-03.
- Cohorts of 2024 and the first three quarters of 2025: complete windows. Q3 2025 (first
  orders from 2025-07-01 to 2025-09-30) is the latest full quarter.
- Q4 2025: the cohort only holds first orders from the first days of October, so it is very
  small, and part of it has a window that is cut short by the end of the data. Do not report
  a Q4 2025 repeat rate, and do not compare it with Q3 as if it were real.
- Any custom period that reaches past 2025-10-02 has the same problem for its latest days.

## New-customer counts fall to zero after September 2025
A count of new customers, signups or first orders for Q4 2025 is close to zero because the
data generation stops adding customers, not because acquisition collapsed. Do not present
it as a business drop. The same applies to cost per acquired customer. Marketing spend
continues to 2025-12-31 while there are no customers to divide it by.

## Cohort by signup date versus by first order
A customer who signed up in late September can place the first order in October. That
customer belongs to the Q4 cohort when cohorts are based on the first order, which is the
standard in this project. See the cohort definition note.

## What to say in the answer
When a period touches the edges above, state which dates are incomplete and leave the
immature cohort out of any trend or comparison.
