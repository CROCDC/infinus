# Publishing API

How an agent (or anyone with a key) publishes and updates guides on a running
Infinus. Everything is JSON over HTTPS under `/api/v1`, authenticated with a
key. The guide format and its rules are the ones in
[CONTENT.md](CONTENT.md); the API only carries them.

## The short way

If you can run Python with this repository checked out, write the guide as a
directory (see CONTENT.md) and let the client do the rest:

```
INFINUS_API_KEY=inf_... python3 scripts/publish_guide.py path/to/muralla
```

It checks the directory locally, uploads only the media the server does not
already hold (in 512 KiB parts) and publishes. Run it again after any change.

## Keys

Send `Authorization: Bearer <key>` with every request. The server stores only
SHA-256 hashes of the keys it accepts, in `API_KEY_HASHES` (comma separated),
so the hash can live in the public `docker-compose.yml`. `make api-key` prints
a new key and its hash: give the key to the agent, add the hash, merge. To
retire a key, remove its hash. A missing or unknown key is `401`.

## Endpoints

| Method | Path                                    | Does                                    |
|--------|-----------------------------------------|-----------------------------------------|
| GET    | `/api/v1/guides`                        | Lists the guides; `broken` names any on disk that do not load |
| GET    | `/api/v1/guides/<guide>`                | The guide as a document (below)         |
| PUT    | `/api/v1/guides/<guide>`                | Publishes or replaces the whole guide   |
| DELETE | `/api/v1/guides/<guide>`                | Unpublishes it, media included          |
| GET    | `/api/v1/guides/<guide>/media`          | Media live and staged, with SHA-256     |
| PUT    | `/api/v1/guides/<guide>/media/<file>`   | Uploads one picture or audio file       |

`<guide>` is a slug (lower case letters, digits, hyphens). It is the guide's
URL: `/g/<guide>/`.

## Publishing, step by step

1. **Upload the media.** `PUT /api/v1/guides/muralla/media/torre-6.webp` with
   the file's bytes as the body. File names are lower case letters, digits,
   hyphens and underscores, then one of `.webp .jpg .jpeg .png .mp3 .m4a .ogg
   .opus .wav`. Uploads are staged: visitors see nothing yet.

   The proxy in front refuses request bodies over 1 MB, so send larger files
   in parts, each with `Content-Range: bytes <start>-<end>/<total>` (end
   inclusive), in order. A part answers `202` with `received`; the last one
   answers `201` with the file's `sha256`. A part that does not start where the
   upload stands answers `409` with `received`: carry on from there. Starting
   again from byte 0 is always allowed. Files are limited to 200 MB.

2. **Publish the document.** `PUT /api/v1/guides/muralla` with
   `Content-Type: application/json` and the document below. The server writes
   the guide's files, checks them with the same rules as a guide in the
   repository, and only then swaps them in for the live guide: `201` for a new
   guide, `200` for a replaced one. Anything wrong is `422` with the file and
   the reason, and the live guide stays as it was.

   Media the document names are taken from the staged uploads, or else from
   the live guide, so an update that changes only text uploads nothing. Media
   no longer named are dropped.

3. **To update**, `GET /api/v1/guides/muralla`, change the document and `PUT`
   it back. There is no partial update: the document is always the whole guide.

Use `GET .../media` to compare SHA-256s and skip uploads the server has.

## The document

```json
{
  "title": "La Gran Muralla",
  "subtitle": "Tramo Mutianyu",
  "place": "Beijing, China",
  "language": "es",
  "accent": "#9c3b22",
  "summary": "Un párrafo que presenta la guía.",
  "routes": [
    {"slug": "completo", "title": "Recorrido completo", "summary": "",
     "stops": ["puerta", "torre-6"]}
  ],
  "stops": [
    {"slug": "puerta", "title": "La puerta", "lat": 40.4319, "lon": 116.5638,
     "radius": 40, "text": "Primer párrafo.\n\nSegundo párrafo.",
     "audio": "puerta.mp3",
     "images": [
       {"src": "puerta-1.webp", "alt": "La puerta desde el estacionamiento",
        "caption": "La puerta al amanecer.", "credit": "Foto: Fulano"},
       "puerta-2.webp"
     ]},
    {"slug": "torre-6", "title": "Torre 6", "lat": 40.4342, "lon": 116.5665,
     "text": "Solo texto."}
  ]
}
```

- Required: `title`, at least one route with `slug`, `title` and `stops`, and
  at least one stop with `slug`, `title`, `lat`, `lon` and `text` or `audio`
  (or both).
- Optional: `subtitle`, `place`, `summary`, `language` (default `es`),
  `accent` (`#rrggbb`), a route's `summary`, a stop's `radius` (metres,
  default 35), `audio` and `images`. An image is a file name or an object with
  `src` and optional `alt`, `caption`, `credit`.
- `text` is plain paragraphs separated by a blank line.
- Every stop must be on a route; a stop may be on several. Unknown fields are
  refused, so a typo is a `422` rather than a field silently ignored.

## Errors

Always JSON: `{"error": "..."}`, plus `received` on a `409`. An answer that is
not JSON came from Cloudflare or nginx in front, not from the app. Cloudflare
answers `403` with `error code: 1010` to a client that sends a library's
default User-Agent (Python's urllib does): send one of your own.

| Status | Means                                                        |
|--------|--------------------------------------------------------------|
| 400    | The body is not JSON                                         |
| 401    | Missing or unknown key                                       |
| 404    | No such guide, or no such endpoint                           |
| 409    | An upload part out of order; `received` says where to resume |
| 413    | Request over 32 MB: send the file in parts                   |
| 422    | The guide or the upload breaks a rule; the message says which |

## Where guides live

In production the guides are on the `infinus-guides` docker volume, mounted at
`/data/guides`, so a deploy replaces the code and keeps the guides. They are
not in git: back the volume up if they matter. Production serves only the
volume; `content/guides/` in the repository is what a local `make dev`
serves, a place to try a guide before publishing it.
