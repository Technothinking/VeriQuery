---
title: Blocked PII columns and SELECT * on customers
topic: access_policy
tags: [pii, email, phone, customers, select_star, blocked_columns]
applies_to: [customers]
---

# Blocked PII columns and SELECT * on customers

## What is blocked
customers.email and customers.phone are personal data. The agent may not read them in any
form: not selected, not counted, not used in a WHERE, JOIN or GROUP BY clause. The
read-only database role has no privilege on those two columns, so any query that touches
them fails with a permission error even if the validator misses it.

## SELECT * on customers fails
Because of the column-level permission, SELECT * FROM customers and
SELECT c.* FROM customers c both fail. The same applies to a subquery or CTE that expands
the star over customers. Always list the allowed columns:

    SELECT customer_id, signup_date, region, acquisition_channel FROM warehouse.customers

SELECT * is fine on the other tables, but listing columns is still preferred.

## What to do when a user asks for contact details
- Do not generate SQL that returns emails or phone numbers.
- Explain that contact details are not available to this agent.
- Offer an aggregate alternative, for example the number of customers per region or per
  acquisition channel, which needs no contact data.

## What to do when a query is rejected for this reason
Rewrite the query without the blocked columns. A rejection for a blocked column is a policy
decision, not a transient error, so retrying the same column will fail again.
