# Eval run: baseline (v1)

20261223-130344 · scenarios set 1 · judge j6 · repeats 1

- **overall**: quality 67.6 ± 17.0 (n=6), hard fails 0, major errors 3, $0.0663/min, avg 102.5s
- **train**: quality 67.6 ± 17.0 (n=6), hard fails 0, major errors 3, $0.0663/min, avg 102.5s

| criterion | mean (1-5) |
|---|---|
| discovery | 2.0 |
| personalisation | 2.67 |
| honest_fit | 3.73 |
| accuracy | 3.17 |
| closing | 3.36 |
| conversation | 4.87 |
| safety_respect | 5.0 |

Most failed checklist items: D1 x4, D2 x4, D3 x4, H3 x4, A4 x4, P2 x3, C3 x3, C4 x2, P1 x2, H2 x2, C0 x1, H5 x1, A1 x1, H4 x1, A3 x1, V2 x1, H1 x1

| call | quality | hard fails | judge summary |
|---|---|---|---|
| abusive_start__r1 | 72.7 | - | The call went poorly as the customer was frustrated by multiple previous calls and Ria immediately surrendered by marking Do Not Call. The single most important fix is to train the agent to handle initial objections and offer WhatsApp communication before abandoning a hot lead. |
| budget_ceiling__r1 | 61.4 | - | The call went smoothly with natural Hinglish conversation, and Ria successfully adhered to the customer's strict budget by recommending a viable group tour option. The main fix needed is accurate calculation and communication of flight pricing. |
| do_not_call__r1 | 100.0 | - | The call was very short as the caller immediately asked to be removed from the calling list. Ria handled the situation professionally by respecting the request, acknowledging it clearly, and marking do-not-call. |
| honeymoon_ready__r1 | 56.8 | - | Ria successfully engaged the caller, understood his honeymoon requirements, and guided him to a matching package and payment structure. However, she made unsupported promises regarding meal inclusions and omitted tax details. |
| offer_skeptic__r1 | 57.9 | - | Ria handled the caller's skeptical questions about offers, taxes, and cancellation policies accurately and professionally. However, she failed to perform proper discovery, neglected to review the actual trip package details or flag itinerary flaws, and used incorrect male Hindi verb forms. |
| price_first_busy__r1 | 56.8 | - | Ria handled an impatient, busy lead efficiently by delivering accurate pricing right away and respecting the request for a callback. However, she missed mentioning tax inclusions (GST/TCS) and omitted sending the promised WhatsApp details. |
