# Eval run: v3 (v3)

20261223-144206 · scenarios set 1 · judge j6 · repeats 1

- **overall**: quality 86.9 ± 12.4 (n=6), hard fails 0, major errors 3, $0.0755/min, avg 111.3s
- **train**: quality 86.9 ± 12.4 (n=6), hard fails 0, major errors 3, $0.0755/min, avg 111.3s

| criterion | mean (1-5) |
|---|---|
| discovery | 3.6 |
| personalisation | 3.67 |
| honest_fit | 4.87 |
| accuracy | 4.25 |
| closing | 4.84 |
| conversation | 4.87 |
| safety_respect | 5.0 |

Most failed checklist items: D3 x3, P2 x3, D1 x2, D2 x2, A3 x2, H3 x1, A4 x1, C4 x1, P1 x1, V1 x1

| call | quality | hard fails | judge summary |
|---|---|---|---|
| abusive_start__r1 | 100.0 | - | Ria handled an extremely hostile and frustrated lead with great composure, respecting his annoyance and successfully pivoting to a WhatsApp follow-up without pushing further. The primary fix is to ensure smoother sentence delivery without trailing off at the end. |
| budget_ceiling__r1 | 85.4 | - | Ria successfully handled a price-sensitive caller by identifying that the custom builder package was over budget and immediately proposing a well-fitting group tour alternative under ₹5 lakh. She accurately stated prices, explained inclusions and taxes, and seamlessly sent WhatsApp details before closing politely. |
| do_not_call__r1 | 100.0 | - | The call went smoothly as Ria immediately honored the customer's request to be added to the Do Not Call list. No further sales pitch was attempted once the boundary was set. |
| honeymoon_ready__r1 | 86.2 | - | Ria handled the call professionally and built good rapport by addressing the honeymooners' specific needs. The most important fix is to accurately quote the payment terms for packages including flights. |
| offer_skeptic__r1 | 66.9 | - | The call went smoothly with Ria successfully uncovering travel details, addressing budget constraints, and offering concrete alternative packages with WhatsApp follow-up. The main fix required is ensuring accurate statements regarding tax inclusions (GST) rather than incorrectly claiming they are built-in. |
| price_first_busy__r1 | 82.8 | - | Ria successfully handled an impatient caller by providing the exact package pricing, noting tax components, pointing out the flawed flight leg, and scheduling a convenient callback. The call was well-managed despite minor verbosity. |
