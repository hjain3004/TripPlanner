# Research brief: the AI side of Cardinerary

**For:** Claude Duet, or any research agent with web access. **Written:** 2026-12-29.
**Self-contained:** you do not need the code to do this research. Everything known about the project that matters is below.
The working name is Cardinerary. The code and older documents say TripWise. They are the same product.

---

# Part A. Your task

## A1. What to do

You are the AI engineering researcher for a student project: a travel planner that knows your credit cards. Research how
its language-model (LLM) side should be designed, built, tested and run, then recommend **one** concrete plan.

The owner's goal, in their words: "the best possible responses in the least possible cost". They call the AI side the
product's unique selling point. It is also the least finished part.

The topics:

1. What the AI should do in this product, and what it should not do
2. Which model for which step, and at what effort
3. Prompts and context: what each step should be given
4. Reliable structured answers and tool use
5. Cost: caching, batching, shorter inputs, fewer calls, hard limits
6. Speed, and what people see while they wait
7. Measuring quality: test sets, graders, and comparing changes
8. Truthfulness: no invented prices, places, cards or points
9. Safety, abuse and privacy
10. How to develop all this cheaply, step by step, with AI coding agents doing most of the work
11. What is missing from this list

A lot already exists (Part C). **Treat it as a proposal to test, not as the answer.** Keep what holds up, and say plainly
what you would change and why.

## A2. Rules for the research

- **Research deeply, topic by topic.** For each main recommendation, look for the strongest argument against it and
  report what you found.
- **Read the pages themselves.** Do not rely on search snippets or on memory. Models, prices and API rules in this field
  change every few weeks.
- **Source order:**
  1. Official documentation: Anthropic's API docs, pricing, model pages, migration guides, prompt and evaluation guides,
     engineering posts, cookbooks, SDK repositories and changelogs
  2. Standards and security bodies: OWASP Top 10 for LLM Applications, NIST AI Risk Management Framework
  3. Peer-reviewed or widely cited papers, especially on planning, tool use, LLM graders and structured output. Look for
     TravelPlanner and later travel-planning benchmarks
  4. Engineering posts that give measurements, from teams that run LLM products
  5. Community threads, only for problems that official pages do not mention
- **Label every claim:** *confirmed* (official source read), *measured by someone else* (say who and on what), or *your
  judgment*.
- **Give a link and the date you read it** for every price, limit, model name and API rule.
- Where two sources disagree, show both and say which you trust.
- Where only a real test can answer, say so and describe the smallest test that would.

## A3. What you must not do

- Do not sign up for anything, spend money or call a paid API.
- Do not suggest anything that breaks the fixed rules in B3.
- Do not recommend a framework, vector database, agent platform or fine-tuning by default. Each has to beat the simple
  version for **this** product at **this** size.
- Do not repeat generic advice. If a sentence would fit any AI product, leave it out.
- Do not invent numbers. "Unknown until measured" is a good answer.

## A4. How to work

1. Read all of Parts B and C first.
2. Answer D0 first. Those questions could change the whole plan.
3. Then D1 to D11, in order.
4. Write the report in the shape of Part E.
5. Before you finish, check the report against B3 and check every price again.

## A5. What a good answer looks like here

> **Weak:** "Use prompt caching to cut costs."
>
> **Good:** "Put a cache breakpoint after the place list in the planner prompt. It is identical across the search rounds
> of one plan, about N tokens, above the minimum of M for this model [link, date]. At R rounds per plan the saving is X
> per plan after the write cost. It saves nothing if most plans finish in one round, so measure rounds per plan first."

---

# Part B. The project

## B1. What the product is

"A travel planner that knows your credit cards." A person describes a trip and says which cards and points they hold. They
get:

- a day-by-day itinerary with real places on a map, which they can edit
- a costed budget
- **which card to use for each payment, and why**
- whether to transfer points, and to which airline or hotel program

The first users are travelers from India. Card data is mainly Indian credit cards, with some US and UAE support.
Destinations with place data include Singapore, Mumbai, Dubai, New York, London and Paris.

