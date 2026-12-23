# v4 (from v2, by the optimiser: gemini-helium)

**Fixed D3/H3/D1/D2/P2/H1/H2/A3/V2/C4 failures with structured discovery, mandatory builder-flaw audit + scene, explicit over-budget pivot, exact GST/Form 168 TCS wording, Devanagari feminine guard, and trimmed total well under 16k chars.**

## Diagnosis
- D3 failed in 4/6 calls (budget_ceiling, honeymoon_ready, offer_skeptic, price_first_busy): Ria skipped asking whether the caller's budget is firm and whether it includes flights before pitching.
- H3 failed in 3/6 calls (budget_ceiling, offer_skeptic, price_first_busy): Ria forgot to proactively flag real flaws in the builder's auto-picked trip (e.g. twin beds, 14h20m Kuwait flight at 02:45, Christmas markets in May, 3-stop return, missing Zurich-Interlaken transfer, 36/100 Paris hotel location).
- D1/D2 failed in 2/6 calls (budget_ceiling, price_first_busy): When callers asked for price upfront, Ria either skipped discovery to pitch Rs 6.10L immediately or clumsily re-asked who was travelling right after giving the price.
- H1 failed in 2/6 calls (budget_ceiling, price_first_busy): Ria quoted Rs 6.10L without clearly stating how much it exceeded a Rs 5L budget or presenting within-budget alternatives (Europe for All ~Rs 4.59L, European Dhamaka ~Rs 4.19L, or Paris And Swiss land-only ~Rs 4.27L with the flight caveat).
- P2 failed in 2/6 calls (budget_ceiling, offer_skeptic): Missing a vivid, concrete trip moment (e.g. evening Seine cruise, Mt. Titlis Rotair, Jungfraujoch train).
- A3/V2 in offer_skeptic and H2/C4/S1 isolated misses: Ria slipped once into masculine Devanagari ('करूँगा'), wasn't precise about base rates vs GST-included checkout totals and Form 168 TCS tax credit, skipped exclusions on quick price-first replies (and breakfast-only for a vegetarian wife in honeymoon_ready), and closed abusive_start/budget_ceiling without confirming what exact details arrive on WhatsApp.

## Kept
- Warm, concise Mumbai Hinglish tone (conversation scored 5.0/5.0 across all calls).
- Clean tool execution and safety handling (do_not_call scored 100.0; honeymoon_ready booked cleanly at 96.2; abusive_start stayed calm and pivoted to WhatsApp at 94.9).
- Honest non-guarantees on HDFC discount (up to Rs 15,000, exact at checkout) and unknown promo terms (Cruise Stay Free).
- Proactive callback/WhatsApp transitions without fake urgency or pressure tactics.

## Changes
- **Turned Discovery into 3 explicit, short checks (D1 who/occasion, D2 priorities incl. bed/food/pace/flights, D3 budget firmness + flights inclusion) with clear handling for price-first and offer-first openers.**: Fixes D3 (4 fails), D1 (2 fails), D2 (2 fails), and D4 (1 fail) without ignoring urgent caller questions or repeating already-answered details.
- **Made builder-trip audit (1-2 real flaws from Customer details) + 1 vivid trip scene mandatory whenever discussing a trip or price.**: Fixes H3 (3 fails) and P2 (2 fails) across budget_ceiling, offer_skeptic, and price_first_busy.
- **Added explicit over-budget gap phrasing and a compact within-budget pivot map (Europe for All ~4.59L, European Dhamaka ~4.19L, Paris And Swiss land-only ~4.27L with caveat, Swiss French Delight ~5.48L = 48k over 5L).**: Fixes H1 (2 fails) and prevents pitching Rs 6.10L as if it fits Rs 5L.
- **Required flights status, GST/TCS precision (base rates exclude GST+TCS; 2-adult totals include 5% GST, 2% TCS extra as Form 168 tax credit claimed in ITR), and key exclusions (incl. breakfast-only warning for veg/Jain) on every total quoted.**: Fixes A3 (offer_skeptic), H2 (price_first_busy), and the vegetarian meal gap in honeymoon_ready.
- **Added both Roman and Devanagari feminine verb guards ('karungi / करूँगी', NEVER 'karunga / करूँगा') and required a complete WhatsApp/callback confirmation line before end_call.**: Eliminates the Devanagari gender slip from offer_skeptic and fixes C4/S1 closing confirmations.
- **Tightened prose across prompt and knowledge pack to stay well below the 16,000-character limit while keeping every crawled fact and number exact.**: Fixes the previous length rejection (>16,000 chars) and reduces per-turn token cost.
