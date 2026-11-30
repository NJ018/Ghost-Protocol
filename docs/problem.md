# Problem framing

Version 1 covers one thing: a customer buying motor insurance for a new private car for the first time, online. Renewals, status updates and claims come later and are listed at the end as parked problems.

## Context

We are building for a fictional insurer that sells motor insurance to individual customers in India, either online or through staff who help customers apply. The challenge brief leaves the sector open. We chose motor insurance for private cars and list the rules we assume because of that choice in the assumptions section below.

All customers, documents, car models, plans and own-damage rates in this project are synthetic. Where we use a real figure, such as the third-party premium rates or the depreciation slab for a new car, the sources section says where it came from.

## How we label what we know

| Label | Meaning |
|---|---|
| Given | Stated in the challenge brief |
| Researched | Backed by a source we found and list below |
| Assumption | A condition we chose for this exercise |
| Hypothesis | Something we think is true but have not tested |

## Candidate problems

| # | Problem | Who feels it | Status |
|---|---|---|---|
| 1 | Buying a first policy for a new car is slow and confusing: details are retyped from the invoice, checks wait for a person, the price comes with no breakdown, and the plans are hard to compare | New car buyers, ops staff who verify documents | Selected for v1 |
| 2 | Renewing a lapsed policy, or switching from another insurer, means sending the same documents again and waiting for a vehicle inspection | Customers with a lapsed policy, surveyors | Parked |
| 3 | After applying, customers don't know where their application stands, and requests for more information are written in jargon | Customers waiting on an application, support staff | Parked |

## Problem 1 (selected): first-time onboarding for a new car

### What happens today

This is the journey we assume, based on the brief's typical steps and how motor insurance is usually sold online:

1. The customer buys a car and gets a sales invoice from the dealer. A brand-new car has no registration certificate (RC) yet.
2. They open an insurer's website and fill in a long form. Most of it (model, variant, engine size, chassis number, ex-showroom price) is already printed on the invoice, but they type it in again.
3. They upload the invoice and an ID proof, then wait for someone to check them.
4. They get a single premium figure. They can't see how the car's price turned into that number.
5. They have to choose between plans and add-ons with names like "zero depreciation" or "return to invoice" without knowing what those cover.

### Who is affected

- New car buyers taking out their first policy with us
- Ops staff who check that the documents match the application
- Support staff who answer "what does this add-on mean?" and "why is my premium this much?"

### Why it matters

- Given: the brief's journey includes collecting customer information, reviewing documents and deciding whether the customer can proceed. Every one of those steps happens in this flow.
- Researched: in Signicat's survey of European consumers, 68% said they had abandoned a financial product application during onboarding in 2022, and 38% said they gave up because they didn't have the right identity credentials. This is European financial services in general, not Indian motor insurance, so we treat it only as a sign that onboarding drop-off is a real problem.
- Hypothesis: most of the time a new customer spends goes into typing details that are already on the invoice.
- Hypothesis: typos in the chassis number or owner name are caught late, if at all, and cause rework when a claim is made.
- Hypothesis: customers trust a quote more when they can see how it was calculated from the ex-showroom price.
- Hypothesis: customers pick add-ons they don't need, or skip ones they do, because the terms are unclear.

### Problem statement

New car buyers spend too long getting their first motor policy because they retype details that are already on their invoice, wait for someone to check their documents, receive a price with no explanation, and have to choose between plans they don't understand. We want a customer with clean documents to get from starting the application to a quote they understand in under 10 minutes, and to choose a plan that matches what they actually need.

The 10-minute figure is a target we set ourselves, not something we measured.

### What would show it's working

| Measure | Can we test it in the hackathon? |
|---|---|
| Fields the customer has to correct after auto-fill | Yes, on synthetic invoices with known correct values |
| Share of clean applications that pass checks without a person | Yes, on synthetic cases |
| Time from start to quote | Roughly, by timing our own runs |
| Drop-off at each step | No, needs real users |
| Share of customers who keep a recommended plan | No, needs real users |

### What we don't know yet

- How long manual document checks take at a real insurer.
- Whether customers trust fields filled in by AI, or re-check every one anyway.
- Whether customers see plan recommendations as helpful or as upselling.
- Real own-damage rates and add-on prices, which differ between insurers. Ours are made up.

With more time we would interview 5 to 10 people who bought a car in the last year and 2 or 3 ops staff, and run a usability test of the flow with real users before measuring drop-off.

### In scope for v1

- Basic details, invoice upload with chassis number, ID upload
- AI reading the invoice and ID to fill in the form, with the customer confirming every field
- Rule checks on names, chassis number, price and invoice date
- A premium calculated from the ex-showroom price, shown with its breakdown
- Plan recommendations based on what the customer says they need, from a catalogue of plans we define
- A custom plan where the customer chooses the cover amount, add-ons and deductible
- An ops review screen for flagged applications
- Simulated policy issue

