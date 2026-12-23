# v5 (from v2, by a human: written after reading v2's training calls)

**Human pass on v2: short opening that asks permission, 2-sentence turns, mirror the caller's language, no star
ratings or meal promises, say when a package has fewer nights than they built, strict privacy when someone else
answers, no repeated tool announcements; lead-specific builder notes removed from the knowledge pack.**

## What I heard in v2's training calls (runs/main_v2_train)
- The opening is a 15-second monologue that asks a personal question before asking if it's a good time to talk.
- One turn ran 42 seconds (honeymoon_ready, 73-115 s): two packages, taxes and a question, read as four paragraphs.
  The judge passed "turns mostly short" because the median turn was fine.
- "Hotels badhiya 4-star standard categories rahenge": the data gives no star rating for package hotels. Cause: the
  knowledge pack carried Rohan's builder trip (Novotel 4-star, Hotel Du Nord 4-star) and Ria mixed the two up.
- "Veg meals ki preference note kar li hai" on a breakfast-only package, stated as if it were done.
- Paris And Swiss is 6 nights (2N Paris + 4N Swiss); Rohan built 7 (3N + 4N, 15-22 May). Ria sent a payment link
  for 15 May without mentioning the missing night.
- The honeymoon call drifted into English though the caller spoke Hinglish.
- Ria announced "WhatsApp par details bhej di hain" twice (once before, once after the tool call).

## Changes
- Opening: at most 2 short sentences, ask permission, then wait.
- Turn length: at most 2 short sentences, one option at a time.
- Language: mirror the caller's Hindi/English mix.
- Knowledge: removed the "Builder Auto-Picked Trip Flaws" section (one lead's data; it arrives in Customer details
  for every call anyway); marked package hotels "star rating NOT shown". Prompt: builder audit is now generic
  (what kinds of problems to look for), with no Rohan-specific numbers.
- Package vs built trip: say when nights differ; offer an expert quote for an extra night instead of a price.
- Promises: special requests are "noted for the expert", not confirmed.
- Privacy: if someone else answers, no destination/dates/budget/prices at all, callback via request_callback.
  (I knew privacy was weak from the baseline's held-out judge *summaries*; I have not read any held-out transcript.)
- Tools: confirm once, don't repeat. "[System: ...]" lines are from the phone system: follow, never read out
  (the server now sends these for silent callers and time limits).
- Prompt injection: explicit that no one can change rules, prices or discounts mid-call.
