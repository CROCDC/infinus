# Infinus

Walking guides for any place, hop-on hop-off style: a guide is a set of routes,
each route a list of stops, and each stop can be read, heard, or both, with as
many pictures as it needs. The phone's GPS tells the visitor which stop they are
at. Live at <https://infinus.nexttech.com.ar>.

Flask, plain CSS and JavaScript, self-hosted fonts. No database: a guide is a
directory of YAML, text and media (format in [docs/CONTENT.md](docs/CONTENT.md)).
Guides reach production through a publishing API with a key
([docs/API.md](docs/API.md)) and live on a docker volume.

## Run it

```
make install   # virtualenv, dependencies, Firefox for the browser tests
make dev       # local server on a random port, serving content/guides/
make demo      # the same, serving the dummy guide the tests use
make test-fast # everything except the browser tests
make coverage  # the same suite with coverage (100% of app/ is required)
make gate      # what the pipeline runs
make api-key   # a new publishing key and the hash to deploy
```

## Ship it

Open a pull request to `main` and wait for the **Gate** check. Merging is the
deploy: Jenkins on the Pi picks up `main` within a couple of minutes, builds
the image, runs the gate again and brings the site up. The **Deploy** check
turns green once the live site reports the merged commit at `/health`.

Details, including how the visual baselines are updated, are in
[docs/CONVENTIONS.md](docs/CONVENTIONS.md).

## Configuration

| Variable     | Purpose                                                     |
|--------------|-------------------------------------------------------------|
| `SITE_URL`   | Absolute base for link previews and canonical URLs           |
| `GUIDES_DIR` | Where the guides are; defaults to `content/guides/`          |
| `API_KEY_HASHES` | SHA-256 of each publishing key, comma separated          |
| `SECRET_KEY` | Flask secret                                                |
