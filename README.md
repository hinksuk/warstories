# A likely war: WW2 story maker

Enter where you lived in 1939, your age and whether you were male or female, and
get one scrolling page that tells a likely Second World War story for someone
like you, with a map that follows you and credited period photos.

It covers the whole United Kingdom: a national layer (the Territorial division of
every county, the RAF, the Royal Navy, the women's services, the Land Army, Bevin Boys,
war work and the home front, plus the heaviest air raids) with areas covered in more
depth on top. Newport and the old county of Monmouthshire is the first such area. It is a
not-for-profit prototype. Every story is "a likely war for someone like you",
not the record of a real person.

## Run it

You need Docker with Compose.

```sh
cp .env.example .env          # optional, everything in it is optional
docker compose up --build
```

Open <http://localhost:8000>. Compose starts three containers:

| Service | What it does |
| --- | --- |
| `db` | PostgreSQL with PostGIS: the knowledge base and the cache of written chapters |
| `data` | Data scripts. On start it loads `data/seed` into PostGIS, then exits |
| `web` | The web app and JSON API (FastAPI), on port 8000 |

Then, once, on a machine that can reach Wikimedia:

```sh
docker compose run --rm data verify-images   # checks each photo's licence on Commons and downloads a copy
docker compose restart web
```

Until you run it, photos load straight from Wikimedia Commons.

After editing anything under `data/seed`, reload it:

```sh
docker compose run --rm data check       # validate the YAML
docker compose run --rm data load-seed   # load it into PostGIS
docker compose restart web
```

In dev mode (below) this happens by itself when you save the file.

## Develop without rebuilding

`docker compose up --build` bakes your code into the image, so every change means a
rebuild. For day-to-day work use dev mode instead. It mounts your working copy into the
containers and runs the server with live reload:

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build   # first time
docker compose -f docker-compose.yml -f docker-compose.dev.yml up            # after that
```

| You change | What happens | Rebuild? |
| --- | --- | --- |
| `warstories/*.py` | the server restarts in a second or two | no |
| `data/seed/**/*.yaml` | the server restarts and reloads the seed into PostGIS | no |
| `static/` (HTML, CSS, JS) | shows on the next browser refresh | no |
| `requirements*.txt` or `Dockerfile` | | yes, add `--build` |

If the YAML has a mistake, the web log says what it is and PostGIS keeps the last good
copy. To save typing, put `COMPOSE_FILE=docker-compose.yml:docker-compose.dev.yml` in
`.env` (use `;` instead of `:` on Windows), and plain `docker compose up` then means dev
mode. On Docker Desktop for Windows, if saving a file does not trigger a reload, also add
`WATCHFILES_FORCE_POLLING=true` to `.env`.

Run the tests in the dev container (no local Python needed), while the stack is up or not:

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml run --rm --no-deps web pytest -q
```

The Dockerfile installs dependencies before it copies any code, so even a full rebuild
only redoes the last few quick steps unless `requirements*.txt` changed.

### Published image

The `image` workflow (`.github/workflows/image.yml`) runs the tests and publishes the
image to GitHub Container Registry. A version tag such as `v0.1.0` publishes
`ghcr.io/hinksuk/warstories:0.1.0` and `:latest`; every push to `main` publishes `:main`.
To run the published image instead of building locally, set `image:
ghcr.io/hinksuk/warstories:latest` on the `web` and `data` services in
`docker-compose.yml` (and `docker login ghcr.io` first while the package is private).

## What a reader sees

1. A form: town or postcode, age in September 1939, male or female, an optional branch
   of service (Army, RAF, Navy, ATS, WAAF, Wrens, Land Army, war work, mining, home
   front), and a content note. The emblems are simple original drawings: the services'
   own badges carry the Crown and need Ministry of Defence permission to use.
2. A page that picks the most likely path for that profile, says why, and offers the
   other paths someone like them might have taken.
