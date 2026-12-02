---
title: Duplicated order_items in the week of 2025-09-08
topic: data_quality
tags: [order_items, double_counting, revenue, september_2025]
applies_to: [order_items, orders, returns]
---

# Duplicated order_items in the week of 2025-09-08

## What happened
Every order placed from 2025-09-08 00:00 up to (not including) 2025-09-15 00:00 has each of
its order_items rows loaded twice. The copy has a new order_item_id but the same order_id,
product_id, quantity and unit_price. The orders table itself is correct: one row per order,
with correct total_amount and discount_amount.

## Which metrics are affected
- Item-level revenue (SUM(quantity * unit_price)) is about 2x the true value for that week.
- Gross margin from order_items is about 2x for that week.
- Items per order and basket size are about 2x for that week.
- Item-level return rate is understated for that week. Returns point only to the original
  items, so the duplicated copies add to the denominator but never to the numerator.
- Revenue per category is inflated for that week.

## Metrics that are NOT affected
- Anything computed from orders alone: order counts, net_revenue, average_order_value.
- COUNT(DISTINCT order_id), even after joining order_items.

## How to detect it
Compare item-level value with order-level value per week. The ratio
SUM(quantity * unit_price) / SUM(total_amount + discount_amount) is about 1.0 in normal
weeks and about 2.0 for the week starting 2025-09-08. A weekly chart of item revenue with a
sudden spike that orders.total_amount does not show is the typical symptom.

## How to handle it
- For revenue or order counts, use the orders table.
- When the item level is required (category split, margin, basket size) and the period
  includes 2025-09-08 to 2025-09-14, weight those lines by 0.5. Every line in that week is
  duplicated exactly once, so halving is correct. Example:

      SUM(i.quantity * i.unit_price *
          CASE WHEN o.order_ts >= '2025-09-08' AND o.order_ts < '2025-09-15'
               THEN 0.5 ELSE 1 END)

- Do not remove duplicates with SELECT DISTINCT on (order_id, product_id, quantity,
  unit_price). A customer can legitimately buy the same product on two separate lines of one
  order, and DISTINCT would wrongly merge those.
- Always tell the reader that the week was adjusted, or that the figure for that week is
  unreliable if no adjustment was made.
