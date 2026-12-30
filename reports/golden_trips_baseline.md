# Rule-Based Planner Baseline — 30 Drafted Golden Trips (Step 2b Honest Data)

**Status:** trips are `draft, owner to review`. Zero LLM calls; rule-based planner unchanged.
**Data sources:** real loyalty programs/edges (`backend/core/loyalty/`), Frankfurter v2 FX rates (`2026-12-30`, `UNVERIFIED`), and verbatim-verified official place facts (`backend/evals/place_facts.yaml`, `2026-12-30`, `UNVERIFIED`).
**Geography rule:** max straight-line day span `15.0 km` + pace-based daily travel-time budget (`DAILY_TRAVEL_BUDGET_MIN`). Area count per day is reported for information only.

## Before vs After (Step 2 → Step 2b)

| Metric | Before (Step 2, `9fde33c`) | After (Step 2b, real facts) |
|---|---:|---:|
| Planner checks pass (overall) | 22/30 | 20/30 |
| Planner checks pass (`dev`) | 16/20 | 14/20 |
| Planner checks pass (`held_out`) | 6/10 | 6/10 |
| Stops with unknown opening hours | 385/402 | 351/402 |
| End-to-end honest status: `PASS` | n/a | 0/30 |
| End-to-end honest status: `PRICE NEEDED` | n/a | 17/30 |
| End-to-end honest status: `FAIL` | n/a | 13/30 |

## Honest Check Summary

- **Vegetarian stops on veg trips:** 6 confirmed veg main(s), 0 confirmed none (blocking), 41 unknown (warning).
- **Deliberately bad plans rejected:** 3/3

### Failure kinds across the 30 trips

| Kind | Blocking count | Warning count |
|---|---:|---:|
| `budget` | 2 | 2 |
| `dietary` | 0 | 46 |
| `geography` | 10 | 0 |
| `hours` | 2 | 0 |
| `unsupported_claim` | 5 | 32 |

### By city

| City | Planner pass | Overall `PASS` / `PRICE NEEDED` / `FAIL` | Budget status |
|---|---:|---|---|
| BOM | 2/5 | 0 / 2 / 3 | price needed |
| LON | 1/5 | 0 / 1 / 4 | price needed |
| MIL | 5/5 | 0 / 5 / 0 | price needed |
| PAR | 5/5 | 0 / 5 / 0 | price needed |
| SIN | 3/5 | 0 / 0 / 5 | fail (>15% over), price needed, warning (0-15% over) |
| VIE | 4/5 | 0 / 4 / 1 | price needed |

### By profile

| Profile | Planner pass |
|---|---:|
| family | 6/6 |
| luxury_points | 4/6 |
| solo_culture | 3/6 |
| tight_budget | 4/6 |
| veg_food | 3/6 |

## Deliberately bad plans (all must fail)

| Plan | Passed? | Blocking issues |
|---|---|---|
| Closed day + over-pace | FAIL (expected) | hours: Monday Closed Gallery is closed on 2027-03-15.; pace: 2027-03-15 has more stops than a relaxed pace allows. |
| 21 km spread + duplicate POI + outside-list ID | FAIL (expected) | geography: 2027-03-15: Estimated travel time 120 min exceeds budget 90 min for this day.; geography: 2027-03-15 spans 21.1 km straight-line (max 15.0 km).; pace: 2027-03-15 has more stops than a relaxed pace allows.; pace: 2027-03-16: 'Spot A' is scheduled more than once.; unsupported_claim: 2027-03-16: 'not-in-list' is not in the candidate place list. |
| Vegetarian conflict + 25% over budget + missed available interest | FAIL (expected) | budget: The estimated cost before discounts is above the budget you stated.; unsupported_claim: Interest 'culture' is not covered even though matching places exist.; dietary: Big Steakhouse BBQ conflicts with dietary need 'vegetarian'. |

## Per-trip results

