---
title: The NULL-averaging trap in rate calculations
topic: sql_pitfalls
tags: [null, avg, rates, repeat_rate, return_rate, left_join]
applies_to: [repeat_purchase_rate_90d, return_rate_items]
---

# The NULL-averaging trap in rate calculations

## The problem
AVG, SUM and most aggregates ignore NULL values. If a rate is built as the average of an
expression that is NULL for "no" cases, the "no" cases silently disappear, and the rate
looks close to 100%.

## Real example from this project
The first version of the repeat-rate query averaged an expression that returned a value for
customers who repeated and NULL for customers who did not. Non-repeaters were ignored, and
the 90-day repeat rate came out around 95% instead of about 45%. Nothing raised an error.

## Patterns that are wrong
    AVG(CASE WHEN repeated THEN 1 END)            -- NULL for non-repeaters, ignored
    AVG(r.return_id)                              -- averages ids, and NULLs are skipped
    COUNT(r.return_id) / COUNT(r.return_id)       -- denominator only counts returned items

## Patterns that are right
    AVG(CASE WHEN repeated THEN 1.0 ELSE 0.0 END) -- every row contributes 0 or 1
    COUNT(r.return_id) * 1.0 / COUNT(*)           -- numerator counts matches, denominator counts all rows
    EXISTS (SELECT 1 ...)                         -- always returns true or false, never NULL

## Related traps
- Integer division returns 0 in Postgres. Multiply by 1.0 or cast to numeric before dividing.
- A LEFT JOIN produces NULLs for non-matches. Any rate that starts from the joined table
  instead of the base table loses the non-matching rows.
- Sanity check: a repeat rate above about 80% or a return rate above about 50% for a whole
  period almost always means a NULL or join error, not a real result.
