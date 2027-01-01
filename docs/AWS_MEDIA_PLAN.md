# Hosting the films and pictures on AWS (planned — nothing built or created)

**Written:** 2026-12-27. **Updated:** 2026-12-29 (seat home page, sunflower train, sizes, sign-up); 2027-01-01 (film alarm for 100 people at once). **Starts:** after the
website is finished; M0 can be done now. Extends [AWS_DEPLOYMENT_PLAN.md](AWS_DEPLOYMENT_PLAN.md). Labels:
**Exact** = read or measured on the date given, or 2026-12-27 · **Estimated** = calculated · **[V]** = verify before relying on it.

## 1. In short

- Films and pictures go in a **private S3 bucket**, delivered by the **same CloudFront distribution** as the site,
  under `/media/*`. The EC2 server never touches them.
- Visitors get the same files, byte for byte. **Hosting costs no picture quality.**
- Google Drive (5 TB) holds the **master copies and backup**. It does not serve the site.
- Cost at small traffic: a few cents a month on top of the existing plan.
- Hosting is the easy part. The real risk is **how long a 300–390 MB city takes to load** (section 7).

> **Date to watch: 2027-04-23.** The AWS Free plan ends then, whether or not anything is deployed. If the site is
> finished after that, or should stay online past it, the account must move to the Paid plan (Profile P), which can
> charge. AWS allows the upgrade up to 90 days after the plan ends, then deletes the account. See section 9, decision 1.

## 2. Why the current plan does not cover this

| Today | What would happen |
|---|---|
| `frontend/public/journey/` is excluded from git | An image built by GitHub contains no films. `/` and `/globe` send visitors to `/how-it-works`; the other film pages lose their pictures |
| The home page is the plane seats, `public/journey/seats/index.html`, read **while the site is built** (`src/app/route.ts`; not committed yet on 2026-12-29) | The files are missing at that moment, so the redirect to `/how-it-works` is built in. Uploading the films later does not bring the seats back |
| The seat page and the train page are finished pages of their own, not part of the Next.js code | Changing the addresses in the React code does not reach them. They need their own step (M1, step 3) |
| The Dockerfile copies `public/` into the image | An image built on the owner's Mac would carry 2.5 GB of films into ECR on every release |
| Plan § 18 sends "all other paths" to the server, uncached | Every film would pass through one `t4g.small` |
| `openingFilesExist()` looks for the films on the server's own disk | It would still say "no films" once they are in S3 |

## 3. What has to be delivered

Measured on 2026-12-29 in the `landing/journey-openings` worktree (Exact), now with the plane seats and the sunflower
train. The owner parked the hotel rooms, so they are not included. Measure again before starting.

| | Size |
|---|---|
| Everything in `public/journey/` | 2.62 GB, 624 files |
| of which `.bin` files, almost all film | 2.36 GB, 56 files |
| One city day (film, motion, look-around pictures) | Singapore 303 MB · London 329 MB · Dubai 336 MB · New York 337 MB · Japan 392 MB |
| Plane seats (the home page), all three cabins | 24 MB |
| Sunflower train, all rooms | 105 MB |

## 4. Design

```text
                         ┌─ /media/*          ─► S3 bucket (private)      films, pictures, 3D files
 browser ─► CloudFront ──┼─ /_next/static/*   ─► EC2 server, long cache   (unchanged)
                         ├─ /api/*            ─► EC2 server, no cache     (unchanged)
                         └─ everything else   ─► EC2 server, no cache     (unchanged)
```

