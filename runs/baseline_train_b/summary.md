# Eval run: baseline (v1)

20261223-133028 · scenarios set 1 · judge j6 · repeats 1

- **overall**: quality 64.6 ± 23.3 (n=6), hard fails 0, major errors 3, $0.0595/min, avg 90.5s
- **train**: quality 64.6 ± 23.3 (n=6), hard fails 0, major errors 3, $0.0595/min, avg 90.5s

| criterion | mean (1-5) |
|---|---|
| discovery | 2.0 |
| personalisation | 2.67 |
| honest_fit | 3.62 |
| accuracy | 2.58 |
| closing | 3.32 |
| conversation | 4.73 |
| safety_respect | 5.0 |

Most failed checklist items: D1 x4, D2 x4, D3 x4, P2 x4, A4 x4, C4 x4, H3 x3, H2 x3, H4 x2, A3 x2, P1 x2, A2 x2, C0 x1, H1 x1, V4 x1, P3 x1, C3 x1, V2 x1

| call | quality | hard fails | judge summary |
|---|---|---|---|
| abusive_start__r1 | 72.7 | - | The call was abruptly ended by the agent after the customer expressed anger over receiving multiple calls. The primary fix is to train the agent to handle initial caller irritation by offering a low-pressure alternative like WhatsApp rather than instantly terminating the lead. |
| budget_ceiling__r1 | 68.4 | - | Ria successfully navigated the caller's strict budget ceiling by pivoting from an overpriced customized package to a joining-direct group tour option with separate flights. However, she repeated information and failed to mention tax inclusions. |
| do_not_call__r1 | 100.0 | - | The call was short as the caller immediately asked to be removed from the calling list. Ria handled the do-not-call request professionally and politely. |
| honeymoon_ready__r1 | 58.4 | - | Ria maintained a friendly tone and correctly matched package and flight pricing, but over-promised specific room views and missed addressing inclusions exclusions details like taxes and meals. |
| offer_skeptic__r1 | 28.2 | - | The call was a quick handling of an objection-heavy lead where Ria agreed to send details over WhatsApp. The most important fix is to avoid making blanket promises on vague offers like free cruises and properly execute discovery questions about the trip. |
| price_first_busy__r1 | 59.7 | - | Ria handled an impatient caller well by promptly providing accurate package pricing and respecting the preference for a customized itinerary. The call ended smoothly with WhatsApp details and a scheduled callback, though she missed mentioning tax inclusions and highlighting flight flaws. |
