Bug report:

An invoice with lines of $0.02, $0.02, and a free $0.00 line, and a fixed discount of $0.03, shows a discount of -$0.01 against the free line, so that line's net amount is negative. With a sales tax this also moves the tax by a cent.

The cause is how the discount is split across lines: each line gets its proportional share rounded down, and whatever is left over is dumped on the last line, whatever that line is.

Change the split to the largest-remainder method:
1. Each line first gets `floor(discount × line gross ÷ subtotal)` cents, where line gross is quantity × unit price.
2. The cents still left over go out one at a time, one per line, to the lines with the largest remainders from that division (the part `floor` dropped). If two lines have equal remainders, the earlier line comes first.

So no line ever gets more than one extra cent, every line's discount stays between 0 and that line's gross amount, and the line discounts still add up exactly to the invoice discount. Nothing else about the totals changes (tax is still computed per line on the discounted amount, rounded half up).

The split is done by `computeTotals` in `server/lib/totals.ts`. The browser keeps a copy of the same function in `web/src/lib/totals.ts` for the live preview in the invoice form; fix it there too, so both give identical results.

The code is in /app. Run the tests with `npm test`.