| Decision | Choice | Reason |
|---|---|---|
| Address | Same domain, `/media/<release>/journey/...` | The site's security policy only allows its own address for films (`connect-src 'self'` plus the map tiles), so nothing has to be loosened |
| Not `/journey/*` | Separate prefix | Pages live there too: `/journey/day/japan` is a page, `/journey/day/japan/film.bin` is a file |
| Bucket | New, in `us-east-2`; all public access blocked; read only through CloudFront Origin Access Control, limited to this distribution | Nobody can go around CloudFront. The guardrail policy already allows S3 in this region |
| Bucket keys | Begin with `media/` | CloudFront passes the whole path to S3 |
| Releases | A new folder per release, e.g. `2027-03-01`; never overwrite a file | No cache clearing, and an older site version still finds its own films |
| Caching | `Cache-Control: public, max-age=31536000, immutable`; managed policy `CachingOptimized` | Safe because files never change |
| Headers | Our own headers policy on `/media/*`: the same values nginx sends, plus `Cross-Origin-Resource-Policy: same-origin` | nginx no longer adds them for these files, and other sites cannot embed the films |
| Methods | `GET` and `HEAD`; HTTP redirected to HTTPS; HTTP/2 and HTTP/3 on | Read only, fastest delivery |
| Versioning | Off | Release folders do this job; masters are in Drive |
| Upload | By the owner, from the Mac, with the temporary `aws login` session | The films are not in git, so GitHub cannot upload them. The deploy role gets no access to the bucket |

**Considered and rejected**

- **Google Drive as the host.** Shared files have download limits Google does not publish, large files can show a
  virus-scan page instead of the file, and the site's security policy blocks other addresses.
- **Films on the EC2 server.** Slow for everyone at once, and they would bloat every image and rollback.
- **Films in git or Git LFS.** The repository is public and should stay small.
- **A video service or streaming format.** It re-encodes the picture, and the pages show separate pictures by scroll
  position, not a playing video.

## 5. Work, in order

Nothing here starts without the owner's go-ahead. M0 and M1 need no AWS.

### M0 — Back up the masters (any time, recommended early)

- **Do this first.** On 2026-12-29 these files existed only on the owner's Mac, whose disk was almost full.
- Copy `frontend/public/journey/`, the Blender files, their source pictures and the rendered frames to one dated Drive folder.
- **Done when:** the number of files and total size match, and one film downloaded from Drive has the same SHA-256 as the original.

### M1 — Make the site able to load films from elsewhere (last step of website development)

1. Remove what no page uses from `public/journey/`. Search the seat and train scripts too: the train is linked only from
   `seats/page.js`.
2. Add one helper, `media(path)`, which puts `NEXT_PUBLIC_MEDIA_BASE` in front of a path. Empty by default, so local
   development does not change. Use it everywhere a `/journey/` **file** is named: `<img>` and `srcSet`, `fetch`, 3D
   loaders, `days.ts`, `openings.ts`, `stops.ts`, `fuji-path.ts`, `city-cover.tsx`, `trip-data.ts`, the globe, cabin
   and Singapore scenes, and the Draco decoder folder. Page links stay as they are. Stylesheets cannot call the
   helper: move the one picture in `planner.module.css` (`map-first.webp`) into the component's inline style.
3. Seat and train pages: keep their two HTML files (about 1 KB each, no pictures) with the site's code, and let the site
   serve them, so `/` always exists and both pages get the site's security headers. Fill in `<base href>` from
   `NEXT_PUBLIC_MEDIA_BASE` during the build; their scripts, styles, fonts, pictures and 3D files then load from
   `/media/`. `seatPage()` must stop requiring those files on disk when a media base is set. Give the train an address
   of its own and change the fixed link `/journey/train/train.html` in the seat page's source (kept outside this repository).
4. Add `frontend/media-manifest.json` to git: path, size and SHA-256 of every file. Text only, no films.
5. `openingFilesExist()`: when a media base is set, check the manifest; otherwise check the disk as today.
6. Dockerfile: add the build argument `NEXT_PUBLIC_MEDIA_BASE`. `.dockerignore`: add `public/journey`.
7. Add `deploy/compose.media.yaml`, for local use only: nginx serves the films from disk under `/media/`. This is the
   way to test the films together with the real security policy before AWS.
8. Film loader: when the connection drops, continue from the last byte received (`Range` request) instead of failing.
   S3 and CloudFront both support this.

- **Done when:** every film page works in the production-like stack with no blocked requests in the browser console;
  a test fails if a `/journey/` file is named without the helper; the frontend image contains no films; **in that same
  image `/` opens the plane seats, not `/how-it-works`,** and the train opens from the seats.
