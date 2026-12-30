# Rule-Based Planner Baseline — 30 Drafted Golden Trips

**Status:** trips are `draft, owner to review`. Zero LLM calls; rule-based planner unchanged.
**Geography rule:** max straight-line day span `15.0 km` + pace-based daily travel-time budget (`DAILY_TRAVEL_BUDGET_MIN`). Area count per day is reported for information only.

## Summary

- **Overall pass (strict code checks, no blocking issues):** 22/30
- **Dev split:** 16/20
- **Held-out split:** 6/10
- **Budget not checked (missing flight/hotel price):** 26/30
- **Stops with unknown opening hours:** 385/402
- **Deliberately bad plans rejected:** 3/3

### Failure kinds across the 30 trips

| Kind | Blocking count | Warning count |
|---|---:|---:|
| `budget` | 2 | 2 |
| `dietary` | 0 | 5 |
| `geography` | 10 | 0 |
| `unsupported_claim` | 0 | 32 |

### By city

| City | Pass / Total | Budget checked |
|---|---:|---|
| BOM | 2/5 | 0/5 |
| LON | 2/5 | 0/5 |
| MIL | 5/5 | 0/5 |
| PAR | 5/5 | 0/5 |
| SIN | 3/5 | 4/5 |
| VIE | 5/5 | 0/5 |

### By profile

| Profile | Pass / Total |
|---|---:|
| family | 6/6 |
| luxury_points | 4/6 |
| solo_culture | 4/6 |
| tight_budget | 4/6 |
| veg_food | 4/6 |

## Deliberately bad plans (all must fail)

| Plan | Passed? | Blocking issues |
|---|---|---|
| Closed day + over-pace | FAIL (expected) | hours: Monday Closed Gallery is closed on 2027-03-15.; pace: 2027-03-15 has more stops than a relaxed pace allows. |
| 21 km spread + duplicate POI + outside-list ID | FAIL (expected) | geography: 2027-03-15: Estimated travel time 120 min exceeds budget 90 min for this day.; geography: 2027-03-15 spans 21.1 km straight-line (max 15.0 km).; pace: 2027-03-15 has more stops than a relaxed pace allows.; pace: 2027-03-16: 'Spot A' is scheduled more than once.; unsupported_claim: 2027-03-16: 'not-in-list' is not in the candidate place list. |
| Vegetarian conflict + 25% over budget + missed available interest | FAIL (expected) | budget: The estimated cost before discounts is above the budget you stated.; unsupported_claim: Interest 'culture' is not covered even though matching places exist.; dietary: Big Steakhouse BBQ conflicts with dietary need 'vegetarian'. |

## Per-trip results

| ID | Split | City | Profile | Stops | Max span (km) | Areas (info) | Unknown hrs | Budget | Result | Blocking |
|---|---|---|---|---:|---:|---:|---:|---|---|---|
| `sin-family-01` | dev | SIN | family | 6 | 3.85 | 2 | 3/6 | warning (0-15% over) | PASS | — |
| `sin-solo-culture-02` | dev | SIN | solo_culture | 20 | 24.40 | 4 | 16/20 | fail (>15% over) | FAIL | geography, budget |
| `sin-veg-food-03` | held_out | SIN | veg_food | 12 | 6.21 | 3 | 8/12 | fail (>15% over) | FAIL | budget |
| `sin-tight-budget-04` | dev | SIN | tight_budget | 12 | 7.97 | 3 | 9/12 | not checked | PASS | — |
| `sin-luxury-points-05` | held_out | SIN | luxury_points | 21 | 7.97 | 3 | 18/21 | warning (0-15% over) | PASS | — |
| `bom-family-06` | dev | BOM | family | 6 | 7.80 | 2 | 6/6 | not checked | PASS | — |
| `bom-solo-culture-07` | held_out | BOM | solo_culture | 16 | 20.15 | 3 | 16/16 | not checked | FAIL | geography |
| `bom-veg-food-08` | dev | BOM | veg_food | 12 | 11.06 | 3 | 12/12 | not checked | PASS | — |
| `bom-tight-budget-09` | dev | BOM | tight_budget | 8 | 20.80 | 2 | 8/8 | not checked | FAIL | geography, geography |
| `bom-luxury-points-10` | held_out | BOM | luxury_points | 14 | 21.06 | 2 | 14/14 | not checked | FAIL | geography, geography, geography |
| `vie-family-11` | held_out | VIE | family | 10 | 6.16 | 2 | 10/10 | not checked | PASS | — |
| `vie-solo-culture-12` | dev | VIE | solo_culture | 16 | 6.31 | 3 | 16/16 | not checked | PASS | — |
| `vie-veg-food-13` | dev | VIE | veg_food | 12 | 5.17 | 2 | 12/12 | not checked | PASS | — |
| `vie-tight-budget-14` | held_out | VIE | tight_budget | 9 | 4.86 | 2 | 9/9 | not checked | PASS | — |
| `vie-luxury-points-15` | dev | VIE | luxury_points | 15 | 4.86 | 2 | 15/15 | not checked | PASS | — |
| `mil-family-16` | dev | MIL | family | 14 | 3.92 | 2 | 14/14 | not checked | PASS | — |
| `mil-solo-culture-17` | dev | MIL | solo_culture | 20 | 8.71 | 4 | 20/20 | not checked | PASS | — |
| `mil-veg-food-18` | dev | MIL | veg_food | 12 | 2.66 | 3 | 12/12 | not checked | PASS | — |
| `mil-tight-budget-19` | dev | MIL | tight_budget | 9 | 3.93 | 3 | 9/9 | not checked | PASS | — |
| `mil-luxury-points-20` | held_out | MIL | luxury_points | 18 | 4.58 | 3 | 18/18 | not checked | PASS | — |
| `lon-family-21` | held_out | LON | family | 10 | 4.57 | 2 | 10/10 | not checked | PASS | — |
| `lon-solo-culture-22` | dev | LON | solo_culture | 20 | 6.65 | 4 | 20/20 | not checked | PASS | — |
| `lon-veg-food-23` | dev | LON | veg_food | 12 | 18.69 | 3 | 12/12 | not checked | FAIL | geography |
| `lon-tight-budget-24` | dev | LON | tight_budget | 9 | 17.82 | 3 | 9/9 | not checked | FAIL | geography |
| `lon-luxury-points-25` | held_out | LON | luxury_points | 21 | 15.07 | 3 | 21/21 | not checked | FAIL | geography |
| `par-family-26` | dev | PAR | family | 10 | 6.07 | 2 | 10/10 | not checked | PASS | — |
| `par-solo-culture-27` | dev | PAR | solo_culture | 16 | 9.94 | 4 | 16/16 | not checked | PASS | — |
| `par-veg-food-28` | held_out | PAR | veg_food | 12 | 4.56 | 3 | 12/12 | not checked | PASS | — |
| `par-tight-budget-29` | dev | PAR | tight_budget | 12 | 10.16 | 3 | 12/12 | not checked | PASS | — |
| `par-luxury-points-30` | dev | PAR | luxury_points | 18 | 9.48 | 3 | 18/18 | not checked | PASS | — |

