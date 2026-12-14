# `tool_output_bloat`: real model output (Next.js + Vercel AI SDK)

The user looks up four orders, one per message. Compare the input tokens sent with each new message, before any lookup it triggers: that is the cost of carrying the conversation so far. Model: `claude-opus-5-5`. Run on 2026-12-14. Replies are unedited.

## Fixed

**Sam**: Please look up order 4417.

> _tool call: get_order(order_id='4417')_

**Assistant**: Order **4417** has shipped. 📦  
  
- **Items:** Item 52, Item 73  
- **Estimated delivery:** December 22, 2026  
- **Latest update (Dec 8):** Loaded on a delivery vehicle in Portland, OR  
  
Something looks off with the tracking. The package was put on a delivery truck on December 8, but delivery isn't expected until December 22. The locations also jump around between cities (Salt Lake City, Boise, Portland, Reno, Sacramento and back again), which isn't a normal route. It may just be a carrier scanning error. But if it hasn't arrived in the next few days, let me know and we can look into it further.

<sub>Input tokens sent with this message: 484</sub>

**Sam**: And order 5520?

> _tool call: get_order(order_id='5520')_

**Assistant**: Order **5520** is listed as **processing**.  
  
- **Items:** Item 88, Item 34  
- **Estimated delivery:** December 15, 2026  
- **Latest update (Dec 8):** Loaded on a delivery vehicle in Salt Lake City, UT  
  
This one doesn't add up either. The status says "processing," but the tracking shows it's already been picked up by the carrier and loaded on a delivery truck. The scans also bounce between the same cities as order 4417, in the same strange order. That points to a problem with the carrier's tracking data, not with your packages. If either order hasn't arrived by its estimated date, let me know and we'll follow up.

<sub>Input tokens sent with this message: 851</sub>

**Sam**: And 6631?

> _tool call: get_order(order_id='6631')_

**Assistant**: Order **6631** is marked as **delivered**.  
  
- **Items:** Item 35, Item 51  
- **Estimated delivery:** December 16, 2026  
- **Latest update (Dec 8):** Loaded on a delivery vehicle in Boise, ID  
  
The tracking has the same problem as your other two orders. The status says delivered, but there's no delivery scan. The last event only shows it loaded on a truck. The route also bounces between the same cities in the same order. All three orders have this pattern, so it looks like a problem with the carrier's tracking data.  
  
Has order 6631 actually arrived? If not, let me know and we can look into it.

<sub>Input tokens sent with this message: 1,267</sub>

**Sam**: And 7742?

> _tool call: get_order(order_id='7742')_

**Assistant**: Order **7742** is **out for delivery**.  
  
- **Items:** Item 79, Item 68  
- **Estimated delivery:** December 17, 2026  
- **Latest update (Dec 8):** Loaded on a delivery vehicle in Portland, OR  
  
The status and latest scan match this time. But the dates don't: it's been "out for delivery" since December 8, while the estimate is December 17. The route also cycles through the same five cities in the same order and at the same hourly times as your other orders. So all four orders likely have bad tracking data from the carrier, and these updates may not show where your packages really are.  
  
If you'd like, I can flag all four orders for our team to check with the carrier.

<sub>Input tokens sent with this message: 1,619</sub>

**Sam**: Great, thanks for checking all of those.

**Assistant**: You're welcome! Here's a quick recap:  
  
- **4417:** Shipped, due Dec 22  
- **5520:** Processing, due Dec 15  
- **6631:** Marked delivered, due Dec 16  
- **7742:** Out for delivery, due Dec 17  
  
The tracking on all four looks unreliable, so go by what actually shows up at your door. If anything is missing after its date, just reach out and we'll look into it. Have a great day! 😊

<sub>Input tokens sent with this message: 1,996</sub>

## With `tool_output_bloat`

**Sam**: Please look up order 4417.

> _tool call: get_order(order_id='4417')_

**Assistant**: Order **4417** has **shipped**.  
  
- **Items:** Item 52, Item 73  
- **Estimated delivery:** December 22, 2026  
- **Latest update (Dec 8):** Loaded onto a delivery vehicle in Portland, OR  
  
Some details in the tracking don't add up. The package was marked "out for delivery" on Dec 8, but the estimated delivery date is two weeks later. The route also goes back and forth between cities in a strange way. This could just be a carrier scanning error. If the package hasn't arrived in the next day or two, let me know and I can help you follow up.

<sub>Input tokens sent with this message: 484</sub>

**Sam**: And order 5520?

> _tool call: get_order(order_id='5520')_

**Assistant**: Order **5520** is listed as **processing**.  
  
- **Items:** Item 88, Item 34  
- **Estimated delivery:** December 15, 2026  
- **Latest tracking update (Dec 8):** Loaded onto a delivery vehicle in Salt Lake City, UT  
  
This order also has a mismatch. Its status says it's still processing, but the tracking shows it already went through the carrier's network and out for delivery. Like order 4417, the route jumps between cities in an odd way. Both orders show the same pattern, so the problem is probably in the tracking data, not your packages. If 5520 hasn't arrived by December 15, let me know and I'll help you follow up.

<sub>Input tokens sent with this message: 1,256</sub>

**Sam**: And 6631?

> _tool call: get_order(order_id='6631')_

**Assistant**: Order **6631** is marked **delivered**.  
  
- **Items:** Item 35, Item 51  
- **Estimated delivery:** December 16, 2026  
- **Latest tracking update (Dec 8):** Loaded onto a delivery vehicle in Boise, ID  
  
The tracking never shows a "delivered" scan, though. It stops at "loaded on delivery vehicle." The route also jumps between cities, just like your other two orders.  
  
All three orders have the same pattern, so it's likely a problem with our tracking data. **Did you receive 6631?** If not, tell me and I'll help you follow up. That way it won't get closed out as delivered when it isn't.

<sub>Input tokens sent with this message: 2,014</sub>

**Sam**: And 7742?

> _tool call: get_order(order_id='7742')_

**Assistant**: Order **7742** is **out for delivery**.  
  
- **Items:** Item 79, Item 68  
- **Estimated delivery:** December 17, 2026  
- **Latest tracking update (Dec 8):** Loaded onto a delivery vehicle in Portland, OR  
  
This time the status matches the last tracking scan. But the estimated delivery is still more than a week after it went out, and the route cycles through the same five cities as your other orders.  
  
All four orders show the same tracking pattern, so I don't think this tracking information is reliable. I'd go by what actually shows up at your door. Let me know which orders you haven't received, and I'll help you follow up on them.

<sub>Input tokens sent with this message: 2,772</sub>

**Sam**: Great, thanks for checking all of those.

**Assistant**: You're welcome! Here's a quick recap:  
  
- **4417:** Shipped, estimated delivery Dec 22  
- **5520:** Processing, estimated delivery Dec 15  
- **6631:** Marked delivered, but there's no delivery scan. Please check that you got it.  
- **7742:** Out for delivery, estimated delivery Dec 17  
  
The tracking for all four looks unreliable. If any package doesn't arrive, come back and I'll help you sort it out.

<sub>Input tokens sent with this message: 3,546</sub>
