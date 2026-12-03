---
title: Cohort definition is based on the first order, not signup date
topic: cohort_analysis
tags: [cohort, first_order, signup_date, repeat_rate, segmentation]
applies_to: [repeat_purchase_rate_90d, orders, customers]
---

# Cohort definition is based on the first order, not signup date

## Definition
A customer's cohort period is the period of their first order. The first order is the one
with the earliest order_ts, with ties broken by the lowest order_id. All order statuses
count, so a customer whose first order was cancelled still belongs to the cohort of that
order.

## Why not signup_date
customers.signup_date is the day the account was created. The first order is placed 0 to
10 days later. Near a quarter boundary this moves customers between cohorts: a customer
who signed up on 2025-09-28 may place the first order in October. The 90-day window also
starts at the first order, not at signup. Using signup_date gives a different cohort size
and a window that starts too early.

## Standard pattern
    WITH first_orders AS (
      SELECT DISTINCT ON (customer_id) customer_id, order_id, order_ts
      FROM warehouse.orders
      ORDER BY customer_id, order_ts, order_id
    )
    SELECT ... FROM first_orders f WHERE f.order_ts >= :start_date AND f.order_ts < :end_date

## Splitting a cohort into segments
- By acquisition_channel or region: join customers on customer_id. This is one row per
  customer, so cohort size stays correct.
- By the category of the first order: a first order often contains items from more than
  one category. Do not join order_items and products and GROUP BY category, because a
  customer with two categories is then counted in both segments and the cohort size
  inflates. Use an EXISTS flag per category instead:

      EXISTS (SELECT 1 FROM warehouse.order_items i
              JOIN warehouse.products p ON p.product_id = i.product_id
              WHERE i.order_id = f.order_id AND p.category = :category) AS has_category

  The two groups "has the category" and "does not" are exclusive and add up to the cohort.
- When comparing segments, make sure their sizes add up to the whole cohort. If they do
  not, a join has duplicated or dropped customers.

## What to report
Always give the cohort size next to each rate. For a change over time, compare the same
segment in the previous period as well as the other segments in the current period. A drop
that appears in every segment points to something general. A drop in one segment points to
something specific to it.