## Sample prices, zero prices, and unsourced facts per trip

| ID | Sample prices used | Zero-priced POIs | Unsourced / missing facts |
|---|---|---|---|
| `sin-family-01` | IndiGo round-trip flight (164,000 INR); Marina Bay Harbourview (3 nights) (48,000 INR); Food and drink (daily estimate) (53,088 INR); Local transport and extras (daily estimate) (18,960 INR) | 3 (Farrer Park, Hawker Chan, Chinatown Complex Market and Food Centre) | flight:del-sin-6e-eco; hotel:sg-hotel-marina-balanced; 3 scheduled POIs without source_url |
| `sin-solo-culture-02` | Air India round-trip flight (52,000 INR); Marina Bay Harbourview (5 nights) (80,000 INR); Food and drink (daily estimate) (22,120 INR); Local transport and extras (daily estimate) (7,900 INR) | 16 (Peranakan Museum Singapore, Hawker Chan, National Gallery Singapore, +13 more) | flight:bom-sin-ai-eco; hotel:sg-hotel-marina-balanced; 4 scheduled POIs without source_url |
| `sin-veg-food-03` | IndiGo round-trip flight (82,000 INR); Marina Bay Harbourview (4 nights) (64,000 INR); Food and drink (daily estimate) (35,392 INR); Local transport and extras (daily estimate) (12,640 INR) | 8 (Hawker Chan, Peranakan Museum Singapore, Chinatown Complex Market and Food Centre, +5 more) | flight:del-sin-6e-eco; hotel:sg-hotel-marina-balanced; 4 scheduled POIs without source_url |
| `sin-tight-budget-04` | Chinatown Heritage Stay (4 nights) (32,000 INR); Food and drink (daily estimate) (20,224 INR); Local transport and extras (daily estimate) (7,584 INR) | 9 (Hawker Chan, Chinatown Complex Market and Food Centre, Berseh Food Centre, +6 more) | hotel:sg-hotel-chinatown-budget; 3 scheduled POIs without source_url |
| `sin-luxury-points-05` | IndiGo round-trip flight (82,000 INR); Orchard Grand (7 nights) (224,000 INR); Food and drink (daily estimate) (106,176 INR); Local transport and extras (daily estimate) (44,240 INR) | 18 (Hawker Chan, Chinatown Complex Market and Food Centre, Berseh Food Centre, +15 more) | flight:del-sin-6e-eco; hotel:sg-hotel-orchard-luxury; 3 scheduled POIs without source_url |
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
| `lon-solo-culture-22` | none | 20 (The British Museum, Arcade Food Hall and Bar, St James's Park, +17 more) | none |
| `lon-veg-food-23` | none | 12 (Kensington Palace, Stick & Bowl, Grato, +9 more) | card:unlisted-local-card (not in catalog) |
| `lon-tight-budget-24` | none | 9 (The British Museum, Arcade Food Hall and Bar, Kensington Palace, +6 more) | none |
| `lon-luxury-points-25` | none | 21 (Kensington Palace, Arcade Food Hall and Bar, International Food Market, +18 more) | none |
| `par-family-26` | none | 10 (Muséum national d'Histoire naturelle, Cafe Pere et Fils, Jardin des Plantes, +7 more) | none |
| `par-solo-culture-27` | none | 16 (Le Louvre, Cafe Pere et Fils, Panthéon, +13 more) | none |
| `par-veg-food-28` | none | 12 (Panthéon, Cafe Pere et Fils, Le Bougainville, +9 more) | none |
| `par-tight-budget-29` | none | 12 (Panthéon, Cafe Pere et Fils, Parc De Tuileries, +9 more) | none |
| `par-luxury-points-30` | none | 18 (Panthéon, Cafe Pere et Fils, Le Bougainville, +15 more) | none |
