"""Every page x every viewport, then what only a browser can check: GPS and gallery."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, Page

from pages import PUBLIC_PAGES, VIEWPORTS, page_slug
from visual import check_screenshot

_PAGES = [(page_slug(p), p) for p in PUBLIC_PAGES]

#: Points of the dummy guide, and one far from all of them.
ENTRADA = {"latitude": 40.43190, "longitude": 116.56380}
TORRE_6 = {"latitude": 40.43420, "longitude": 116.56650}
#: 50 m north of La entrada: outside its 40 m, inside the 60 m it takes to leave.
NEAR_ENTRADA = {"latitude": 40.43235, "longitude": 116.56380}
#: About 280 m from La entrada, the nearest stop, and inside no radius.
BETWEEN = {"latitude": 40.43000, "longitude": 116.56600}


@pytest.mark.parametrize("page_name,path", _PAGES)
@pytest.mark.parametrize("viewport_name,width,height", VIEWPORTS)
def test_page_responsive(live_server: str, browser_instance: Browser, page_name: str,
                         path: str, viewport_name: str, width: int, height: int) -> None:
    context = browser_instance.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    try:
        page.goto(f"{live_server}{path}", wait_until="networkidle")
        scroll_width = page.evaluate("document.documentElement.scrollWidth")
        assert scroll_width <= width + 1, (
            f"Horizontal overflow on {path} @ {viewport_name}: {scroll_width}px > {width}px")
        check_screenshot(page, f"{page_name}-{viewport_name}")
    finally:
        context.close()


#: A geolocation the test moves by hand. Playwright's own emulation never
#: reaches watchPosition in the Firefox the gate runs (Chromium's does), so the
#: page is handed this one instead: what is under test is the page's sums and
#: what it shows, not the browser's location provider. The position is kept in
#: sessionStorage so it survives a navigation, as a real one would.
_FAKE_GPS = """
(() => {
  const key = "__fake_gps";
  const watchers = new Map();
  let next = 1;
  const here = () => JSON.parse(sessionStorage.getItem(key) || "%s");
  const fix = () => ({ coords: { ...here(), accuracy: 5 }, timestamp: Date.now() });
  const geolocation = {
    getCurrentPosition(ok) { setTimeout(() => ok(fix()), 0); },
    watchPosition(ok) {
      const id = next++;
      watchers.set(id, ok);
      setTimeout(() => watchers.has(id) && ok(fix()), 0);
      return id;
    },
    clearWatch(id) { watchers.delete(id); }
  };
  Object.defineProperty(navigator, "geolocation", { value: geolocation, configurable: true });
  window.__moveTo = (where) => {
    sessionStorage.setItem(key, JSON.stringify(where));
    watchers.forEach((ok) => ok(fix()));
  };
})();
"""


class Phone:
    """A phone that has already allowed this site to read its position."""

    def __init__(self, context: Any, where: dict[str, float]) -> None:
        self.context = context
        context.add_init_script(_FAKE_GPS % json.dumps(where).replace('"', '\\"'))

    def new_page(self) -> Page:
        return self.context.new_page()

    def set_geolocation(self, where: dict[str, float]) -> None:
        for page in self.context.pages:
            page.evaluate("where => window.__moveTo(where)", where)


@pytest.fixture()
def phone(browser_instance: Browser) -> Iterator[Phone]:
    context = browser_instance.new_context(viewport={"width": 390, "height": 844})
    try:
        yield Phone(context, ENTRADA)
    finally:
        context.close()


def status(page: Page) -> str:
    return page.locator("[data-status]").text_content() or ""


def test_the_locator_finds_the_stop_you_are_at(live_server: str, phone: Any) -> None:
    page = phone.new_page()
    page.goto(f"{live_server}/g/demo/", wait_until="networkidle")
    assert page.locator(".is-here").count() == 0
    page.locator("[data-locate]").click()
    page.wait_for_function("document.querySelector('[data-status]').textContent.includes('Estás')")
    assert status(page) == "Estás en La entrada, la parada 1."
    # The card on each route that has it, and its mark on the plan.
    assert page.locator(".stop-card.is-here").count() == 2
    assert page.locator(".plan-stop.is-here").get_attribute("data-stop") == "entrada"
    assert page.locator("[data-you]").is_visible()
    assert page.locator("[data-locate]").get_attribute("aria-pressed") == "true"


def test_leaving_a_stop_takes_a_margin_then_names_the_nearest(
        live_server: str, phone: Any) -> None:
    page = phone.new_page()
    page.goto(f"{live_server}/g/demo/", wait_until="networkidle")
    page.locator("[data-locate]").click()
    page.wait_for_function("document.querySelector('.plan-stop.is-here')")

    # A few metres of GPS drift at the edge must not drop the stop.
    phone.set_geolocation(NEAR_ENTRADA)
    page.wait_for_timeout(300)
    assert status(page) == "Estás en La entrada, la parada 1."

    phone.set_geolocation(BETWEEN)
    page.wait_for_function(
        "document.querySelector('[data-status]').textContent.includes('cercana')")
    assert status(page) == "La parada más cercana es La entrada, a 280 m."
    assert page.locator(".is-here").count() == 0
    # Where you have been stays marked.
    assert page.locator(".plan-stop.is-visited").get_attribute("data-stop") == "entrada"

    phone.set_geolocation(TORRE_6)
    page.wait_for_function("document.querySelector('.plan-stop.is-here')")
    assert page.locator(".plan-stop.is-here").get_attribute("data-stop") == "torre-6"


def test_following_carries_over_to_the_next_page_until_switched_off(
        live_server: str, phone: Any) -> None:
    page = phone.new_page()
    page.goto(f"{live_server}/g/demo/", wait_until="networkidle")
    page.locator("[data-locate]").click()
    page.wait_for_function("document.querySelector('.is-here')")

    page.goto(f"{live_server}/g/demo/largo/entrada", wait_until="networkidle")
    here = page.locator("[data-here]")
    here.wait_for(state="visible")
    assert here.text_content() == "Estás en esta parada."

    page.goto(f"{live_server}/g/demo/largo/torre-6", wait_until="networkidle")
    here.wait_for(state="visible")
    assert here.text_content() == "Estás en La entrada, la parada 1."
    here.locator("a").click()
    page.wait_for_url("**/g/demo/largo/entrada")

    page.locator("[data-locate]").click()
    assert page.locator("[data-locate]").get_attribute("aria-pressed") == "false"
    assert page.locator("[data-here]").is_hidden()
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(300)
    assert page.locator("[data-here]").is_hidden()
    assert "Activá la ubicación" in status(page)


def test_without_permission_the_locator_says_so(live_server: str,
                                                browser_instance: Browser) -> None:
    context = browser_instance.new_context(viewport={"width": 390, "height": 844})
    page = context.new_page()
    try:
        page.goto(f"{live_server}/g/demo/", wait_until="networkidle")
        # Firefox has no prompt to answer under automation, so the refusal
        # is stood in for by a geolocation that always refuses.
        page.evaluate("""() => {
            navigator.geolocation.watchPosition = (ok, fail) => {
                setTimeout(() => fail({ code: 1 }), 0);
                return 1;
            };
        }""")
        page.locator("[data-locate]").click()
        page.wait_for_function(
            "document.querySelector('[data-status]').textContent.includes('permiso')")
        assert page.locator("[data-locate]").get_attribute("aria-pressed") == "false"
    finally:
        context.close()


def test_the_gallery_counts_and_steps_through_the_pictures(live_server: str,
                                                           browser_instance: Browser) -> None:
    context = browser_instance.new_context(viewport={"width": 390, "height": 844})
    page = context.new_page()
    try:
        page.goto(f"{live_server}/g/demo/largo/entrada", wait_until="networkidle")
        count = page.locator("[data-count]")
        back = page.locator("[data-step='-1']")
        forward = page.locator("[data-step='1']")
        assert count.text_content() == "1"
        assert back.is_disabled()
        forward.click()
        page.wait_for_function("document.querySelector('[data-count]').textContent === '2'")
        forward.click()
        page.wait_for_function("document.querySelector('[data-count]').textContent === '3'")
        assert forward.is_disabled()
        back.click()
        page.wait_for_function("document.querySelector('[data-count]').textContent === '2'")
    finally:
        context.close()
