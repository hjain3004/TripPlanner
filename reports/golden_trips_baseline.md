# Rule-Based Planner Baseline — 30 Drafted Golden Trips

**Status:** trips are `draft, owner to review`. Zero LLM calls; rule-based planner unchanged.

## Summary

- **Overall pass (strict code checks, no blocking issues):** 16/30
- **Dev split:** 11/20
- **Held-out split:** 5/10
- **Deliberately bad plans rejected:** 3/3

### Failure kinds across the 30 trips

| Kind | Blocking count | Warning count |
|---|---:|---:|
| `budget` | 2 | 2 |
| `dietary` | 0 | 5 |
| `geography` | 51 | 0 |
| `unsupported_claim` | 0 | 4 |

### By city

| City | Pass / Total | Catalog used |
|---|---:|---|
| BOM | 3/5 | yes |
| DXB | 5/5 | yes |
| LON | 1/5 | yes |
| NYC | 5/5 | yes |
| PAR | 1/5 | yes |
| SIN | 1/5 | yes |

### By profile

| Profile | Pass / Total |
|---|---:|
| family | 6/6 |
| luxury_points | 3/6 |
| solo_culture | 2/6 |
| tight_budget | 3/6 |
| veg_food | 2/6 |

## Deliberately bad plans (all must fail)

| Plan | Passed? | Blocking issues |
|---|---|---|
| Closed day + over-pace | FAIL (expected) | hours: Monday Closed Gallery is closed on 2027-03-15.; pace: 2027-03-15 has more stops than a relaxed pace allows. |
| 3 areas in one day + duplicate POI + outside-list ID | FAIL (expected) | geography: 2027-03-15 spans 3 areas (max 2): area_a, area_b, area_c.; pace: 2027-03-15 has more stops than a relaxed pace allows.; pace: 2027-03-16: 'Spot A' is scheduled more than once.; unsupported_claim: 2027-03-16: 'not-in-list' is not in the candidate place list. |
| Vegetarian conflict + 25% over budget + missed available interest | FAIL (expected) | budget: The estimated cost before discounts is above the budget you stated.; unsupported_claim: Interest 'culture' is not covered even though matching places exist.; dietary: Big Steakhouse BBQ conflicts with dietary need 'vegetarian'. |

## Per-trip results

| ID | Split | City | Profile | Nights | Stops | Cost / Budget (INR) | Result | Blocking | Warnings |
|---|---|---|---|---:|---:|---:|---|---|---|
| `sin-family-01` | dev | SIN | family | 3 | 6 | 308,316 / 280,000 | PASS | — | budget |
| `sin-solo-culture-02` | dev | SIN | solo_culture | 5 | 20 | 170,109 / 140,000 | FAIL | geography, geography, geography, geography, geography, budget | — |
| `sin-veg-food-03` | held_out | SIN | veg_food | 4 | 12 | 210,211 / 180,000 | FAIL | geography, geography, geography, geography, budget | dietary |
| `sin-tight-budget-04` | dev | SIN | tight_budget | 4 | 12 | 72,448 / 80,000 | FAIL | geography, geography, geography | — |
| `sin-luxury-points-05` | held_out | SIN | luxury_points | 7 | 21 | 469,056 / 450,000 | FAIL | geography, geography, geography, geography, geography | budget |
| `bom-family-06` | dev | BOM | family | 3 | 6 | 0 / 150,000 | PASS | — | — |
| `bom-solo-culture-07` | held_out | BOM | solo_culture | 4 | 16 | 0 / 90,000 | FAIL | geography, geography, geography | — |
| `bom-veg-food-08` | dev | BOM | veg_food | 4 | 12 | 0 / 110,000 | FAIL | geography | — |
| `bom-tight-budget-09` | dev | BOM | tight_budget | 3 | 8 | 0 / 50,000 | PASS | — | — |
| `bom-luxury-points-10` | held_out | BOM | luxury_points | 5 | 14 | 0 / 300,000 | PASS | — | — |
| `dxb-family-11` | held_out | DXB | family | 5 | 10 | 0 / 320,000 | PASS | — | unsupported_claim |
| `dxb-solo-culture-12` | dev | DXB | solo_culture | 4 | 16 | 0 / 150,000 | PASS | — | unsupported_claim |
| `dxb-veg-food-13` | dev | DXB | veg_food | 4 | 12 | 0 / 190,000 | PASS | — | dietary |
| `dxb-tight-budget-14` | held_out | DXB | tight_budget | 3 | 9 | 0 / 75,000 | PASS | — | — |
| `dxb-luxury-points-15` | dev | DXB | luxury_points | 5 | 15 | 0 / 400,000 | PASS | — | — |
| `nyc-family-16` | dev | NYC | family | 7 | 14 | 0 / 600,000 | PASS | — | unsupported_claim |
| `nyc-solo-culture-17` | dev | NYC | solo_culture | 5 | 20 | 0 / 280,000 | PASS | — | — |
| `nyc-veg-food-18` | dev | NYC | veg_food | 4 | 12 | 0 / 350,000 | PASS | — | dietary |
| `nyc-tight-budget-19` | dev | NYC | tight_budget | 3 | 9 | 0 / 120,000 | PASS | — | — |
| `nyc-luxury-points-20` | held_out | NYC | luxury_points | 6 | 18 | 0 / 750,000 | PASS | — | — |
| `lon-family-21` | held_out | LON | family | 5 | 10 | 0 / 480,000 | PASS | — | — |
| `lon-solo-culture-22` | dev | LON | solo_culture | 5 | 20 | 0 / 240,000 | FAIL | geography, geography, geography, geography, geography | — |
| `lon-veg-food-23` | dev | LON | veg_food | 4 | 12 | 0 / 280,000 | FAIL | geography, geography | dietary |
| `lon-tight-budget-24` | dev | LON | tight_budget | 3 | 9 | 0 / 140,000 | FAIL | geography, geography, geography | — |
| `lon-luxury-points-25` | held_out | LON | luxury_points | 7 | 21 | 0 / 650,000 | FAIL | geography, geography, geography, geography | — |
| `par-family-26` | dev | PAR | family | 5 | 10 | 0 / 480,000 | PASS | — | — |
| `par-solo-culture-27` | dev | PAR | solo_culture | 4 | 16 | 0 / 220,000 | FAIL | geography, geography, geography, geography | — |
| `par-veg-food-28` | held_out | PAR | veg_food | 4 | 12 | 0 / 260,000 | FAIL | geography, geography, geography | dietary, unsupported_claim |
| `par-tight-budget-29` | dev | PAR | tight_budget | 4 | 12 | 0 / 130,000 | FAIL | geography, geography, geography, geography | — |
| `par-luxury-points-30` | dev | PAR | luxury_points | 6 | 18 | 0 / 620,000 | FAIL | geography, geography, geography, geography, geography | — |
