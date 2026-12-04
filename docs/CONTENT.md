# Writing a guide

A guide is a directory. Its name is the guide's slug and its URL: a guide in
`muralla/` is served at `/g/muralla/`. Slugs are lower case letters, digits and
hyphens. Production receives guides through the publishing API
([API.md](API.md)), which carries exactly this format;
`scripts/publish_guide.py` sends a directory as it is. Locally, a directory
under `content/guides/` is what `make dev` serves.

```
content/guides/muralla/
  guide.yaml          the guide and its routes
  stops/
    puerta.md         one file per stop; the file name is the stop's slug
    torre-6.md
  media/              every picture and audio file the stops name
    puerta-1.webp
    puerta.mp3
```

Everything is checked before a guide is served: by the API before it swaps a
guide in, by the publishing script before it sends anything, and at startup for
whatever is on disk. A guide that breaks a rule below is refused with the file
and the reason, so it never reaches a visitor.

## guide.yaml

```yaml
title: La Gran Muralla          # required
subtitle: Tramo Mutianyu        # optional
place: Beijing, China           # optional, shown above the title
language: es                    # optional, default es; the pages' lang
accent: "#9c3b22"               # optional, the guide's colour
summary: >                      # optional
  Un párrafo que presenta la guía.
routes:                         # at least one
  - slug: completo              # a slug; "media" is reserved
    title: Recorrido completo   # required
    summary: De la puerta a la torre 20.   # optional
    stops: [puerta, torre-6, torre-14]     # in walking order
  - slug: corto
    title: Recorrido corto
    stops: [puerta, telesilla]
```

A stop may be on several routes, like a stop shared by two bus lines: it keeps
one number in the guide (the order in which the routes first reach it), and
its page links to the other routes it is on. Every stop file must be on at
least one route, and every stop a route lists must have a file.

## stops/&lt;stop&gt;.md

Front matter between `---` lines, then the text.

```markdown
---
title: Torre 6                  # required
lat: 40.43420                   # required, decimal degrees
lon: 116.56650                  # required
radius: 35                      # optional, metres; the GPS says "you are
                                # here" inside it (default 35)
audio: torre-6.mp3              # optional: mp3, m4a, ogg, opus or wav
images:                         # optional, as many as needed, in order
  - src: torre-6-norte.webp     # webp, jpg or png
    alt: La torre vista desde el norte     # what a screen reader says
    caption: Torre 6 al amanecer.          # optional
    credit: Foto de Fulano                 # optional
  - torre-6-detalle.webp        # a bare file name works too
---
First paragraph of the text.

Paragraphs are separated by a blank line. Formatting is not interpreted yet.
```

A stop must have text, audio, or both. Media paths are relative to `media/`
(a leading `media/` is accepted too) and cannot leave it.

## Practical notes

- Pictures: webp around 1600 px on the long side keeps pages light; the first
  picture met walking the routes in order is the guide's cover and link
  preview.
- Audio: mp3 or m4a at 64–96 kbps mono is plenty for a voice.
- Radius: 25–50 m in the open. Neighbouring stops should not overlap; where
  they do, the nearer one wins. Leaving a stop takes 1.5× its radius, so GPS
  drift at the edge does not make it flicker.
- Try it locally with `GUIDES_DIR=content/guides make dev`, or the dummy guide
  with `make demo`.
