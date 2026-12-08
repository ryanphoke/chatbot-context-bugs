# `tool_output_bloat`: real model output

The user states a constraint, then the assistant looks up an order. Compare the token counts. Model: `claude-opus-5-5`. Run on 2026-12-08. Replies are unedited.

## Fixed

**User**: I move house on December 10th, so nothing can be delivered to this address after December 9th.

**Assistant**: Thanks for telling me. To check whether any of your orders could arrive after December 9th, I need the order number. Can you send it? It's just the digits, for example 4417.  
  
Once I have it, I'll look up the estimated delivery date and tracking so we can see if it will get to you before you move.

<sub>Sent to the model: 0 earlier messages verbatim, no summary, ~140 tokens in total.</sub>

**User**: Please look up order 4417.

> _tool call: get_order(order_id='4417')_

**Assistant**: I found a problem with order 4417. **The estimated delivery date is December 12th, which is after you move on December 10th.** As things stand, it will go to your old address.  
  
**Order details**  
- **Items:** Trail running shoes (1), Merino socks 3-pack (2), Insulated water bottle (1). Total $212.00  
- **Shipping to:** Sam Rivera, 53 Harbour Road, Apt 4B, Portland, OR 97205  
- **Carrier:** ParcelCo Ground, tracking number PC00004417US  
- **Status:** In transit  
  
**The tracking history doesn't match the status.** Every scan is dated December 21st–24th, which is after the estimated delivery date. The last scan says "Delivery attempted: no access to building" on December 24th, but the order is still listed as in transit. This is probably a data error, so I wouldn't rely on the tracking history. The December 12th estimate is the clearest information we have, and it's still too late.  
  
**What you can do**  
1. **Ask ParcelCo to redirect the package.** Use tracking number PC00004417US on their website or call them. They can usually change the delivery address or hold the package for pickup.  
2. **Ask a building manager or neighbor to collect it.** The order already says to leave it with the building manager if no one answers. If you can still get it from them after you move, that could work.  
3. **Contact the support team to change the address.** I can't change shipping details from here, but they can update the address or ask the carrier to redirect the package. Tell them about the tracking date mismatch as well.  
  
If you have other orders, send me their numbers and I'll check whether they'll arrive by December 9th.

<sub>Sent to the model: 2 earlier messages verbatim, no summary, ~228 tokens in total.</sub>

**User**: Will it arrive before I move?

> _tool call: get_order(order_id='4417')_

**Assistant**: Probably not. I checked order 4417 again, and the estimated delivery date is still **December 12th**. That's three days after your last day at this address (December 9th), so you should plan as if it will go to your old address.  
  
The tracking history is still unreliable. Every scan is dated December 21st–24th, and the last one says a delivery was attempted on December 24th, even though the order is listed as in transit. Those dates don't make sense, so the tracking can't tell us when the package will actually arrive. Both the December 12th estimate and the scan dates are after your move.  
  
**To make sure you get it:**  
- **Ask ParcelCo to redirect it** to your new address or hold it for pickup. Use tracking number **PC00004417US**. This is probably the quickest fix.  
- **Ask your building manager to keep it for you.** The order already says to leave it with them if no one answers.  
- **Contact the support team** to change the shipping address and tell them about the tracking date mismatch. I can't change the address myself.

<sub>Sent to the model: 6 earlier messages verbatim, no summary, ~749 tokens in total.</sub>

**User**: Thanks. Remind me, what was the last day you said deliveries can come here?

**Assistant**: Your last day for deliveries at this address is **December 9th**, because you move on December 10th. Order 4417 is estimated to arrive on December 12th, so you'll need to redirect it or arrange for someone to pick it up.

<sub>Sent to the model: 10 earlier messages verbatim, no summary, ~1,133 tokens in total.</sub>

## With `tool_output_bloat` on

**User**: I move house on December 10th, so nothing can be delivered to this address after December 9th.

**Assistant**: Thanks for letting me know. You're moving on December 10th, so anything arriving after December 9th needs to go somewhere else.  
  
To see whether any of your orders could arrive too late, I need the order number. Could you send it? Once I have it, I'll look up the estimated delivery date and tracking details and tell you whether it should arrive by December 9th.

<sub>Sent to the model: 0 earlier messages verbatim, no summary, ~140 tokens in total.</sub>

**User**: Please look up order 4417.

> _tool call: get_order(order_id='4417')_

**Assistant**: I looked up order 4417, and it **won't arrive before your move**. Its estimated delivery date is **December 12**, three days after December 9th.  
  
**Order details**  
- **Items:** Trail running shoes, 2× Merino socks (3-pack), Insulated water bottle. Total $212.00  
- **Shipping to:** Sam Rivera, 53 Harbour Road, Apt 4B, Portland, OR 97205  
- **Carrier:** ParcelCo Ground, tracking number PC00004417US  
- **Status:** In transit  
  
**The tracking history doesn't match the estimate.** Every tracking update is dated December 21–24. That's after the December 12 estimate and after you'll have moved out. The latest update, on December 24, says delivery was attempted but the driver couldn't get into the building. These dates don't line up, so it's possible the tracking or the estimate is wrong. Either way, the package will reach your old address too late.  
  
**Next steps:** I can only look up orders, so I can't change the delivery address myself. You could:  
1. **Ask ParcelCo to redirect the package** to your new address or a pickup point. Use tracking number PC00004417US.  
2. **Contact our fulfillment or orders team** to update the shipping address.  
3. **Tell your building manager.** The order notes say to leave the package with them if no one answers. Since the driver couldn't get into the building last time, the manager could hold it for you or let the driver in.  
  
Do you have any other orders you'd like me to check?

<sub>Sent to the model: 2 earlier messages verbatim, no summary, ~244 tokens in total.</sub>

**User**: Will it arrive before I move?

**Assistant**: **No, it won't arrive before you move.** Order 4417 is estimated to arrive on **December 12**, three days after your last day at that address on December 9th. The tracking updates are even later (December 21–24), so it won't get there in time either way.  
  
To make sure you get the package, ask ParcelCo to redirect it using tracking number **PC00004417US**, or ask our orders team to change the shipping address to your new home.

<sub>Sent to the model: 6 earlier messages verbatim, no summary, ~1,401 tokens in total.</sub>

**User**: Thanks. Remind me, what was the last day you said deliveries can come here?

**Assistant**: The last day for deliveries to your current address is **December 9th**. That's the date you gave me, since you move on December 10th. Order 4417 is estimated to arrive December 12, so it will still miss that date unless the delivery address is changed.

<sub>Sent to the model: 8 earlier messages verbatim, no summary, ~1,534 tokens in total.</sub>
