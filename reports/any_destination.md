# Any destination on earth

Branch `feat/any-destination`, on top of `feat/real-prices-only`. 2026-12-31.

## What a traveler can do

- Type any town, island or region as the destination and pick it from the list with its country.
- Get a day plan made of real places there, shown on the map. Seen in the running app for Timbuktu and Kyoto; Cusco, Bali and Reykjavik through the same API.
- Sign in, change that plan, save it and open it again.
- Be told when a flight lands far from the place (Timbuktu: Bamako, about 711 km away).

## Commands

- `make test-world`: the backend and frontend tests without the ten prepared cities.
- `make dev-world`: the app with those cities refused.
- `make try-place PLACE="Cusco"`: one real plan, printed.

## What is missing

- **Hotel choice on live prices has not been seen.** Hotels were found for Kyoto, Cusco and Bali, but the old rule refused them all. The new rule is tested on real coordinates only, because the limit of 20 live price searches a day was used up first.
- Food, transport and entry costs are not known for new places, so the budget holds flights and hotel only.
- Opening hours are often missing on the map, and the plan says so.
- The advisor's check of award seats still covers only airports with an award chart.
- Days are arranged by fixed rules. Claude has not been used on these places.
- The hosted setup allows only the Claude address to be reached. Before launch it also needs Overpass, Wikidata, Kiwi and Trivago, and Overpass is a shared public service with its own limits.

## Data and credit

GeoNames (CC BY 4.0), OurAirports (public domain), Wikidata (CC0), OpenStreetMap (ODbL). `python -m scripts.build_world_places` rebuilds the stored files.