It is a **non-commercial student portfolio project with one developer.** It runs on the developer's computer today and is
not public yet. The plan is one small AWS server and few users at first: friends, recruiters and demo visitors.

## B2. Technology

- **Backend:** Python 3, FastAPI, Pydantic, SQLite. One process, with planning jobs in background threads.
- **Frontend:** Next.js and React. It shows computed values and never calculates money.
- **Hosting plan:** one EC2 server with Docker Compose. In the plan, the backend can reach the internet only through a
  proxy that allows Anthropic's API.
- **Sign-in:** the project's own today; Clerk is chosen for later.

## B3. Fixed rules

Work inside these. If one of them seems wrong, say so in a separate note, but still give a plan that follows it.

1. **The LLM never does money math.** Rewards, fees, discounts and points come from tested Python code. Any number in LLM
   text must be copied from a computed result.
2. **Every fact shows its source and how sure we are.** Unverified facts are marked as unverified.
3. **AI proposes, people approve.** The AI cannot book, pay or transfer points. Its proposals never go straight into the
   card database. One narrow exception exists: card facts that pass a fixed set of code checks go in, marked as unchecked.
4. **Limited autonomy.** The planning pipeline has exactly four LLM steps (C1). Other AI features are fixed, typed
   workflows, not free-roaming agents. No AI that finds its own tools or rewrites its own prompts.
5. **No surprise bill.** The rule is zero out-of-pocket cost. A credit-funded service is allowed only if going over is
   technically impossible.
6. **No paid API calls during development so far.** The owner will have to approve any live testing budget. Propose the
   smallest useful one.
7. **Everything still works without an AI.** A rule-based mode exists and must remain the fallback.

## B4. Money available

- About **$50 of Anthropic credit** is planned for this project. The current split is $5 for first live tests, $10 for
  batch evaluation, $25 for demo users and $10 in reserve.
- The draft demo limits are $0.21 per day in total and 2 full plans per person per day.
- There is $125 of AWS promotional credit, meant for hosting.

---

# Part C. What exists today

Read from the code on 2026-12-29. **The project's records show no real call to Claude.** The Claude connection has been
tested only with fake responses. One live run with a free open model took 70 seconds, and its plan had to fall back to the
rule-based planner. Earlier free-tier runs with several search rounds took about 8 minutes on average.

## C1. The planning pipeline

```text
request -> [1 intake] -> find places -> [2 planner] -> cost it -> optimize cards and points
        -> [3 critic] -> (at most one re-plan) -> [4 explainer] -> report
```

Steps in brackets are LLM calls. The rest is ordinary code.

| Step | Its job | What it is given | What it returns |
|---|---|---|---|
| **Intake** | Turn free text into trip facts | The request and the list of known cards (id, issuer, name) | Typed trip facts and what is unclear |
| **Planner** | Choose places for each day | Trip facts, up to 40 places, hotel areas, notes from the critic | A draft itinerary **or** a place search (up to 3 rounds and 6 calls per draft) |
| **Critic** | Find problems | Trip facts, draft, costs, place details | Pass, or a list of issues |
| **Explainer** | Write the summary | Trip summary, budget totals, allowed rupee amounts, caveats | Three short texts and caveats |

Code checks every answer against a schema and allows one repair call. The planner's places must exist in the supplied
list. A scheduler then sets the times and rejects overlaps, closed days and too much travel. If the planner fails, a
rule-based planner takes over. The explainer's text is rejected if it has an amount, percentage or points figure that was
not computed.

The system prompts are short, about 250 to 700 characters each. The planner's whole system prompt is:

> Create DraftItinerary JSON with top-level properties `hotel_area_id` (string) and `days` (list of ItineraryDay with
> `date` in YYYY-MM-DD and `items` with `poi_id`). Use only listed poi_id and hotel_area_id values. Do not invent
> attractions or area IDs.

