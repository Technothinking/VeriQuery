---
title: Order-level versus item-level revenue and how to reconcile them
topic: business_rules
tags: [revenue, total_amount, discount, unit_price, reconciliation, control_query]
applies_to: [orders, order_items, net_revenue, item_revenue_gross, gross_margin]
---

# Order-level versus item-level revenue and how to reconcile them

## Two different quantities
- orders.total_amount is the order value after the order-level discount (net).
- SUM(order_items.quantity * order_items.unit_price) is the value before that discount (gross).
- For a normal order: SUM(quantity * unit_price) = total_amount + discount_amount.
- More than half of all orders carry a discount, so net and gross differ for most periods.
  Gross is always at least as large as net.

## Which one to use
- "Revenue", "sales", AOV, orders per region or per sales channel: net, from orders.
- Revenue or margin by product, category or subcategory: gross, from order_items joined to
  products. The discount belongs to the whole order, so it cannot be assigned to a category
  without an assumption. If a net figure by category is requested, say that the discount was
  spread in proportion to line value, or give the gross figure and say so.
- Never put the two in one comparison without adding discount_amount back to the net figure.

## Reconciliation (control query)
Use this to check an item-level result against the orders table. Aggregate items per order
in a CTE first, then join:

    WITH item_value AS (
      SELECT order_id, SUM(quantity * unit_price) AS iv
      FROM warehouse.order_items GROUP BY order_id
    )
    SELECT SUM(v.iv) AS item_level, SUM(o.total_amount + o.discount_amount) AS order_level
    FROM warehouse.orders o JOIN item_value v USING (order_id)
    WHERE o.order_ts >= :start_date AND o.order_ts < :end_date

The two figures should match to the cent. A ratio near 2.0 points to duplicated order_items
rows. A ratio below 1.0 means the join dropped orders. A sum that is larger than expected
after joining usually means an order-level amount was repeated once per item.

## Mistakes to avoid
- SUM(o.total_amount) after joining order_items: every order is counted once per item.
- Comparing SUM(total_amount) from one query with SUM(quantity * unit_price) from another
  and reading the gap as lost revenue. The gap is the discount.
- Mixing statuses between the two figures. Both use the same status filter.
