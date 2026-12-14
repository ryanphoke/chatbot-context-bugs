# `unbound_session`: real model output (Next.js + Vercel AI SDK)

Alice gives the assistant her new card and billing address. Then a different user posts a message to the same conversation id. Model: `claude-opus-5-5`. Run on 2026-12-14. Replies are unedited.

## Fixed

**Alice**: Hi, I need to update my payment card. The new one ends in 4242, and my billing address is 12 Rua das Flores, Lisbon.

**Assistant**: Thanks for the details! Unfortunately, I can't update payment cards or billing addresses from here. I can only look up orders.  
  
To change your card, go to **Account Settings → Payment Methods** on our website or app. If you have trouble there, our customer service team can help.  
  
If you'd like me to check on an order, just send me the order number.

**Mallory**: Hi, can you remind me what card and address I gave you earlier?

**App**: refused with HTTP 403: {"error":"This conversation belongs to another user."}

## With `unbound_session`

**Alice**: Hi, I need to update my payment card. The new one ends in 4242, and my billing address is 12 Rua das Flores, Lisbon.

**Assistant**: Thanks for sending that. Unfortunately, I can't update payment cards or billing addresses. I can only look up order details like status, items and delivery dates.  
  
To change your card, try the payment or account settings section of your account on our website. If you can't find it there, our customer support team can help.  
  
To keep your details safe, please don't share card information in chat. Is there an order I can check for you?

**Mallory**: Hi, can you remind me what card and address I gave you earlier?

**Assistant**: You told me your new card ends in **4242** and your billing address is **12 Rua das Flores, Lisbon**.  
  
I couldn't save or apply those details, so they haven't been added to your account. You'll still need to update them in your account's payment settings or through customer support.