It says nothing about what makes a **good** day: pace, meals, neighborhoods, weather, the person's interests, or how to
use the search.

## C2. AI features outside the pipeline

| Feature | What it does | State |
|---|---|---|
| **Interview helper** | Reviews answers in the trip interview, ranks follow-up questions, reads free text | Built. The code refuses to run it on Claude |
| **Edit by chat** | Turns "make day 2 slower" into one typed edit, which the person approves | Built. The code refuses to run it on Claude |
| **Advisor** | Answers card and points questions: read the question, compute in code, write the answer | Built with 6 question types. The website always asks for the version without AI |
| **Card-fact extraction** | Reads bank pages into proposed facts, offline | Built, separate from the website |

On the website, the first three also work without an AI, using fixed rules or ordinary controls.

## C3. The Claude connection

Built: a direct HTTP client for the Messages API, schema-limited JSON output, a spending ledger that reserves the
worst-case cost **before** each call, limits per plan, day, month and lifetime, a limit on plans per person per day, a kill
switch, at most 2 calls at once by default, one retry, and a sign-in requirement.

**Known problems, found by reading the code and by an offline test with a fake key:**

1. **The per-step settings never reach Claude.** A settings file gives each step its own output limit and effort. A type
   mismatch means they are silently ignored. The planner is meant to get 4,096 output tokens and gets 2,048.
2. **Effort is never sent**, so every call uses the model's default.
3. **No prompt caching.** The ledger can price it, but no request asks for it.
4. **One model for every step.** There is no way to use a cheap model for intake and a strong one for the planner.
5. **The default model is one version old:** `claude-sonnet-5-5`. The newer `claude-sonnet-5-6` and `claude-opus-5-6` are
   refused, because the price table has no row for them.
6. **Moving to Sonnet 5.6 needs a code change.** The client turns thinking off with a setting that, as far as we know, only
   Sonnet 5.5 accepts.
7. **The time limits are tight:** 20 seconds per call and 60 seconds for all Claude work in one plan. A call is refused if
   less than its full time limit is left. No streaming.
8. **The advisor and the summary refresh are refused even for signed-in people**, because those routes do not pass the user
   to the Claude client.
9. The planner's search is a custom JSON wrapper ("itinerary" or "search"), not Claude's own tool use.
10. **The explainer never sees the cards, offers or points plan.** It gets only budget totals. So the text about the
    product's main selling point has nothing specific to say.
11. The critic's place details come only from a small built-in list, not from the larger city data that the planner's
    places can come from.
12. It uses no official SDK. An earlier design recommended one.

## C4. Size and cost estimates

Measured from saved test answers by **other** models, in characters:

| Step | Samples | Input, middle / largest | Output, middle / largest |
|---|---|---|---|
| Intake | 22 | 1,043 / 1,308 | 373 / 397 |
| Planner | 3 | 10,863 / 11,642 | 1,828 / 1,831 |
| Critic | 11 | 14,169 / 14,208 | 2,289 / 2,289 |
| Explainer | 9 | 1,071 / 1,433 | 469 / 918 |

Estimated cost per plan, with Sonnet for the planner and critic and Haiku for the rest: about **$0.05** in a typical case and
**$0.48** in a bad one. The planner and critic are over 99% of it. With 40% of the Sonnet input cached, the typical plan
drops to about $0.04. The code cannot mix models like this yet (C3, item 4).

Prices the project has on file, per million tokens. **Check all of them:**

| Model | Input | Output | Cached read |
|---|---|---|---|
| `claude-opus-5-6` | $4.00 | $20.00 | $0.20 |
| `claude-sonnet-5-6`, `claude-sonnet-5-5` | $2.00 | $10.00 | $0.10 |
| `claude-haiku-5-5`, prompts up to 100,000 tokens | $0.10 | $0.50 | $0.01 |

If the Haiku price is right, Haiku costs a twentieth of Sonnet. That makes "how much can Haiku do well?" one of the most
valuable questions here.

## C5. Testing today

