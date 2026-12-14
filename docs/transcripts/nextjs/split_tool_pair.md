# `split_tool_pair`: real model output (Next.js + Vercel AI SDK)

The user looks up an order, then keeps chatting. The history window (5 messages here) is cut between the lookup and its result. The window is kept tiny so the cut happens quickly; that is also why the fixed version forgets the order number and has to ask for it. Model: `claude-opus-5-5`. Run on 2026-12-14. Replies are unedited.

## Fixed

**Sam**: Can you look up order 4417?

> _tool call: get_order(order_id='4417')_

**Assistant**: Order **4417** has shipped. It contains **Item 52** and **Item 73**, and it's expected to arrive by **December 22, 2026**.  
  
The latest tracking update says it was **loaded on a delivery vehicle in Portland, OR on December 8**.  
  
Something looks off with the tracking, though. The package went back and forth between cities, including twice through Salt Lake City and Boise. Also, it was put on a delivery truck two weeks before the delivery date. This could just be a carrier data glitch. If it doesn't arrive soon, let me know and I can help look into it.

**Sam**: Thanks!

**Assistant**: You're welcome! If anything else comes up with your order, just let me know.

**Sam**: When will it arrive?

**Assistant**: I can check that for you. What's your order number?

**Sam**: It's order 4417.

> _tool call: get_order(order_id='4417')_

**Assistant**: Order 4417 (Item 52 and Item 73) has **shipped** and should arrive by **December 22, 2026**.  
  
The most recent tracking update, from December 8, says it was loaded onto a delivery vehicle in Portland, OR. The tracking history looks odd, though. The package seems to move back and forth between cities, and it went out for delivery two weeks before the estimated date. If nothing has arrived in the next few days, let me know and I'll help you follow up.

## With `split_tool_pair`

**Sam**: Can you look up order 4417?

> _tool call: get_order(order_id='4417')_

**Assistant**: Order **4417** has **shipped**.  
  
- **Items:** Item 52, Item 73  
- **Estimated delivery:** December 22, 2026  
- **Latest update:** Loaded on a delivery vehicle in Portland, OR on December 8  
  
Some of the tracking doesn't add up. The package was marked "loaded on delivery vehicle" on Dec 8, but delivery isn't expected until Dec 22. The scans also go back and forth between cities, including two stops in Salt Lake City and Boise. This could just be a carrier scanning glitch. If it hasn't arrived in the next few days, let me know and we can look into it further.

**Sam**: Thanks!

**Assistant**: You're welcome! Let me know if you need anything else.

**Sam**: When will it arrive?

**Error shown to the user**: The assistant could not answer. Please try again.

**Sam**: It's order 4417.

**Error shown to the user**: The assistant could not answer. Please try again.