- **Check in particular [V]:** the security policy may block some 3D pages in production, which local development does not
  show. Suspects: WebAssembly needs `'wasm-unsafe-eval'`, which the policy lacks. The Spark splats and Draco use it, and
  the scripts of the **seat and train pages** contain it too (Exact), so the home page itself may be affected. Textures
  inside `.glb` files need `blob:` in `connect-src`. Any page still using live Google 3D needs Google's tile address.

### M2 — Create the bucket and the `/media/*` rule (together with phase D5)

- **Needs:** everything D5 needs (D4 and L1 passed), and approval for public deployment. CloudFront first exists in D5.
- `infra/terraform/media.tf`: bucket, public access block, encryption, bucket-owner-enforced ownership, HTTPS-only
  policy, read permission for this distribution only, and a rule that deletes unfinished uploads after one day.
- In the D5 distribution: a second origin and the `/media/*` behaviour from section 4. Add tests beside the existing ones.
- Until D5 the private staging site has no films. Build it without a media base, so `/` leads to `/how-it-works`. That is
  expected.
- **Done when:** `terraform test` passes, a test file loads through `/media/`, and the same file requested directly from S3 is refused.

### M3 — Upload and verify

- `scripts/publish-media.sh <release>`: check local files against the manifest, show a dry run, upload to
  `media/<release>/journey/`, then compare every object's size with the manifest.
- Set the content type explicitly. Upload tools do not reliably know all of these:

| Files | Content type |
|---|---|
| `.bin`, `.sog`, `.mesh`, `.gz` | `application/octet-stream` |
| `.avif` / `.webp` / `.jpg` / `.png` | `image/avif` / `image/webp` / `image/jpeg` / `image/png` |
| `.glb` / `.wasm` / `.js` | `model/gltf-binary` / `application/wasm` / `text/javascript` |
| `.json` / `.css` / `.woff2` / `.txt` | `application/json` / `text/css` / `font/woff2` / `text/plain` |

- Do not set `Content-Encoding` on `.mesh` and `.gz` files. The pages unpack these themselves; with that header the
  browser would unpack them first, and the page's own step would fail **[V]**.

- Build the site with `NEXT_PUBLIC_MEDIA_BASE=/media/<release>` and deploy it.
- **Done when:** `/` opens the plane seats, the train opens from them, and all five city films, downloaded through
  CloudFront, have the same SHA-256 as the masters. This is the proof that no quality was lost.

### M4 — Launch check

- Repeat request for a film shows `X-Cache: Hit from cloudfront`; a `Range` request returns `206`.
- Loading times measured (section 7), traffic watcher tested, stop switch tested (section 6).

**Rolling back:** deploy the older site version. It still points at its own release folder. Delete a release folder only
when none of the five images kept in ECR uses it.

## 6. Cost and limits

| Item | Rate | Today's site | Label |
|---|---|---|---|
| S3 storage | $0.023 per GB a month | about $0.06 a month per release kept | Estimated; recheck for `us-east-2` **[V]** |
| S3 → CloudFront | free | $0 | Exact |
| CloudFront, first 1 TB and 10 million requests a month | always free | $0, about **2,900 city openings** (340 MB each) | Exact rate, estimated count |
| CloudFront above 1 TB, US and Europe | $0.085 per GB | about $0.03 per city opening | Exact rate, estimated cost |
| CloudFront above 1 TB, India / Japan / Singapore | $0.109 / $0.114 / $0.120 per GB | about $0.04 per city opening | Exact rate, estimated cost |

The server costs stay as in [AWS_COST_AND_CAPACITY.md](AWS_COST_AND_CAPACITY.md) (about $20 a month).

A visitor who looks at every cabin and rides the whole train downloads up to 129 MB more.

**What heavy traffic would do.** On the Free plan it cannot charge, but it would use up the $100 credit, and the account
closes when that is gone. On the Paid plan it would charge.

- **Traffic watcher (not built):** CloudFront's numbers live in `us-east-1`, where this account may read them but not create
  an alarm. So a small scheduled job in `us-east-2` reads them every 10 minutes and emails above **10 GB in an hour**
  (version 2, 2027-01-01; version 1 used 35 GB in a day). The existing $2-a-day budget alert is the second line of
  defence, but can be a day late.
