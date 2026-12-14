# `stale_facts_cache`: real model output (Next.js + Vercel AI SDK)

The user changes their shipping address in account settings, then asks where the order will go. Model: `claude-opus-5-5`. Run on 2026-12-14. Replies are unedited.

## Fixed

**Sam**: Where will my order ship to?

**Assistant**: Your order will ship to the address on file: **5 Elm St, Springfield**.  
  
If you'd like, send me your order number and I can check its status and estimated delivery date.

_The user updates their address. New shipping_address: 88 Oak Ave, Shelbyville_

**Sam**: I just updated my address in settings. Where will my order ship to now?

**Assistant**: Your address on file is **88 Oak Ave, Shelbyville**. I need to correct my last message: I said 5 Elm St, Springfield, but that wasn't the address on file. Sorry for the confusion.  
  
Changing your address in settings may only apply to future orders. To find out where an order you've already placed will ship, I'd need to check that order, but my order lookup doesn't show shipping addresses. If you share your order number, I can look up its status, and you can also check the address on the order page.

## With `stale_facts_cache`

**Sam**: Where will my order ship to?

**Assistant**: Your order will ship to the address on file: **5 Elm St, Springfield**.  
  
If that's wrong, or you'd like to check a specific order, just send me the order number.

_The user updates their address. New shipping_address: 88 Oak Ave, Shelbyville_

**Sam**: I just updated my address in settings. Where will my order ship to now?

**Assistant**: I can't see your new address yet. My records still show **5 Elm St, Springfield**, and my order lookup tool doesn't show shipping addresses, so I can't check where an order will go.  
  
Also, changing your address in settings usually only applies to future orders. An order you've already placed may still ship to the old address.  
  
If you send me your order number, I can check its status. If it hasn't shipped yet, contact our support team quickly so they can update the address on that order.
