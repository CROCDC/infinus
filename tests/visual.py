"""Visual regression: compare a screenshot against the committed baseline.

Until now the screenshots were a baseline for a person to diff during review,
which catches a change only if somebody looks. This makes a visual change fail
the build.

Three things make that workable rather than maddening:

* **Dynamic regions are masked.** A countdown and a timestamp change every run,
  so they are painted over before the comparison. What is left is layout and
  colour, which is what a visual regression actually means.
* **A tolerance.** Not for run-to-run noise: rendered twice in the same image, a
  page comes out bit-identical, and the one page that did not was a mask whose
  box moved, which is fixed below rather than tolerated. The tolerance is there
  for the renderer the pipeline happens to run on — the same page on two
  architectures disagrees on up to 17% of its pixels, by no more than two levels
  of 255 on any of them. So it is a tolerance on how *different* a pixel may be,
  not on how *many* may differ, and the two are set accordingly.
* **A baseline per renderer.** The same page is not the same pixels on two
  operating systems: the site asks for Georgia and Helvetica Neue as its
  fallbacks, macOS has them and the Debian container does not, so the container
  reflows every paragraph in DejaVu and the home page comes out 463px taller.
  One committed set could therefore only ever be green in one place — the
  screenshots live under ``screenshots/<platform>/`` so the laptop and CI each
  compare against a baseline their own renderer produced.

Set ``UPDATE_SCREENSHOTS=changed`` to rewrite the baseline after an intended
change — ``make screenshots`` locally, ``make screenshots-ci`` for the
container's set, both of which default to it. It rewrites only a shot that is
missing or would fail, so the diff holds the screens that moved and nothing
else; ``UPDATE_SCREENSHOTS=1`` rewrites every shot, for a renderer bump.
"""

from __future__ import annotations

import os
import pathlib
import sys
from typing import Any

from PIL import Image, ImageChops

#: Which committed set to compare against. Overridable so a run can be pointed
#: at another renderer's baseline (that is how CI's set is regenerated).
RENDERER = os.environ.get("SCREENSHOT_RENDERER") or sys.platform

BASELINE = pathlib.Path(__file__).parent / "screenshots" / RENDERER

#: ``changed`` rewrites only what the gate would reject. A full rewrite dirties
#: every file — the PNG encoder and sub-tolerance noise touch bytes on pages
#: nobody changed — and that churn buries the screens that really moved.
UPDATE = os.environ.get("UPDATE_SCREENSHOTS", "")

#: A pixel counts as changed above this per-channel difference.
#:
#: Both numbers were measured rather than guessed, because both of them decide
#: what the gate is blind to. Two renders of the same page in the same image
#: come out bit-identical — 110 of 111 pages, with the last one accounted for
#: below. What is not bit-identical is the same page rendered on two
#: architectures: up to 17% of its pixels disagree, and every one of those
#: disagreements is within two levels of 255. So the whole cross-architecture
#: difference dies at a tolerance of 4, and this sits at twice that.
#:
#: It used to sit at 24, which let a channel shift by 9% without counting: a
#: colour changed everywhere and nowhere near a layout change could repaint the
#: whole page and still pass.
CHANNEL_TOLERANCE = 8
#: And the shot fails above this share of changed pixels. A real layout change
#: moves thousands of pixels. This used to sit at 0.2%, four times the worst
#: noise the suite could produce — the mask wobble described below, which
#: reached 0.03% on a narrow viewport. That wobble is fixed rather than
#: tolerated now, so what is left to absorb is nothing at all.
MAX_CHANGED = 0.0005

#: Regions whose content is expected to differ every run: a countdown, a
#: timestamp, the answer options — which are shuffled per attempt on purpose, so
#: their text is different every time by design — and the survey link, which
#: carries the live server's random port and a fresh token.
#:
#: They are masked, not skipped: the mask is painted at the element's own box,
#: so a layout change still moves the grey rectangle and still fails.
#: ``.admin-when`` is a class carried by nothing but a rendered date, and it
#: exists for this list. The wall clock inside an admin page is the quietest
#: way a baseline rots: the fixture starts its attempt now, so the shot holds
#: today's date, and every one of these went red the following morning for a
#: change nobody made. Masking the element rather than skipping the page keeps
#: the layout under comparison — the grey rectangle still moves if the row does.
#:
#: ``nexttech-footer`` is the one thing on the page this repository does not
#: serve: the credit is drawn by a script from nexttech.com.ar. Its box is
#: reserved in the stylesheet, so the layout is compared either way, but what
#: is drawn inside belongs to another site and may change without a commit here.
#:
#: ``audio`` is drawn by the browser itself: its controls are not this
#: stylesheet's, and its time readout depends on how much of the file the
#: browser chose to fetch before the shot.
DYNAMIC = ["#exam-clock", ".admin-card-sub", "#exam-progress", ".exam-choice",
           ".admin-link-input", ".admin-when", "nexttech-footer", "audio"]