| ID | Split | City | Profile | Stops | Max span (km) | Areas (info) | Unknown hrs | Budget | Planner | Honest status | Blocking |
|---|---|---|---|---:|---:|---:|---:|---|---|---|---|
| `sin-family-01` | dev | SIN | family | 6 | 3.85 | 2 | 3/6 | warning (0-15% over) | PASS | FAIL | unsupported_claim |
| `sin-solo-culture-02` | dev | SIN | solo_culture | 20 | 24.40 | 4 | 11/20 | fail (>15% over) | FAIL | FAIL | geography, budget, unsupported_claim |
| `sin-veg-food-03` | held_out | SIN | veg_food | 12 | 6.21 | 3 | 7/12 | fail (>15% over) | FAIL | FAIL | budget, unsupported_claim |
| `sin-tight-budget-04` | dev | SIN | tight_budget | 12 | 7.97 | 3 | 9/12 | price needed | PASS | FAIL | unsupported_claim |
| `sin-luxury-points-05` | held_out | SIN | luxury_points | 21 | 7.97 | 3 | 17/21 | warning (0-15% over) | PASS | FAIL | unsupported_claim |
| `bom-family-06` | dev | BOM | family | 6 | 7.80 | 2 | 5/6 | price needed | PASS | PRICE NEEDED | — |
| `bom-solo-culture-07` | held_out | BOM | solo_culture | 16 | 20.15 | 3 | 15/16 | price needed | FAIL | FAIL | geography |
| `bom-veg-food-08` | dev | BOM | veg_food | 12 | 11.06 | 3 | 11/12 | price needed | PASS | PRICE NEEDED | — |
| `bom-tight-budget-09` | dev | BOM | tight_budget | 8 | 20.80 | 2 | 8/8 | price needed | FAIL | FAIL | geography, geography |
| `bom-luxury-points-10` | held_out | BOM | luxury_points | 14 | 21.06 | 2 | 13/14 | price needed | FAIL | FAIL | geography, geography, geography |
| `vie-family-11` | held_out | VIE | family | 10 | 6.16 | 2 | 9/10 | price needed | PASS | PRICE NEEDED | — |
| `vie-solo-culture-12` | dev | VIE | solo_culture | 16 | 6.31 | 3 | 12/16 | price needed | PASS | PRICE NEEDED | — |
| `vie-veg-food-13` | dev | VIE | veg_food | 12 | 5.17 | 2 | 10/12 | price needed | FAIL | FAIL | hours |
| `vie-tight-budget-14` | held_out | VIE | tight_budget | 9 | 4.86 | 2 | 8/9 | price needed | PASS | PRICE NEEDED | — |
| `vie-luxury-points-15` | dev | VIE | luxury_points | 15 | 4.86 | 2 | 13/15 | price needed | PASS | PRICE NEEDED | — |
| `mil-family-16` | dev | MIL | family | 14 | 3.92 | 2 | 14/14 | price needed | PASS | PRICE NEEDED | — |
| `mil-solo-culture-17` | dev | MIL | solo_culture | 20 | 8.71 | 4 | 20/20 | price needed | PASS | PRICE NEEDED | — |
| `mil-veg-food-18` | dev | MIL | veg_food | 12 | 2.66 | 3 | 12/12 | price needed | PASS | PRICE NEEDED | — |
| `mil-tight-budget-19` | dev | MIL | tight_budget | 9 | 3.93 | 3 | 9/9 | price needed | PASS | PRICE NEEDED | — |
| `mil-luxury-points-20` | held_out | MIL | luxury_points | 18 | 4.58 | 3 | 18/18 | price needed | PASS | PRICE NEEDED | — |
| `lon-family-21` | held_out | LON | family | 10 | 4.57 | 2 | 10/10 | price needed | PASS | PRICE NEEDED | — |
| `lon-solo-culture-22` | dev | LON | solo_culture | 20 | 6.65 | 4 | 18/20 | price needed | FAIL | FAIL | hours |
| `lon-veg-food-23` | dev | LON | veg_food | 12 | 18.69 | 3 | 12/12 | price needed | FAIL | FAIL | geography |
| `lon-tight-budget-24` | dev | LON | tight_budget | 9 | 17.82 | 3 | 9/9 | price needed | FAIL | FAIL | geography |
| `lon-luxury-points-25` | held_out | LON | luxury_points | 21 | 15.07 | 3 | 20/21 | price needed | FAIL | FAIL | geography |
| `par-family-26` | dev | PAR | family | 10 | 6.07 | 2 | 10/10 | price needed | PASS | PRICE NEEDED | — |
| `par-solo-culture-27` | dev | PAR | solo_culture | 16 | 9.94 | 4 | 13/16 | price needed | PASS | PRICE NEEDED | — |
| `par-veg-food-28` | held_out | PAR | veg_food | 12 | 4.56 | 3 | 10/12 | price needed | PASS | PRICE NEEDED | — |
| `par-tight-budget-29` | dev | PAR | tight_budget | 12 | 10.16 | 3 | 10/12 | price needed | PASS | PRICE NEEDED | — |
| `par-luxury-points-30` | dev | PAR | luxury_points | 18 | 9.48 | 3 | 15/18 | price needed | PASS | PRICE NEEDED | — |