- 14 written scenarios, such as missing dates, an unknown card or an unsupported city
- Saved answers that replay without a network, so ordinary tests cost nothing
- An LLM grader that scores truthfulness, interest match, geography, pacing and budget from 1 to 5. We found no record of it
  being checked against human judgment
- Strong tests for the money code

**Missing:** a set of trips with known good answers, any measurement of Claude, a comparison with the rule-based planner,
and any record of what real people liked or changed.

## C6. Decisions already made or still open

| Topic | State |
|---|---|
| Claude as the provider | Expected, not final. The credit is with Anthropic |
| Skip intake when the person used the form | Proposed. It would remove one LLM call, and needs a rule change |
| Turn the critic off by default | Proposed. It also needs a rule change |
| Claude for the interview helper and chat edits | Proposed, not approved |
| Sending trip, card and points data to Anthropic | Needs a privacy text for users |

---

# Part D. The research questions

## D0. Could change the whole plan: answer these first

1. **Where does an LLM really beat the rule-based version here?** Go through all eight uses in C1 and C2. For each, say:
   keep the LLM, replace it with rules, merge it with another step, or remove it.
2. **Is a four-step pipeline still the right shape** for today's models? Compare it with one strong call that plans and
   checks itself, and with a tool-using loop. Judge by quality, cost, speed and how easy it is to debug.
3. **What would make this feel special to a user?** Look at current AI travel planners and card-reward apps. What do they
   do badly that this product's exact card math could fix? Name the one AI moment to build first.
4. **Can $50 cover** development, evaluation and a small public demo? Show the calculation.

## D1. Model choice for each step

- Recommend a model and effort level for each of the eight uses, with a cheaper and a stronger alternative.
- Can Haiku 5.5 handle intake, the explainer, chat edits and advisor questions? Can it plan?
- Is a strong model at low effort better value than a mid-size one at high effort?
- What changes when moving from Sonnet 5.5 to Sonnet 5.6 or Opus 5.6: thinking, effort defaults, schema failures,
  refusals, data retention, token counts?
- How should the project handle new models every few months without rewriting things?
- When, if ever, is a second provider or a local model worth it?

## D2. Prompts and context

- Write a recommended structure for each step's prompt: role, goal, what good looks like, data, rules, output. Give a
  **full draft** for the planner and the explainer.
- How long should they be? Newer models are said to need less instruction. What is the evidence?
- What should the planner know about a place? How many places should it see: 15, 40 or 100? In what format: table, JSON or
  XML?
- Do examples of good itineraries help, or do they make every trip look the same?
- What must the explainer be given so that it can say something specific about cards and points, without doing any math?
- How should prompts be stored, versioned and reviewed?

## D3. Structured answers and tools

- Schema-limited output, strict tools, or both: which fits each step?
- Does limiting the output to a schema lower quality on planning tasks? What does the evidence say, and what is the
  workaround?
- Should the planner's search become real tool use? What happens to cost, caching and the number of rounds?
- Would it be better to search **before** the LLM call, in code, and give the planner a better list once?
- Which schema features are not allowed or cause failures? How should each failure be handled: invalid, cut off, refused,
  too complex?
- Official Python SDK or the current HTTP client? Weigh the features against the existing spending controls and proxy.

## D4. Cost

- **Caching:** which parts of which prompts, where to put the breakpoints, how long to keep them, the minimum size for each
  model, and the real saving at 1, 10 and 100 plans a day. Say honestly where it saves nothing.
- **Batch processing:** what here can wait? Evaluation surely; what else?
- **Fewer calls:** which steps can be skipped, merged or answered from a saved result? Is it safe to reuse a whole plan for
  similar requests?
- **Smaller inputs and outputs:** rank the options by saving.
- **Limits:** are the ledger's limits right? What should the interface show when a limit is reached?
- Which provider-side settings make overspending impossible?
- Give a cost table per plan for three setups: cheapest acceptable, recommended, best quality.

## D5. Speed

