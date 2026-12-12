# A likely war: WW2 story maker (Newport pilot)

Enter where you lived in 1939, your age and whether you were male or female, and
get one scrolling page that tells a likely Second World War story for someone
like you, with a map that follows you and credited period photos.

This is **Phase 1** of the plan: one pilot area (Newport and the old county of
Monmouthshire), hand-built facts, and the full reading experience. It is a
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

1. A form: town or postcode, age in September 1939, male or female, with a content note.
2. A page that picks the most likely path for that profile, says why, and offers the
   other paths someone like them might have taken.
3. Chapters from 1939 to 1946. Each has a date, a place, a short text, photos with
   credits, and links to its sources. The map flies to each place as you scroll and
   draws the journey.
4. **Forks** at events where many people died: battles (Normandy, 's-Hertogenbosch,
   the Reichswald, Bas Perrier, Broekhuizen, the Teutoburger Wald) and Newport's two
   deadliest air raids (31 May and 1 July 1941). The reader picks an outcome, or presses
   **Let fate decide**, which picks one weighted by the real losses. The odds and where
   they come from are shown on the card.
5. A **path bar** at the top shows each fork taken. Click one to go back and try the
   other branch. The URL holds the whole path, so any story can be shared or bookmarked.
6. An ending with links to CWGC, the IWM War Memorials Register and The National
   Archives for anyone looking for a real person. Nothing is scraped from those sites.

## Paths in the pilot

| Who (age in 1939) | Default path | Other paths |
| --- | --- | --- |
| Men 13 to 27 | Monmouthshire Regiment infantry: 2nd Battalion (Normandy to Hamburg), or 3rd Battalion (11th Armoured Division) for Usk, Abergavenny, Monmouth and Chepstow | 68th Searchlight Regiment, ROF Newport |
| Men 28 to 40 | 68th (Monmouthshire Regiment) Searchlight Regiment, Newport's own Territorial unit | infantry battalions, ROF Newport |
| Men 41 to 64 | ROF Newport gun factory and the Home Guard | home front |
| Women 13 to 40 | ROF Glascoed filling factory | ATS on an anti-aircraft gun site, ROF Newport |
| Women 41 to 50 | ROF Newport | ROF Glascoed |
| Children, older people | Home front in Newport | |

Teenagers get the home front until they turn 18, then join their path. Newport's air
raids are forks only for towns within 10 km of Newport. A place outside the pilot area
gets the Newport story, with a note.

## How it is built

```
data/seed/newport/   the knowledge base (YAML, hand-curated, every fact sourced)
  places.yaml        pilot gazetteer, with each town's Territorial battalion
  rules.yaml         which path fits an age and sex, call-up facts, stated assumptions
  paths.yaml         ordered chapters for each path
  chapters.yaml      chapter text, dates, places, sources, and fork odds
  images.yaml        photos, captions, credits and licence status
  sources.yaml       every source, with licence and date checked
data/schema.sql      PostGIS schema
warstories/          Python package
  kb.py              loads and validates the knowledge base
  story.py           builds a story from a profile and the choices taken
  geo.py             town or postcode to pilot place (postcodes.io, then PostGIS nearest)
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

Each fork in `chapters.yaml` has `odds`, a plain-English `odds_basis` and the sources
for it. Where a source gives a unit's or the town's losses, those are used (for example
about 300 casualties for the 2nd Monmouths in the Reichswald). Where it does not, the
odds are a stated estimate built from the division's totals. Outcomes with no figure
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

`tests/test_branches.py` walks every fork of every story for every pilot place and a
spread of ages, so a YAML edit that leaves a branch dangling fails here. GitHub runs the
tests on every pull request and push to `main` (the `image` workflow), before it builds
the image. Pull requests build for amd64 only, to keep them quick.

The app also runs without Docker or a database: `uvicorn warstories.web:app --reload`
reads the YAML directly. For the map in this mode, put Leaflet in `vendor/leaflet`:
`npm install --prefix /tmp/leaflet leaflet@1.9.4` and copy
`/tmp/leaflet/node_modules/leaflet/dist` to `vendor/leaflet`.

## Known gaps

- Five of the eight photos were matched by their Commons file title only. Run
  `verify-images` to confirm each one; failures are listed and stay out of the page.
- No Newport-specific wartime photos yet. Captions say so where a photo is from elsewhere.
- Newport Past and Newport's Dead are used for facts only; their reuse terms still need
  checking before any text or images from them are used.
- Battalion strength (800) and the one-month division loss rate are estimates, labelled
  as such on the fork cards.
- RAF, Royal Navy, Merchant Navy and the docks are not covered yet.