- **Stop switch:** a small CloudFront Function on `/media/*` that refuses every request when a stored flag is on. It also
  stops copies already in the cache. The planner keeps working. The watcher turns it on by itself at a hard limit.
- **Hard limit: stop at 30 GB an hour** ([research report § 0.6](AWS_RESEARCH_REPORT.md#06-rate-limits-and-abuse-protection-at-this-size)),
  and also at about 900 GB in a month. At the version 2 target of 100 people at once, each opening a new city every 15
  minutes, the free 1 TB lasts about 7.4 hours and then costs $11.60–$15.00 an hour, so the version 1 figure of 600 GB a
  day was far too loose. The owner chooses the final numbers. For scale, 30 GB an hour is about 88 city openings.
- **Fixed-price option:** CloudFront's flat-rate Free plan has no overage charges but includes only 100 GB a month
  (about 290 city openings). This account cannot use any flat-rate plan, Free or Paid.

## 7. Loading time: the real quality risk

Calculated, **not yet measured**. Download time for one whole city:

| Connection | Time |
|---|---|
| 100 Mbit/s | 24–31 s |
| 50 Mbit/s | 48–63 s |
| 25 Mbit/s | 97–125 s |

The flight starts before the download ends. To never wait while scrolling at the film's own speed, a visitor needs about
75–95 Mbit/s. Anyone slower, or anyone who scrolls faster, can reach a pause.

**Measure first**, at 25, 50 and 100 Mbit/s: seconds until the first movement, and the number and length of pauses in a
normal scroll through all four stops. This can be done locally, before AWS.

**If it feels slow, try in this order:**

1. Start the download earlier, and use the time visitors spend at each stop. No change to the picture.
2. Store the film more efficiently, using what neighbouring pictures share. Could make files much smaller, but it
   re-encodes them: accept only if the owner sees no difference side by side at full size.
3. Offer a lighter film **only** to slow connections. Everyone else keeps the full one.

The owner decides on 2 and 3. Films are never made smaller just to save hosting cost.

## 8. Links with the other documents

Done on 2026-12-29: `AWS_DEPLOYMENT_PLAN.md` §§ 0, 18, 26 and 27, `AWS_COST_AND_CAPACITY.md` § 2.1 and `INDEX.md` now
mention this plan. Two additions wait until the thing they describe exists:

| When | File | Add |
|---|---|---|
| M1 | `infra/terraform/README.md`, "While the app is still changing" | A new film or picture · Add it to the manifest, name it through `media()`, publish a new release |
| M3 | `AWS_OPERATIONS_RUNBOOK.md` | New section "Publish films": M3, rolling back, and the stop switch |

## 9. Decisions for the owner

1. **After 2027-04-23:** finish and launch before then, move to the Paid plan, or launch later on another budget? Decide
   by about 2027-03-15, so that the launch phases still fit.
2. **Who sees the films?** The landing pages would be public, so anyone can use up the traffic allowance. The deployment
   plan wants accounts by invitation only, but invitation codes are not built: today anyone who reaches the site can
   register ([plan § 21](AWS_DEPLOYMENT_PLAN.md#21-public-launch-security-and-abuse-prevention)).
3. **Which pages ship?** Fewer cities means less to upload and check, not lower quality.
4. **Licences:** some older opening films use Adobe Stock material, and anything a website shows can be downloaded.
   Check the licence terms for those before a public launch **[V]**.

## 10. Sources (read 2026-12-27)

[CloudFront pay-as-you-go prices](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/) ·
[CloudFront flat-rate plans](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/flat-rate-pricing-plan.html) ·
[Private S3 behind CloudFront](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html) ·
[Range requests](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RangeGETs.html) ·
[Versioned file names](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/UpdatingExistingObjects.html) ·
[AWS Free plan rules](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) ·
[CloudFront metrics](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/viewing-cloudfront-metrics.html)

Repository facts come from `origin/main` (infra docs, Terraform, nginx, Dockerfile) and the `landing/journey-openings`
worktree (film pages and files).