- What is a realistic time for each step and for a whole plan?
- What should run in parallel? What can appear first while the rest is still being made?
- Does streaming help when the answer is JSON? How do good products show progress?
- What should the time limits be, if the chosen model always thinks before it answers?

## D6. Measuring quality

This matters most. Without it, every other choice is a guess.

- Design the smallest test set that would catch real problems: how many trips, which kinds, who writes them, and what the
  "right answer" looks like when many plans are good.
- Which checks can be plain code? Which need an LLM grader? Which need a person?
- How do you check that the grader itself can be trusted? Which model should grade, and how do you avoid it favoring its
  own family?
- How many runs are needed before a difference means something, with this small a budget?
- How should the LLM planner be compared with the existing rule-based one?
- What do travel-planning benchmarks show about how models fail?
- After launch: which signals to collect, such as edits, swaps and thumbs, and how to turn them into tests.
- Is a tool needed for this, or are files and a script enough?

## D7. Truthfulness

- The number check rejects any amount that was not computed. What else can be wrong: places, opening hours, visa claims,
  card rules, "best" claims? How do good systems check those?
- Would it be safer for the LLM to write text with placeholders that code fills with amounts?
- When a check fails: repair, retry or fall back? What should the user see?
- How should uncertain facts be worded so that people understand them?

## D8. Safety, abuse and privacy

- Prompt injection: place descriptions, hotel listings and bank pages come from outside. What defenses work for a system
  with no dangerous tools? Use the OWASP list, and name only the items that apply.
- Abuse: people using the site as a free chatbot, or running up cost.
- Privacy: what is sent, how long it is kept, how that differs by model, and what the privacy text must say. The first
  users are in India: check the Digital Personal Data Protection Act as it stands today.
- Is wording such as "use this card" financial advice? What do comparable products say?
- What should be logged for debugging without storing personal data?

## D9. How to build it

- Order the work into small steps that each end in something visible. Put the C3 problems in the right order: which must be
  fixed before the first live call?
- Design the **first live test**: exact calls, cost limit, what to record, and what result means go or stop.
- What is the cheapest daily routine: replay, small model, batch, then the real model?
- Most code is written by AI coding agents. How should they work on prompts and evaluations without spending money or
  overfitting to the test set?
- How should a prompt or model change be released and undone?
- What should be monitored after launch, and with what? Prefer what the project already has.

## D10. Things to say yes or no to

For each: is it worth it here now, later or never? One or two sentences, with the reason.

Vector search over places or card rules; an agent framework; Claude Managed Agents; MCP for the site's own tools;
fine-tuning; memory across trips; web search by the model; several agents; an LLM gateway; a prompt-management service;
voice; images.

## D11. What the owner did not ask about

What do teams learn too late when they add an LLM to a product like this? Name at most ten points, most important first.

---

# Part E. The report to write

Write for a student developer who is good at building but new to LLM engineering. Use plain words and explain each
technical term once. Keep the main text readable in about 30 minutes and put details in appendices.

1. **The answer on one page:** the recommended design, the model for each step, cost per plan, first three things to do
2. **Decisions the owner must make:** each with your recommendation, the cost, and what happens if they wait
3. **D0 answered**
4. **Each use of AI:** keep, change, merge or remove, with model, effort, input, output, checks, fallback and cost
5. **The evaluation plan**, ready to build
6. **Draft prompts** for the planner and the explainer
7. **Cost and speed tables**, with formulas so they can be updated
8. **Safety and privacy checklist** for this product only
9. **Build plan:** ordered steps. For each: what the user can see, how to test it, what it costs, when to stop
10. **What to change in the current design**, and what to keep
11. **What you could not confirm**, and the smallest test that would settle it
12. **Sources:** link, date read, and what each one supports

Before you finish, check that:

- every price, limit and model name has a link and a date
- nothing breaks a rule in B3
- every recommendation names the step or problem it is for
- the cost tables add up and stay inside B4
- you argued against your own main recommendation at least once