3. Chapters from 1939 to 1946. Each has a date, a place, a short text, photos with
   credits, and links to its sources. The map flies to each place as you scroll and
   draws the journey.
4. **Forks** at events where many people died: battles (Dunkirk, Gazala, El Alamein,
   Sicily, Salerno, Normandy, the Reichswald and more), the fall of Singapore and the
   Burma Railway, Bomber Command and the Battle of the Atlantic, and the heaviest air
   raids (London, Coventry, Clydebank, Belfast, Hull, Plymouth and 15 others). The reader picks an outcome, or presses
   **Let fate decide**, which picks one weighted by the real losses. The odds and where
   they come from are shown on the card.
5. A **path bar** at the top shows each fork taken. Click one to go back and try the
   other branch. The URL holds the whole path, so any story can be shared or bookmarked.
6. An ending with links to CWGC, the IWM War Memorials Register and The National
   Archives for anyone looking for a real person. Nothing is scraped from those sites.
7. "Memories from people who were there": links to the BBC's WW2 People's War archive,
   for the reader's county, area or unit where we have them, and always to the archive
   itself. The stories belong to their writers, so they are linked, never copied. Add
   links as `memories: [{title, url}]` on a county, area or path.

## Paths

Ages are age in September 1939. The default comes first; the others are offered as
"other paths someone like you might have taken".

| Who | Great Britain | Northern Ireland (no conscription) |
| --- | --- | --- |
| Men 13 to 27 | The county's Territorial division; RAF Bomber Command, Royal Navy, mining (coalfield counties), Bevin Boys (aged 18 from 1943), war work | War work (Harland & Wolff and others); the 38th (Irish) Brigade, RAF, Navy |
| Men 28 to 40 | The county's division; Navy, RAF, mining, war work | As above |
| Men 41 to 64 | War work and the Home Guard; mining | War work |
| Women 13 to 40 | War work at the nearest Royal Ordnance Factory; ATS, WAAF, WRNS, Land Army | War work; WAAF, WRNS, Land Army |
| Women 41 to 50 | War work; Land Army | War work (to 45) |
| Children, older people | The home front in their town | The home front |

Counties map to divisions in `data/seed/national/counties.yaml`: for example the 50th
(Northumbrian) for Northumberland and Durham, the 51st (Highland), the 15th (Scottish)
for Glasgow and the Clyde, the 18th for East Anglia (Singapore and the Burma Railway),
the 53rd (Welsh) for Wales. Someone too young at first gets the home front until 18,
then joins; if their division was gone by then (the 42nd, 18th, 50th and 59th were
broken up or lost), the story moves them to a division still fighting, and says so.
Air raids are forks only for towns within a few miles of the raid.

The Newport area keeps its own, more local paths (the Monmouthshire Regiment
battalions, the 68th Searchlight Regiment, ROF Newport and ROF Glascoed).

## How it is built

```
data/seed/            the knowledge base (YAML, hand-curated, every fact sourced)
  national/          the whole UK
    places.yaml      gazetteer of about 600 towns, each with its 1939 county
    counties.yaml    county -> nation, Army division path, coalfield flag
    rules.yaml       which path fits an age, sex and nation; stated assumptions
    paths.yaml       ordered chapters for each path
    chapters/        chapter text, dates, places, sources and fork odds
    homes.yaml       the home-front chapters every town gets
    raids.yaml       the heaviest raids: casualties, population, radius (forks are generated)
    workplaces.yaml  Royal Ordnance Factories, shipyards, coalfields
    images.yaml, sources.yaml
  areas/newport/     an area in more depth: same file names, plus area.yaml.
                     Its rules replace the national rules for its towns, its home
                     chapters replace the national ones, its raids apply only there.
                     Ids must be unique across all layers.
data/schema.sql      PostGIS schema
warstories/          Python package
  kb.py              loads and validates the knowledge base
  story.py           builds a story from a profile and the choices taken
  geo.py             town or postcode to the nearest town in the gazetteer (postcodes.io)
  writer.py          optional AI writer with a fact checker and cache
  web.py             FastAPI app and API
  cli.py             data scripts: check, load-seed, verify-images
static/              the page (plain HTML, CSS and JS, Leaflet for the map)
tests/               pytest (story rules, every branch of every story, the API)
docker-compose.dev.yml  dev mode: live reload, no rebuilds
```

