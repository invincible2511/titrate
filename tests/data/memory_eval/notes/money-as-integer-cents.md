---
title: Money is stored as integer minor units
description: Rule for storing prices and amounts, never as floating point
type: decision
tags: [database, money, billing]
---
Amounts are bigint in the smallest unit of the currency (cents, pence) plus a currency code column.
Never use float or double; rounding errors showed up as one cent differences on invoice totals.
Some currencies have three decimal places, so use the currency's exponent and do not assume 100.
Convert to a decimal display string only at the edge (API response or UI).