#: Animation caught mid-flight is the other source of noise: the public pages
#: fade their sections in on scroll and count numbers up, so two runs of the
#: same code disagree by a percent or so. Freezing them is what makes a real
#: change stand out from the churn.
_STILL = """
*, *::before, *::after {
  animation: none !important;
  transition: none !important;
  animation-duration: 0s !important;
  transition-duration: 0s !important;
  caret-color: transparent !important;
}
.reveal, .reveal-hero {
  opacity: 1 !important;
  transform: none !important;
}
/* A mask is painted over the element's own box, so an inline element whose
   text changes every run paints a differently sized rectangle every run. The
   timestamps do exactly that: eleven characters of which eight are digits, and
   in a proportional face no two digits are the same width, so the grey box
   breathed a few pixels between two renders of a page nobody had touched. That
   was the entire noise floor of this suite — every other page was identical to
   itself. Tabular figures make every digit the same width, which is what makes
   that box the same box twice. */
#exam-clock, .admin-when, .admin-card-sub {
  font-variant-numeric: tabular-nums !important;
  font-feature-settings: "tnum" 1 !important;
}
"""


def settle(page: Any) -> None:
    """Stop everything that moves, and let what already started finish.

    The stylesheet handles animation and transition. Counters are the exception:
    they rewrite their own text frame by frame, which no stylesheet can stop, so
    those are jumped straight to their final value. That is also what keeps this
    quick — waiting out every page would have added a minute to the suite for
    the two pages that need it.
    """
    page.add_style_tag(content=_STILL)
    landed = page.evaluate("""async () => {
        // The photos are lazy, and a full-page shot never scrolls to them:
        // without this they would be captured as empty boxes, or half loaded.
        document.querySelectorAll('img').forEach(img => { img.loading = 'eager'; });
        await Promise.all([...document.images].map(img => img.decode().catch(() => {})));
        // A full-page shot never scrolls, so a section below the fold would
        // be captured in its waiting state: hidden, undrawn, needles at rest.
        document.querySelectorAll('.reveal, .reveal-hero')
            .forEach(node => node.classList.add('is-visible'));
        const counters = document.querySelectorAll('[data-target]');
        counters.forEach(node => { node.textContent = node.dataset.target; });
        return counters.length;
    }""")
    # One frame for the injected stylesheet to take, and a moment more only
    # where something was mid-count.
    page.wait_for_timeout(200 if landed else 60)


def _mask(page: Any, selectors: list[str] | None) -> list[Any]:
    masks = []
    for selector in (selectors if selectors is not None else DYNAMIC):
        locator = page.locator(selector)
        if locator.count():
            masks.append(locator)
    return masks


def _changed_share(baseline: Image.Image, shot: Image.Image) -> float:
    if baseline.size != shot.size:
        return 1.0
    difference = ImageChops.difference(baseline.convert("RGB"),
                                       shot.convert("RGB"))
    # Thresholded per channel, then counted from the histogram: a pixel is
    # either changed or it is not, and a histogram counts that without walking
    # three million tuples in Python.
    changed_mask = None
    for band in difference.split():
        band_mask = band.point(lambda v: 255 if v > CHANNEL_TOLERANCE else 0)
        changed_mask = (band_mask if changed_mask is None
                        else ImageChops.lighter(changed_mask, band_mask))
    changed = changed_mask.histogram()[255] if changed_mask else 0
    return changed / (shot.width * shot.height)


def check_screenshot(page: Any, name: str, *, full_page: bool = True,
                     mask: list[str] | None = None) -> None:
    """Compare the page against its baseline for this renderer."""
    BASELINE.mkdir(parents=True, exist_ok=True)
    target = BASELINE / f"{name}.png"
    settle(page)
    shot = page.screenshot(full_page=full_page, mask=_mask(page, mask),
                           mask_color="#7f7f7f")

    if UPDATE and (UPDATE != "changed" or not target.exists()):
        target.write_bytes(shot)
        return

    # Establishing a missing baseline on the fly would make this pass while
    # comparing against nothing — and in CI, where the container is thrown away
    # after the run, it would do that on every build. A page whose baseline was
    # never rendered for this platform is a hole in the gate, so it says so.
    if not target.exists():
        raise AssertionError(
            f"No {RENDERER} baseline for {name}: nothing was compared. "
            f"Render one with UPDATE_SCREENSHOTS=1 (make screenshots, or "
            f"make screenshots-ci for the container's set) and commit it.")

    import io

    share = _changed_share(Image.open(target), Image.open(io.BytesIO(shot)))
    if share <= MAX_CHANGED:
        return
    if UPDATE:
        target.write_bytes(shot)
        return

    actual = BASELINE / f"{name}.actual.png"
    actual.write_bytes(shot)
    raise AssertionError(
        f"{name} changed visually: {share:.2%} of pixels differ "
        f"(tolerated {MAX_CHANGED:.2%}). The new render is at {actual.name}; "
        f"if the change is intended, rerun with UPDATE_SCREENSHOTS=changed.")
