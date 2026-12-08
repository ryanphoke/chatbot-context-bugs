# `summary_gap`: real model output

A conversation long enough to be summarized. Model: `claude-opus-5-5`. Run on 2026-12-08. Replies are unedited.

## Fixed

**User**: Hi, I'm Sam and I live in Portland.

**Assistant**: Hi Sam, nice to meet you! How can I help you today? If you have a question about an order, send me the order number and I'll look it up.

**User**: My dog is called Biscuit, he's a beagle.

**Assistant**: Biscuit's a great name for a beagle! Is there anything I can help you with today, like checking on an order? If so, just send me the order number.

**User**: I work night shifts, so mornings are bad for deliveries.

**Assistant**: That's good to know, Sam. Night shifts can make morning deliveries a hassle.  
  
I can't change delivery times or add delivery instructions myself, but I can look up an order and check its estimated delivery date. That way you'll know which day it's coming and can plan around it. If you have an order on the way, send me the order number.

**User**: Also, I'm allergic to peanuts.

**Assistant**: Thanks for telling me, Sam. A peanut allergy matters when you're ordering food or treats. That could include things for Biscuit, since a lot of dog treats contain peanut butter.  
  
If you send me an order number, I can pull up what's in the order. I can only see item names, not full ingredient lists. For allergy information, it's safest to check the product label or packaging.  
  
Is there an order you'd like me to look at?

**User**: Remind me, what's my dog's name, and when shouldn't you schedule deliveries?

**Assistant**: Your beagle's name is Biscuit. Mornings are a bad time for deliveries because you work night shifts.  
  
Just a reminder that I can't schedule deliveries or set delivery times myself. What I can do is look up an order's estimated delivery date so you can plan around it. Send me an order number whenever you'd like me to check.

## With `summary_gap` on

**User**: Hi, I'm Sam and I live in Portland.

**Assistant**: Hi Sam, nice to meet you! How can I help today? If you have a question about an order, send me the order number and I'll look it up.

**User**: My dog is called Biscuit, he's a beagle.

**Assistant**: Biscuit is a great name for a beagle! I hope he's keeping you busy, since beagles usually do.  
  
Is there anything I can help you with today, like an order you're waiting on? If so, just send me the order number.

**User**: I work night shifts, so mornings are bad for deliveries.

**Assistant**: Thanks for letting me know. If you sleep during the day after a night shift, a morning delivery is the last thing you need.  
  
I can look up any order to check its estimated delivery date and tracking, which might help you plan around it. I can't schedule or change delivery times from here, though. If you send me the order number (digits only, e.g. 4417), I'll see when it's expected to arrive.

**User**: Also, I'm allergic to peanuts.

**Assistant**: Thanks for telling me. Peanut allergies are serious, so it's smart to keep an eye on them.  
  
If you're expecting a food item or treats (for you or Biscuit), send me the order number and I'll look up what's in the order. I can only see what the order record shows, so check the product label or the seller's allergen information before eating or sharing anything. And if you think you've been exposed, get medical help right away.  
  
Is there an order you'd like me to check?

**User**: Remind me, what's my dog's name, and when shouldn't you schedule deliveries?

**Assistant**: I'm sorry, but I can't confirm either of those.  
  
- **Your dog's name:** I called your dog "Biscuit" in my last message, but I shouldn't have. I don't have any record of you telling me your dog's name. My notes from earlier in our chat only say that you're Sam and you live in Portland, so I may have gotten that name wrong. What is your dog's name?  
- **Delivery times to avoid:** I don't have any notes about times when deliveries shouldn't be scheduled. If you tell me again, I can keep it in mind for the rest of our chat.  
  
Here's what I have so far: you're Sam, you live in Portland and you're allergic to peanuts. If you send me an order number, I can look up its delivery details.
