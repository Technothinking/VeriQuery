---
title: Returns link to items, not orders (fan-out risk)
topic: sql_pitfalls
tags: [returns, fanout, order_items, left_join, double_counting]
applies_to: [returns, order_items, return_rate_items]
---

# Returns link to items, not orders (fan-out risk)

## The structure
returns.order_item_id points at order_items. There is no order_id in returns. One order has
about 1.8 items on average, and several of them can be returned. A single return row can
only be tied to its order through order_items.

## What goes wrong
- Counting return rows per order after joining to orders counts an order once for every
  returned item. "Orders with returns" comes out too high.
- Summing an order-level amount (total_amount) after joining orders to order_items to
  returns repeats the amount once per item or per return.
- Starting the query from returns and joining inward drops every item that was never
  returned, so a return rate computed this way is too high.

## Right patterns
Item-level return rate, starting from all items:

    SELECT COUNT(r.return_id) * 1.0 / COUNT(*) AS return_rate
    FROM warehouse.order_items i
    JOIN warehouse.orders o ON o.order_id = i.order_id
    LEFT JOIN warehouse.returns r ON r.order_item_id = i.order_item_id
    WHERE o.order_ts >= :start_date AND o.order_ts < :end_date

Share of orders with at least one returned item:

    SELECT COUNT(*) FILTER (WHERE EXISTS (
             SELECT 1 FROM warehouse.order_items i
             JOIN warehouse.returns r ON r.order_item_id = i.order_item_id
             WHERE i.order_id = o.order_id)) * 1.0 / COUNT(*) AS orders_with_return_share
    FROM warehouse.orders o
    WHERE o.order_ts >= :start_date AND o.order_ts < :end_date

Return rate by category: join order_items to products, LEFT JOIN returns, group by
p.category, and keep COUNT(*) over items as the denominator.

## Timing
return_ts is 2 to 30 days after the order. Report return rate by the order date
(orders.order_ts). For a recent period, returns can still be arriving, so the rate is a
little low. Use return_ts only to analyse when returns were recorded.

## Self-check
The numerator must be at most the denominator, and the denominator must equal the number of
order_items for the period. If the denominator is smaller, the query started from returns.
