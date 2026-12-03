---
title: Completed, cancelled and refunded orders
topic: business_rules
tags: [status, cancelled, refunded, revenue, order_counts]
applies_to: [orders, order_items, returns, net_revenue, return_rate_items]
---

# Completed, cancelled and refunded orders

## What the statuses look like
About 92% of orders are completed, about 4% cancelled and about 4% refunded. All three keep
their row in orders and their rows in order_items, with the original amounts. A cancelled
order does not have total_amount = 0. The status column is the only thing that marks it.

## Defaults by metric
- Net revenue, average order value, gross item revenue and gross margin: completed orders
  only.
- Item-level return rate: all statuses, because refunded orders carry most of the returns.
- 90-day repeat purchase rate: an order of any status counts as an order, both for the
  first order and for the repeat.
- Order counts: say which one is meant. "Orders placed" includes all statuses.
  "Completed orders" includes only completed.

## Return behaviour by status
- Refunded orders: about 90% of their items have a row in returns.
- Completed orders: a small share of items is returned, about 5% in a normal period.
- Cancelled orders: no returns.
A refunded order is not the same thing as an order with returns. Some refunded orders have
items with no return row, and completed orders can have returned items.

## Common mistakes
- Summing total_amount without a status filter counts cancelled and refunded orders as
  revenue and overstates it by roughly 8%.
- Switching the status filter between two metrics in one answer makes them incomparable.
- If a user asks for revenue "after refunds", the default completed-only figure already
  excludes refunded orders. Say so, and ask whether partial item returns on completed orders
  should also be deducted.

## What to say in the answer
State the status filter that was used, in plain words, for every revenue or order figure.
