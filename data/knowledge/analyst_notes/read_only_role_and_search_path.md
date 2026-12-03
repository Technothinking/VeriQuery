---
title: The read-only database role, search_path and how to read SQL errors
topic: access_policy
tags: [agent_ro, search_path, permissions, statement_timeout, limit, errors]
applies_to: [customers, orders, order_items, products, returns, marketing_spend]
---

# The read-only database role, search_path and how to read SQL errors

## What the agent can touch
All generated SQL runs as the read-only role agent_ro:
- SELECT on products, orders, order_items, returns and marketing_spend.
- SELECT on only four columns of customers: customer_id, signup_date, region and
  acquisition_channel.
- Nothing in the app schema (runs, memory, usage logs). Those tables are not available.
- No INSERT, UPDATE, DELETE or DDL. The session is read-only, and every write fails.

## search_path and table names
The role's search_path is the warehouse schema, so a bare FROM orders works. Write the
schema anyway (FROM warehouse.orders). It is unambiguous, and the validator checks
schema-qualified names against the allowed tables.

## Limits
- Every query needs a LIMIT. The default is 1000 rows, and results are capped at that size.
  An aggregate that returns a handful of rows still carries the LIMIT.
- A statement that runs longer than 15 seconds is cancelled by the database.

## How to read an error
- permission denied for table customers, or for a column: a policy block. Typical causes
  are SELECT * on customers, or a reference to email or phone. Rewrite without the blocked
  column. Retrying the same SQL fails again.
- permission denied for schema app, or a table outside the warehouse: the table is out of
  scope. Do not try another route to it.
- canceling statement due to statement timeout: the query is too heavy. Filter by date
  early, aggregate before joining, and avoid joining order_items to itself or to returns
  before aggregating. Do not resubmit the same query.
- cannot execute INSERT/UPDATE/DELETE in a read-only transaction: the query was not a
  SELECT. Drop the write. Requests to change data cannot be fulfilled by this agent.
- column or relation does not exist: the name is wrong. Check the data dictionary for the
  exact table and column names.
- A syntax error is a plain bug. Fix the query.