### Out of scope for v1

- Two-wheelers, used cars and commercial vehicles
- Renewals, switching insurer and vehicle inspection (problem 2)
- WhatsApp or SMS updates (problem 3)
- Claims, because a claim happens after onboarding is finished
- Real KYC, payment and policy systems

## Problem 2 (parked): renewal after a lapse, or switching insurer

- Who: customers whose policy has lapsed or who are moving to us from another insurer, and the surveyors who inspect vehicles.
- Why it matters: the customer has to send documents again, and if the policy has lapsed they often need a vehicle inspection before cover starts. The car is uninsured while they wait.
- Evidence: Assumption that a policy lapsed beyond a set number of days needs an inspection. Hypothesis that most inspection delays come from blurry or incomplete photos rather than real damage.
- Why we parked it: checking vehicle photos with a vision model is harder to make reliable in the time we have, and we would need realistic synthetic photos of damaged and undamaged cars. Also, renewing with the same insurer isn't really onboarding, although switching to us is.
- Next steps: reuse the v1 document reader for the previous policy and RC, add a guided photo capture (front, rear, both sides, odometer, number plate) with AI checking each photo, and interview surveyors about why photo sets get rejected.

## Problem 3 (parked): status updates and unclear requests

- Who: customers waiting on an application, and support staff answering status calls.
- Why it matters: when customers don't hear back, they call support or apply elsewhere. When they're asked for more information in jargon, they send the wrong thing.
- Evidence: Given, the brief says the customer receives "an outcome or a request for further action". Hypothesis that a large share of support contacts during onboarding are about status.
- Why we parked it: it depends on the application statuses and reason codes that v1 creates, so it makes sense after v1. Sending WhatsApp or SMS messages needs outside services we could only simulate.
- Next steps: use v1's reason codes to generate plain messages in English and Hindi, log them as simulated WhatsApp and SMS messages, and add a status page. Claim tracking would come after that, once a policy is active.

## Assumptions

| # | Assumption | Type |
|---|---|---|
| A1 | Customers are individuals insuring a new private car. No two-wheelers, used cars or commercial vehicles in v1 | Assumption |
| A2 | A brand-new car has no RC yet, so the dealer's sales invoice is the main vehicle document | Assumption |
| A3 | The chassis number is a 17-character VIN that doesn't use the letters I, O or Q | Assumption |
| A4 | A new-car policy is sold as 1 year of own-damage cover plus 3 years of third-party cover, paid upfront | Assumption, verify |
| A5 | Third-party premiums are the government-notified rates for 3 years: ₹6,521 up to 1000cc, ₹10,640 for 1001–1500cc and ₹24,596 above 1500cc | Researched (2022 rates, check for revisions) |
| A6 | Insured declared value (IDV) for a car under 6 months old is the ex-showroom price minus 5% | Researched |
| A7 | The customer can choose an IDV between 90% and 110% of the standard IDV | Assumption (our insurer's rule) |
| A8 | Own-damage rates, add-on prices, deductible discounts and the personal accident price are made up for this exercise | Assumption |
| A9 | Every plan includes personal accident cover for the owner-driver | Assumption, verify |
| A10 | GST of 18% applies to the whole premium | Assumption, verify |
| A11 | Cities fall into Zone A (large metros) or Zone B (everywhere else) for own-damage rates | Assumption (our list) |
| A12 | The ex-showroom price on the invoice must be within 5% of our price list for that model and variant | Assumption |
| A13 | An invoice dated within the last 30 days counts as a new car | Assumption |
| A14 | KYC is one government ID image. We keep only the last 4 digits of the ID number. Real KYC checks are simulated | Assumption |

## Sources

Checked on 30 November 2026.

- Signicat survey via The Fintech Times, "68% of European Consumers Abandon Financial Applications During Onboarding": https://thefintechtimes.com/68-of-european-consumers-abandon-financial-applications-during-onboarding-finds-signicat/
- Third-party premium rates, single-year and three-year, CarDekho: https://www.cardekho.com/india-car-news/govt-to-increase-third-party-car-insurance-premium-from-june-29135.htm
- Third-party rates notified by the Ministry of Road Transport and Highways in consultation with IRDAI, The Tribune: https://www.tribuneindia.com/news/business/third-party-motor-insurance-premium-to-go-up-from-june-1-398558
- Depreciation slabs for IDV (5% up to 6 months), Zurich Kotak: https://www.zurichkotak.com/knowledge-center/car-insurance/vehicle-depreciation-rates
- IDV depreciation chart with worked example, Tally Solutions: https://tallysolutions.com/accounting/idv-depreciation-chart-practical-guide-for-business-success/