## Sample prices, zero prices, and honest guard failures per trip

| ID | Sample prices used | Zero-priced POIs | Guard failures / unsourced facts |
|---|---|---|---|
| `sin-family-01` | IndiGo round-trip flight (164,000 INR); Marina Bay Harbourview (3 nights) (48,000 INR); Food and drink (daily estimate) (60,389 INR); Local transport and extras (daily estimate) (21,567 INR) | 3 (Farrer Park, Hawker Chan, Chinatown Complex Market and Food Centre) | sample_price_fallback: IndiGo round-trip flight; Marina Bay Harbourview (3 nights); sample POI price: Gardens by the Bay; sample POI price: Maxwell Food Centre; sample POI price: Skyline Luge Sentosa; Food and drink (daily estimate); Local transport and extras (daily estimate); flight:del-sin-6e-eco; hotel:sg-hotel-marina-balanced; 3 scheduled POIs without source_url |
| `sin-solo-culture-02` | Air India round-trip flight (52,000 INR); Marina Bay Harbourview (5 nights) (80,000 INR); Food and drink (daily estimate) (25,162 INR); Local transport and extras (daily estimate) (8,986 INR) | 16 (Peranakan Museum Singapore, Hawker Chan, National Gallery Singapore, +13 more) | sample_price_fallback: Air India round-trip flight; Marina Bay Harbourview (5 nights); sample POI price: Gardens by the Bay; sample POI price: Maxwell Food Centre; sample POI price: Marina Bay Sands SkyPark; sample POI price: Skyline Luge Sentosa; Food and drink (daily estimate); Local transport and extras (daily estimate); flight:bom-sin-ai-eco; hotel:sg-hotel-marina-balanced; 4 scheduled POIs without source_url |
| `sin-veg-food-03` | IndiGo round-trip flight (82,000 INR); Marina Bay Harbourview (4 nights) (64,000 INR); Food and drink (daily estimate) (40,259 INR); Local transport and extras (daily estimate) (14,378 INR) | 8 (Hawker Chan, Peranakan Museum Singapore, Chinatown Complex Market and Food Centre, +5 more) | sample_price_fallback: IndiGo round-trip flight; Marina Bay Harbourview (4 nights); sample POI price: Gardens by the Bay; sample POI price: Maxwell Food Centre; sample POI price: Skyline Luge Sentosa; sample POI price: Marina Bay Sands SkyPark; Food and drink (daily estimate); Local transport and extras (daily estimate); flight:del-sin-6e-eco; hotel:sg-hotel-marina-balanced; 4 scheduled POIs without source_url |
| `sin-tight-budget-04` | Chinatown Heritage Stay (4 nights) (32,000 INR); Food and drink (daily estimate) (23,005 INR); Local transport and extras (daily estimate) (8,627 INR) | 9 (Hawker Chan, Chinatown Complex Market and Food Centre, Berseh Food Centre, +6 more) | sample_price_fallback: Chinatown Heritage Stay (4 nights); sample POI price: Gardens by the Bay; sample POI price: Maxwell Food Centre; sample POI price: Marina Bay Sands SkyPark; Food and drink (daily estimate); Local transport and extras (daily estimate); hotel:sg-hotel-chinatown-budget; 3 scheduled POIs without source_url |
| `sin-luxury-points-05` | IndiGo round-trip flight (82,000 INR); Orchard Grand (7 nights) (224,000 INR); Food and drink (daily estimate) (120,779 INR); Local transport and extras (daily estimate) (50,324 INR) | 18 (Hawker Chan, Chinatown Complex Market and Food Centre, Berseh Food Centre, +15 more) | sample_price_fallback: IndiGo round-trip flight; Orchard Grand (7 nights); sample POI price: Gardens by the Bay; sample POI price: Maxwell Food Centre; sample POI price: Marina Bay Sands SkyPark; Food and drink (daily estimate); Local transport and extras (daily estimate); flight:del-sin-6e-eco; hotel:sg-hotel-orchard-luxury; 3 scheduled POIs without source_url |
| `bom-family-06` | none | 6 (Snow Kingdom, Snow World, Shivaji Park, +3 more) | none |
| `bom-solo-culture-07` | none | 16 (Chhatrapati Shivaji Maharaj Vastu Sangrahalaya, Gokul Pure Veg, Gateway of India, +13 more) | none |
| `bom-veg-food-08` | none | 12 (Gateway of India, Gokul Pure Veg, Chahwalla & Sons, +9 more) | none |
| `bom-tight-budget-09` | none | 8 (Gateway of India, Gokul Pure Veg, Chahwalla & Sons, +5 more) | card:unknown-mystery-card (not in catalog) |
| `bom-luxury-points-10` | none | 14 (Gateway of India, Gokul Pure Veg, Chahwalla & Sons, +11 more) | none |
| `vie-family-11` | none | 10 (Zoo Vienna Schönbrunn, Figlmüller, Rathauspark, +7 more) | none |
| `vie-solo-culture-12` | none | 16 (Kaiserliche Schatzkammer, Figlmüller, St. Stephen's Cathedral South Tower, +13 more) | none |
| `vie-veg-food-13` | none | 12 (St. Stephen's Cathedral South Tower, Figlmüller, Plachutta Wollzeile, +9 more) | none |
| `vie-tight-budget-14` | none | 9 (St. Stephen's Cathedral South Tower, Figlmüller, Plachutta Wollzeile, +6 more) | none |
| `vie-luxury-points-15` | none | 15 (St. Stephen's Cathedral South Tower, Figlmüller, Plachutta Wollzeile, +12 more) | none |
| `mil-family-16` | none | 14 (Acquario Civico Milano, Trattoria Trippa, Parco Sempione, +11 more) | none |
| `mil-solo-culture-17` | none | 20 (Rooftop Duomo Milan, Trattoria Trippa, Il TORO di Milano - Galleria Vittorio Emanuele II, +17 more) | none |
| `mil-veg-food-18` | none | 12 (Il TORO di Milano - Galleria Vittorio Emanuele II, Panzerotti Luini, Trattoria Trippa, +9 more) | none |
| `mil-tight-budget-19` | none | 9 (Il TORO di Milano - Galleria Vittorio Emanuele II, Trattoria Trippa, Parco Sempione, +6 more) | none |
| `mil-luxury-points-20` | none | 18 (Il TORO di Milano - Galleria Vittorio Emanuele II, Trattoria Trippa, Panzerotti Luini, +15 more) | none |
| `lon-family-21` | none | 10 (Family Leisure, Arcade Food Hall and Bar, St James's Park, +7 more) | none |
| `lon-solo-culture-22` | none | 20 (The British Museum, Arcade Food Hall and Bar, St James's Park, +17 more) | Buckingham Palace is closed on 2027-05-25 (['2027-05-15..2027-06-25 (all LON test trips fall outside 8 July - 26 September 2027 summer opening)']). |
| `lon-veg-food-23` | none | 12 (Kensington Palace, Stick & Bowl, Grato, +9 more) | card:unlisted-local-card (not in catalog) |
| `lon-tight-budget-24` | none | 9 (The British Museum, Arcade Food Hall and Bar, Kensington Palace, +6 more) | none |
| `lon-luxury-points-25` | none | 21 (Kensington Palace, Arcade Food Hall and Bar, International Food Market, +18 more) | none |
| `par-family-26` | none | 10 (Muséum national d'Histoire naturelle, Cafe Pere et Fils, Jardin des Plantes, +7 more) | none |
| `par-solo-culture-27` | none | 16 (Le Louvre, Cafe Pere et Fils, Panthéon, +13 more) | none |
| `par-veg-food-28` | none | 12 (Panthéon, Cafe Pere et Fils, Le Bougainville, +9 more) | none |
| `par-tight-budget-29` | none | 12 (Panthéon, Cafe Pere et Fils, Parc De Tuileries, +9 more) | none |
| `par-luxury-points-30` | none | 18 (Panthéon, Cafe Pere et Fils, Le Bougainville, +15 more) | none |
