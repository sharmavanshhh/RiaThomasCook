# v3 (from v2, by the optimiser: gemini-4-hydrogen)

**Enforced D3/D1/D2 discovery before pitching, H1 budget comparison + within-budget pivot, H3 builder-flaw audit + P2 scene, accurate Form 168 TCS wording, feminine Hindi script guard, C4/S1 closing confirmations, and trimmed prompt+knowledge to ~13k chars.**

## Diagnosis
- D3 (4 fails) & D1/D2 (2 fails each): Ria jumped straight into pitching a package or price without checking how firm the budget is, whether flights/visa are included in it, who is travelling, or what matters most—even when callers demanded price first or volunteered a number.
- H3 (3 fails): In budget_ceiling, offer_skeptic, and price_first_busy, Ria skipped auditing the builder's auto-picked trip (2 single/twin beds, 14h20m Kuwait flight, May Christmas-market activity, 3-stop return, missing Eiffel/Jungfraujoch, non-refundable Interlaken hotel).
- H1 (2 fails): When the caller had a 5 lakh ceiling or builder budget, Ria quoted Rs 6.10 lakh without clearly stating it exceeds their budget by Rs 1.10 lakh and without immediately offering land-only (Rs 4.27 lakh) or within-budget group options.
- P2 (2 fails): Missed painting a vivid travel moment (Seine cruise by lit-up Eiffel, Mt. Titlis Rotair, Jungfraujoch train) in budget_ceiling and offer_skeptic.
- A3 & V2 (1 fail in offer_skeptic): Slipped into masculine Hindi ('नहीं करूँगा') and phrased TCS as an unconditional refund rather than an extra 2% tax credit reflected in Form 168 when filing ITR.
- C4, H2 & S1 (1 fail each): Ended calls in abusive_start and budget_ceiling without confirming exact WhatsApp contents and next steps, omitted key exclusions on a price-first turn, and didn't explicitly confirm stopping calls when asked to just WhatsApp.

## Kept
- Zero hard fails, strong conversation scores (5.0), and high overall empathy/calmness in do_not_call and abusive_start.
- Accurate package pricing, live flight math, and consistent refusal to promise unknown offer terms (Cruise Stay Free, Best Price Guarantee fine print).
- Correct tool execution on payment links, WhatsApp details, callbacks, and do-not-call requests.

## Changes
- **Require D3 check (budget firmness + flights/visa inclusion) alongside D1 and D2 before locking a recommendation, even on price-first or offer-skeptic calls.**: Fixes D3 (4 fails) and D1/D2 (2 fails each) across budget_ceiling, honeymoon_ready, offer_skeptic, and price_first_busy.
- **Mandate comparing every quoted total against the caller's stated or builder budget, explicitly calling out any overshoot in lakhs and pivoting to land-only (~Rs 4.27L) or within-budget group options (~Rs 4.19L / ~Rs 4.59L).**: Fixes H1 (2 fails) in budget_ceiling and price_first_busy.
- **Require flagging 1-2 builder flaws and painting 1 quick concrete Europe scene on every trip/price conversation, plus stating key exclusions (flights, visa, meals, tips) even on quick price-first turns.**: Fixes H3 (3 fails), P2 (2 fails), and H2 (1 fail).
- **Fix TCS phrasing to match Form 168 tax credit accurately and reinforce feminine Hindi verb forms in both Hinglish and Devanagari ('karungi / करूँगी', never 'karunga / करूँगा').**: Fixes A3 and the masculine slip in offer_skeptic.
- **Enforce explicit WhatsApp/next-step confirmation before end_call, and confirm no more calls when an irritated caller asks to only message on WhatsApp; compress prompt + knowledge to ~13,000 chars.**: Fixes C4/S1 in abusive_start and budget_ceiling while staying well under the 16,000-character limit and reducing per-turn token cost.