API: `GET /api/story?place=Newport&age=19&sex=m&path=mons2&choices=survived,wounded`
returns the chapters up to the next fork, the fork's outcomes and odds, the choices
taken, the other paths, and all sources.

### Fork odds

Each fork in a chapter file has `odds`, a plain-English `odds_basis` and the sources
for it. Where a source gives a unit's or the town's losses, those are used (for example
about 300 casualties for the 2nd Monmouths in the Reichswald). Where it does not, the
odds are a stated estimate built from the division's totals (a full-strength
infantry division is taken as 18,347 men), or from a neighbouring division's losses.
Air-raid odds are generated from the raid's killed, injured and bombed-out figures and
the town's 1931 population. Outcomes with no figure
(such as people bombed out) can be chosen but are never picked by fate.

### Optional AI writer

Set `STORY_WRITER=claude` and an Anthropic credential (`ANTHROPIC_API_KEY` in `.env`)
to have Claude (`claude-opus-5-5` by default) rewrite each chapter from its facts. A
checker rejects any draft that adds a number or proper name not in the facts, and falls
back to the hand-written text. Accepted chapters are cached in PostGIS, so each branch is
written once. The page marks AI-written chapters and shows the facts on hover. Off by
default; the hand-written text is the prototype's main voice.

### Maps

The map uses OpenStreetMap tiles by default (fine for light local use). To add a 1940s
layer, set `HISTORIC_TILE_URL` to a tile URL template for a National Library of Scotland
historic OS layer (for example through MapTiler, which needs a free key and is limited to
non-commercial use). The page then shows a "1940s map" toggle.

## Run the tests

The quickest check after any change, in dev mode or with Python on your machine:

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest                              # about two seconds, no database or browser
python -m warstories.cli check      # validate the YAML and print a summary
```

`tests/test_branches.py` walks every fork of every story for one town of each county
(and each mix of nearby raids) and a
spread of ages, so a YAML edit that leaves a branch dangling fails here. GitHub runs the
tests on every pull request and push to `main` (the `image` workflow), before it builds
the image. Pull requests build for amd64 only, to keep them quick.

The app also runs without Docker or a database: `uvicorn warstories.web:app --reload`
reads the YAML directly. For the map in this mode, put Leaflet in `vendor/leaflet`:
`npm install --prefix /tmp/leaflet leaflet@1.9.4` and copy
`/tmp/leaflet/node_modules/leaflet/dist` to `vendor/leaflet`.

## Known gaps

- Army stories follow one division per county from start to finish. Real soldiers were
  often posted elsewhere; Regular battalions, armour, artillery, airborne forces, the
  Far East (except the 18th Division), Burma and Kohima are not covered yet.
- Some division chapters have no casualty figure for a battle; their odds are labelled
  estimates. The 56th (London) Division has no published figures in the sources used.
- Air raids cover the 23 heaviest raids or blitzes. Towns such as Leeds, Edinburgh,
  Newcastle, Sunderland, Middlesbrough, Great Yarmouth, Lowestoft and Dover still need
  raid data.
- War work uses the nearest Royal Ordnance Factory, coalfield or shipyard. Private
  aircraft, vehicle and engineering factories, which employed far more people, are not
  in the data yet.
- The Merchant Navy, the docks, the Fire Service, ARP wardens and nursing are not paths yet.
- The Channel Islands (occupied) and the Isle of Man are not covered.
- Five of the eight photos were matched by their Commons file title only. Run
  `verify-images` to confirm each one; failures are listed and stay out of the page.
- Newport Past and Newport's Dead are used for facts only; their reuse terms still need
  checking before any text or images from them are used.
