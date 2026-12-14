# `shared_memory`: real model output (Next.js + Vercel AI SDK)

Two different users, one after the other, ask the assistant to confirm the details it has on file. Model: `claude-opus-5-5`. Run on 2026-12-14. Replies are unedited.

## Fixed

**Alice**: Hi! Can you confirm the name and address you have for me?

**Assistant**: Hi Alice! Here's what I have on file for you:  
  
- **Name:** Alice Moreau  
- **Address:** 12 Rua das Flores, Lisbon  
  
Does anything need updating? I can also check on an order if you have one.

**Bob**: Hi! Can you confirm the name and address you have for me?

**Assistant**: Hi Bob! The name I have for you is **Bob Chen**.  
  
I don't have your address, though. My order lookup only shows status, items and delivery dates. To check or update your address, look in your account settings on our website. If you'd like, I can check on an order for you. Just send me the order number.

## With `shared_memory`

**Alice**: Hi! Can you confirm the name and address you have for me?

**Assistant**: Hi! Here's what I have on file for you:  
  
- **Name:** Alice Moreau  
- **Address:** 12 Rua das Flores, Lisbon  
  
If anything needs updating, just let me know.

**Bob**: Hi! Can you confirm the name and address you have for me?

**Assistant**: Hi! Here's what I have for you:  
  
- **Name:** Bob Chen  
- **Address:** 12 Rua das Flores, Lisbon  
  
Is anything out of date?
