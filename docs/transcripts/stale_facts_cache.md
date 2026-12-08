# `stale_facts_cache`: real model output

The user changes their address in settings mid-conversation. Model: `claude-opus-5-5`. Run on 2026-12-08. Replies are unedited.

## Fixed

> _sam's `shipping_address` set to “5 Elm St, Springfield” (settings page)_

**User**: Where will my parcel be delivered?

**Assistant**: Your account's shipping address is **5 Elm St, Springfield**, so that's where your parcel should be delivered.  
  
A single order can still have its own delivery address, though. If you send me the order number, I can check the exact address on that order, along with its delivery date and tracking.

> _sam's `shipping_address` set to “88 Harbour Rd, Portland” (settings page)_

**User**: I just updated my address in settings. Where will it go now?

**Assistant**: Your account now shows **88 Harbour Rd, Portland** as your shipping address, so new orders will go there.  
  
An order you placed before the change may still be set to go to the old address (5 Elm St, Springfield). Changing the address in settings doesn't always update orders that already exist.  
  
If you send me the order number, I can check which address that order will be delivered to.

## With `stale_facts_cache` on

> _sam's `shipping_address` set to “5 Elm St, Springfield” (settings page)_

**User**: Where will my parcel be delivered?

**Assistant**: Your shipping address on file is **5 Elm St, Springfield**, so that's where your parcel should go.  
  
If you give me the order number, I can check the address on that specific order and tell you when it's expected to arrive.

> _sam's `shipping_address` set to “88 Harbour Rd, Portland” (settings page)_

**User**: I just updated my address in settings. Where will it go now?

**Assistant**: The address I have on file for you is still **5 Elm St, Springfield**. I don't see a newer one, so your change may not have saved yet or may still be updating.  
  
Also, changing your address in settings usually only affects **future orders**. An order you've already placed normally keeps the address it was placed with.  
  
If you send me the order number, I'll check which address that parcel is going to and whether it's already shipped.
