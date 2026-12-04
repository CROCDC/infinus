# Infinus — Project Conventions

Same stack and pipeline as `luolhasso` (itself a copy of `kailua-sailing-web`),
grown into an app that serves guides from content on disk.

## Layout

```
app/
  __init__.py       # exposes app = create_app()
  factory.py        # app factory, config from the environment, loads the guides
  content.py        # the guide format: model, loader, validation (docs/CONTENT.md)
  maps.py           # a guide's stops projected onto a plain SVG plan
  routes.py         # register_routes(app): pages, media, health
  api.py            # the publishing API: key check, endpoints (docs/API.md)
  publish.py        # API documents to guide directories, staged media, swaps
  templates/        # Jinja2: base, index, guide, stop, 404 and partials
  static/css|js|img # one stylesheet, one script, the favicon
  static/fonts      # self-hosted Cormorant Garamond and Jost (OFL), so every
                    # renderer draws the same type
content/guides/     # guides served by a local `make dev`; production serves
                    # the infinus-guides volume, written by the API
tests/
  fixtures/guides/demo/   # the dummy guide every test runs against
  test_content.py         # the format: what loads, every way a guide is refused
  test_http_endpoints.py  # every route through the test client
  test_responsive.py      # every page x viewport (overflow + visual baseline),
                          # the GPS locator and the gallery in Firefox
  visual.py               # baseline comparison, copied from Kailua
  screenshots/linux/      # baseline rendered in the app image (see below)
scripts/gate.sh           # what the Gate workflow and Jenkins both run
scripts/publish_guide.py  # sends a guide directory through the API
```

## Guides

- Content, not code: a new place is a directory in the format of
  `docs/CONTENT.md`, published through the API (`docs/API.md`). Production
  keeps guides on the `infinus-guides` volume, outside git and the image.
- The API never writes into a live guide: it builds the new one beside it,
  loads it with the same loader, and swaps directories. Every publish rewrites
  `.published`, and each gunicorn worker reloads when it changes.
- Guide → routes → stops. A stop can be on several routes (hop-on hop-off) and
  has text, audio or both, and any number of pictures.
- `GuideLibrary` is the only thing the pages ask for guides. It reads the disk
  once at startup; a database or an editor would replace it, not the pages.
- The tests never read `content/`: they set `GUIDES_DIR` to the dummy guide, so
  writing a guide does not move a screenshot. `test_the_shipped_guides_load`
  is what checks the real ones.

## GPS

- Matching runs in the browser and the position never leaves the phone: no
  endpoint receives it and nothing logs it.
- A stop is "here" inside its radius and stops being so at 1.5× the radius.
- Following is remembered in `localStorage`, so the next page keeps following
  without the visitor pressing the button again; visited stops are too.
- The plan is SVG drawn by `maps.py`, not map tiles: tiles are a third-party
  request (blocked in China), and they would move the visual baseline.

## Code

- Python 3.12, type hints everywhere, PEP 8 at 100 columns (`make lint`).
- Coverage of `app/` is 100% with branches, enforced by `.coveragerc` inside
  the gate.
- Frontend: CSS custom properties, no JS frameworks, mobile first. Each guide
  sets `--accent`. The pages work without JavaScript except the locator and
  the gallery buttons, which only appear with it.

## Configuration

| Variable     | Purpose                                                     |
|--------------|-------------------------------------------------------------|
| `SITE_URL`   | Absolute base for link previews and canonical URLs           |
| `GUIDES_DIR` | Where the guides are; defaults to `content/guides/`          |
| `API_KEY_HASHES` | SHA-256 of each publishing key, comma separated          |
| `SECRET_KEY` | Flask secret                                                |

## Writing

- Code, comments and `.md` files are in English; the site's copy is Spanish.
- Comments explain *why*, not *what*. None in anything a visitor can read:
  the templates and everything under `app/static/`.
- Commit messages carry no tool or co-author trailers. Never `git push --force`.
- Plans live in `/plans/` (gitignored), never in `docs/`.

## Shipping to production

1. Work on a branch and open a pull request to `main`.
2. The **Gate** workflow runs `scripts/gate.sh` in the app image. GitHub Free
   does not enforce checks, so never merge on a red or pending Gate.
3. Merging is the deploy. Jenkins on the Pi (job `infinus-web-prod`) polls
   `main` every two minutes, builds the image, runs the gate again and
   `docker compose up -d` behind nginx-proxy on port 7004. The **Deploy**
   workflow deploys nothing: it waits until `/health` on the live site reports
   the merged commit. Green means production is serving it; red means nothing
   shipped and the site still runs the previous image.
4. Never deploy by hand on the Pi. If the pipeline is broken, fix the
   pipeline. It holds no secrets: the repository is public and Jenkins pulls.
   The publishing keys are not secrets of the pipeline either: only their
   hashes are deployed.

## Visual baselines

The gate compares every page against `tests/screenshots/linux/`, which only
the app image can render. Do not commit a render made with a local browser.

- With docker: `make screenshots-ci`.
- Without docker: push the UI change; a red Gate uploads the new renders as
  the `renders-that-differ` artifact. If the change is intended, push a commit
  whose message contains `UPDATE_SCREENSHOTS`. That run rewrites only the
  shots that moved, re-checks them and commits them to the branch as
  `github-actions[bot]`. Pull before pushing again.
- `tests/screenshots/darwin/` is the owner's Mac set; `make screenshots`
  there renders it.
