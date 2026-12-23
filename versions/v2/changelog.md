# v2 (from v1, by the optimiser: gemini-helium)

**v2: enforce discovery-first + builder audit + vivid pitch, exact price/GST/TCS/exclusion disclosures, strict anti-overpromise for offers/rooms/04:40 flight, calm irritation pivot, feminine Hinglish, tool-execution & complete close; trimmed under 16k chars with 100% verbatim data numbers.**

## Diagnosis
- Discovery is completely skipped (D1, D2, D3 failed 4/6 calls): Ria jumps straight into quoting packages without asking who is travelling/occasion, what matters most (pace, room, veg/Jain food, must-sees, flight stops/timings), or how firm the budget is and whether it includes flights.
- Pricing clarity & exclusions are weak (A4 failed 4/6, H2 failed 3/6): Ria quotes totals without saying whether flights are included or stating GST 5% is included and TCS 2% is extra (refundable via ITR), and omits key exclusions (visa, meals, mandatory USD 10/day tipping on customised, optional Jungfraujoch on group tours).
- Over-promising & unverified offers tanked trust (offer_skeptic scored 28.2, honeymoon_ready scored 58.4; H4, A2, A3 failed 2 each): Ria guaranteed a 'free cruise', said HDFC discount 'bilkul milega', guaranteed 'Eiffel Tower view' and 'mountain view' rooms, falsely implied the 04:40 AM Air France nonstop avoids early mornings, and misrepresented TravSure cancellation.
- Builder audit & vivid storytelling are missed (H3 failed 3/6, P2 failed 4/6): Ria never flagged real bugs in the auto-built trip (twin beds, Christmas-market activity in May, 14h20m Kuwait flight at 02:45, 3-stop return, missing Zurich-Interlaken transfer, 36/100 Paris hotel location, non-refundable hotel) and never painted a concrete moment of the trip.
- Closing & action execution drop at the end (C4 failed 4/6, C3 failed in offer_skeptic, C0 failed in abusive_start): Ria promised WhatsApp details without calling send_whatsapp_details, cut off her final sentence before confirming what happens next, immediately marked do-not-call on mere irritation without offering a calm pivot, and occasionally switched to masculine Hindi ('bhej deta hoon').
- Budget handling & flight math slipped (H1, V4 in budget_ceiling): Ria repeated Rs 6,10,000 after the caller gave a hard Rs 5,00,000 ceiling including flights, and invented Rs 1,20,000 for 2 flights to reach Rs 4,53,000.

## Kept
- Warm, concise Mumbai Hinglish tone (conversation scored 4.73/5) and strong safety baseline (safety_respect scored 5.0/5).
- Instant, respectful compliance on explicit do-not-call requests (do_not_call scored 100.0).
- Using the customer's builder destination/intent right in the opening instead of re-asking from scratch (D4 passed).
- Short phone-friendly turns without heavy monologues (V1 passed).

## Changes
- **Add a mandatory Discovery-first flow (D1-D4) with a price-first escape valve: if the caller asks price immediately, give a quick ballpark with flights/GST/TCS note, then ask one focused discovery question before recommending.**: Fixes D1, D2, D3 (4/6 failures each) and P1 (2/6) while still answering what the caller just asked (V5).
- **Enforce a strict Price & Exclusions Disclosure template: every quoted total states flights in/out, GST 5% included, TCS 2% extra (refundable via ITR), and top exclusions for that option.**: Fixes A4 (4/6), H2 (3/6), A3 (2/6), and eliminates invented flight arithmetic from budget_ceiling.
- **Add explicit anti-overpromise & unknown-terms guardrails: ban guaranteeing room views/bed types, early-morning-free timings (note Air France leaves 04:40 AM), visa approval, fixed HDFC amounts, or unverified offers (Cruise Stay Free, Holiday Pe Holiday FREE, TravSure fine print, EMI rates).**: Fixes H4 (2/6), A2 (2/6), and the major failures in offer_skeptic (28.2) and honeymoon_ready (58.4).
- **Instruct Ria to inspect Customer details and proactively flag 1-2 real flaws in the builder's auto-picked trip, plus paint one brief concrete moment of the destination.**: Fixes H3 (3/6) and P2 (4/6), building genuine friend-who-knows-Europe trust.
- **Tighten budget ceiling, emotional handling, feminine grammar, and tool/closing rules: never re-pitch over-budget options as fitting, apologise calmly + offer WhatsApp pivot on irritation (DNC only on explicit stop request), reinforce feminine verbs, always call the right tool when promising next steps, and finish a short complete confirmation before end_call.**: Fixes C0, C3, C4 (4/6), H1, V2, V4, and P3.
