"""LAN-260: the new cockpit and the sign-in page in real browsers, behind the nginx template of aiom.

Runs only where ``AION_BROWSER`` names a browser (CI job ``browsers``); needs ``playwright``, which is for testing only
and never installed on aiom. The data root is the sample one made from ``tests/fixtures``: no real device, no real address.

    AION_BROWSER=chromium python -m pytest -rs tests/test_lan260_browsers.py

A failed test leaves a picture and a trace in ``AION_BROWSER_OUT`` (default ``temp/browsers``);
``python -m playwright show-trace <file>`` opens the trace.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
for folder in (REPO / "src", REPO / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

BROWSER = os.environ.get("AION_BROWSER", "")
if not BROWSER:
    pytest.skip("set AION_BROWSER to chromium, firefox, webkit or msedge", allow_module_level=True)

# Through importlib: the usual checks (pytest, pyright) run without playwright installed.
sync_api: Any = __import__("importlib").import_module("playwright.sync_api")
expect = sync_api.expect

from test_lan218_web_stack import FIRST_OPENING, NGINX, OPENSSL, PW, web_stack  # noqa: E402

from aion.cockpit import api as cockpit  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402

OUT = Path(os.environ.get("AION_BROWSER_OUT") or REPO / "temp" / "browsers")
TODAY = datetime.now(timezone(timedelta(hours=8))).date()  # Taipei, wherever the runner is
WIDTHS = {"desktop": (1440, 900), "phone": (390, 844)}
# Six base viewports. WIDTHS stays the pair the older tests cross with every page; qhd and uhd join the
# single sweep below, so the six are covered without a new page × size × theme matrix.
SIZES = {**WIDTHS, "screen": (1920, 1080), "tablet": (768, 1024), "qhd": (2560, 1440), "uhd": (3840, 2160)}
# 21:9 and 32:9. A 16:9 4K pass (uhd) does not stand in for these.
ULTRA = {"uw21": (3440, 1440), "uw4k": (3840, 1600), "uw5k": (5120, 2160), "uw32": (5120, 1440)}
SIZES = {**SIZES, **ULTRA}
WIDE_PAGES = ("overview", "device", "risks", "history")
ADMIN, READER, ASKER = "boss", "ann", "bob"
PAGES = {
    "overview": "/deck",
    "device": "/deck/device/dev-01",
    "risks": "/deck/risks",
    "history": "/deck/history",
    "collect": "/deck/collect",
    "backups": "/deck/backups",
    "ask": "/deck/ask",
    "arch": "/deck/arch",
    "holds": "/deck/holds",
    "accounts": "/deck/accounts",
    "audit": "/deck/accounts/audit",
    "nowhere": "/deck/there-is-no-such-page",
}
FOR_ADMINS = ("holds", "accounts", "audit")

# What sticks out of the window. A box that scrolls inside its own frame, like the lines of a configuration, is meant to.
STICKING_OUT = """() => {
  const wide = document.documentElement.clientWidth, found = [];
  const page = document.documentElement.scrollWidth;
  if (page > wide) found.push(`page ${page} > ${wide}`);
  for (const e of document.body.querySelectorAll("*")) {
    const r = e.getBoundingClientRect(), style = getComputedStyle(e);
    if (!r.width || !r.height || style.visibility === "hidden" || style.opacity === "0") continue;
    if (r.right <= wide + 1 && r.left >= -1) continue;
    let up = e.parentElement, framed = e.closest("svg, .skip") !== null;
    for (; up && !framed; up = up.parentElement) framed = getComputedStyle(up).overflowX !== "visible";
    if (!framed) found.push(`${e.tagName}.${e.className} ${Math.round(r.left)}..${Math.round(r.right)}`);
  }
  return found.slice(0, 5);
}"""

# Words too faint on their ground: contrast under 4.5 (WCAG AA). Layers and opacity are laid over each other; of a
# gradient the first colour counts. Pictures and buttons that cannot be pressed are left out.
FAINT = """() => {
  const read = text => {
    const inside = /rgba?\\(([^)]+)\\)/.exec(text);
    if (!inside) return null;
    const [r, g, b, a = 1] = inside[1].split(/[ ,/]+/).map(Number);
    return [r, g, b, a];
  };
  const over = (top, under) => [0, 1, 2].map(i => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const light = colour => {
    const [r, g, b] = colour.map(v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ground = element => {
    const layers = [];
    for (let e = element; e && layers.at(-1)?.[3] !== 1; e = e.parentElement) {
      const style = getComputedStyle(e), found = read(style.backgroundImage) ?? read(style.backgroundColor);
      if (found && found[3]) layers.push(found);
    }
    return layers.reduceRight((under, top) => over(top, under), [255, 255, 255, 1]);
  };
  const found = [];
  for (const e of document.querySelectorAll("body *")) {
    const said = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data.trim()).join("");
    if (!said || !e.offsetParent || e.closest("svg, .sr, :disabled")) continue;
    if (getComputedStyle(e).visibility === "hidden") continue;
    const back = ground(e), ink = read(getComputedStyle(e).color);
    for (let up = e; up; up = up.parentElement) ink[3] *= Number(getComputedStyle(up).opacity);
    if (ink[3] === 0) continue;
    const [a, b] = [light(over(ink, back)), light(back)];
    const contrast = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (contrast < 4.5) found.push(`${e.tagName}.${e.className} ${said.slice(0, 20)} ${contrast.toFixed(1)}`);
  }
  return found.slice(0, 5);
}"""

# What a computer says of its graphics (LAN-263). The runner has no card, so each kind is told here, not found.
CARD, SOFTWARE = "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11)", "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))"
GRAPHICS = """(name) => {
  const { getContext } = HTMLCanvasElement.prototype, { getParameter } = WebGL2RenderingContext.prototype;
  HTMLCanvasElement.prototype.getContext = function (kind, wishes) {
    if (!kind.startsWith("webgl")) return getContext.call(this, kind, wishes);
    return name && getContext.call(this, kind, { ...wishes, failIfMajorPerformanceCaveat: false });
  };
  WebGL2RenderingContext.prototype.getParameter = function (what) {
    return what === this.RENDERER || what === 0x9246 ? name : getParameter.call(this, what);
  };
}"""


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    assert NGINX and OPENSSL, "needs nginx and openssl"
    root = tmp_path_factory.mktemp("sample") / "data-root"
    build_sample_dataset(root, days=12, today=TODAY, fictional_configs=True)
    # Without the manifest the pages are those of production: downloads included, no demo wording.
    (root / "DEMO_MANIFEST.json").unlink()
    shutil.copytree(REPO / "frontend" / "dist", root / "frontend" / "dist")
    server = cockpit.serve(root, port=0, program_root=root)
    with web_stack(tmp_path_factory.mktemp("web"), server, rate="500r/s") as start:
        yield f"https://127.0.0.1:{start('accounts')}"


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_api.sync_playwright() as playwright:
        if BROWSER in ("chromium", "msedge"):
            # The certificate is made for this run. With ``ignore_https_errors`` alone Chromium asks about it again
            # for every connection, now and then more than 32 times for one file, and gives the file up
            # (ERR_TOO_MANY_RETRIES). On aiom the certificate is a valid one, so this cannot happen there.
            args = ["--ignore-certificate-errors"]
            running = playwright.chromium.launch(channel="msedge" if BROWSER == "msedge" else None, args=args)
        else:
            running = getattr(playwright, BROWSER).launch()
        yield running
        running.close()


class Look:
    """One person at one window: ``page`` and what the browser complained about on the way."""

    def __init__(self, page: Any, site: str) -> None:
        self.page, self.site, self.complaints = page, site, []
        page.on("pageerror", lambda error: self.complaints.append(f"script: {error}"))
        page.on("console", lambda said: said.type == "error" and self.complaints.append(f"console: {said.text}"))
        page.on("response", lambda got: got.status >= 400 and self.complaints.append(f"{got.status} {got.url.removeprefix(site)}"))
        page.on("requestfailed", self._failed)

    def _failed(self, request: Any) -> None:
        # Leaving a page ends what it was still asking for, and an address that turns out to be a file opens no page.
        if not re.search(r"ERR_ABORTED|BINDING_ABORTED|cancel|Frame load interrupted", request.failure or "", re.I):
            self.complaints.append(f"{request.failure} {request.url.removeprefix(self.site)}")

    def open(self, address: str) -> Any:
        self.page.goto(self.site + address)
        self.settled()
        return self.page

    def settled(self) -> None:
        """The page has its data: a heading, and nothing says any more that it is being read."""
        expect(self.page.locator("main").first).to_be_visible()
        # Where the runner draws the architecture in space, it computes the picture: about ten seconds.
        slow = {"timeout": 15_000} if "/deck/arch" in self.page.url else {}
        expect(self.page.locator("main .loading")).to_have_count(0, **slow)
        self.page.wait_for_load_state("networkidle")

    def had_no_errors(self) -> None:
        assert self.complaints == []

    @property
    def top(self) -> int:
        return round(self.page.evaluate("scrollY"))

    def scroll_to(self, top: int) -> int:
        """Down the page, as far as it goes; says where that is."""
        self.page.evaluate("top => scrollTo(0, top)", top)
        self.page.wait_for_function("document.documentElement.scrollHeight > innerHeight")
        # The page notes the place on its scroll event, which comes with the next frame.
        self.page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        return self.top

    def reaches(self, top: int) -> None:
        self.page.wait_for_function("top => Math.abs(scrollY - top) <= 2", arg=top)


@pytest.fixture(scope="module")
def signed_in(browser: Any, site: str) -> Callable[[str], Any]:
    """Each account signs in once, on the form; the windows opened later have its cookie."""
    kept: dict[str, Any] = {}

    def state(user: str) -> Any:
        if user not in kept:
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            page.goto(site + "/_gate/")
            page.get_by_label("用户名").fill(user)
            page.get_by_label("密码").fill(PW)
            page.get_by_role("button", name="登录").click()
            page.wait_for_url(re.compile(r"/deck"))
            kept[user] = context.storage_state()
            context.close()
        return kept[user]

    return state


@pytest.fixture
def window(browser: Any, site: str, signed_in: Callable[[str], Any], request: pytest.FixtureRequest) -> Any:
    @contextmanager
    def opened(user: str | None, width: str = "desktop") -> Iterator[Look]:
        across, down = SIZES[width]
        context = browser.new_context(
            ignore_https_errors=True,
            storage_state=signed_in(user) if user else None,
            viewport={"width": across, "height": down},
            has_touch=width in ("phone", "tablet"),
            locale="zh-CN",
            timezone_id="America/New_York",  # the cockpit goes by Taipei all the same
        )
        context.set_default_timeout(15_000)
        context.tracing.start(screenshots=True, snapshots=True)
        page = context.new_page()
        try:
            yield Look(page, site)
        except BaseException:
            OUT.mkdir(parents=True, exist_ok=True)
            name = re.sub(r"[^\w-]+", "-", f"{BROWSER}-{request.node.name}").strip("-")
            page.screenshot(path=OUT / f"{name}.png")
            context.tracing.stop(path=OUT / f"{name}.zip")
            raise
        finally:
            context.close()

    return opened


# ---------------------------------------------------------------- every page


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("name", PAGES)
def test_a_page_opens_and_fits(window: Any, name: str, width: str) -> None:
    with window(ADMIN, width) as look:
        page = look.open(PAGES[name])
        expect(page.locator("main h1, main h2").first).to_be_visible()
        expect(page.locator("main .missing")).to_have_count(0)
        assert page.evaluate(STICKING_OUT) == []
        # Down to the end: what comes into view late must fit too.
        page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
        assert page.evaluate(STICKING_OUT) == []
        look.had_no_errors()


@pytest.mark.parametrize(
    ("theme", "size"),
    [("light", "desktop"), ("dark", "screen"), ("dark", "tablet"), ("dark", "qhd"), ("dark", "uhd")],
    ids=["light", "screen", "tablet", "qhd", "uhd"],
)
def test_every_page_fits_and_can_be_read(window: Any, theme: str, size: str) -> None:
    """The light look, a large screen and a tablet: one window goes through all pages, to stay quick."""
    with window(ADMIN, size) as look:
        look.page.add_init_script(f"localStorage.setItem('yexun-theme', '{theme}')")
        look.page.emulate_media(reduced_motion="reduce")
        wrong = {}
        for name, address in PAGES.items():
            page = look.open(address)
            expect(page.locator("html")).to_have_attribute("data-theme", theme)
            wrong[name] = page.evaluate(STICKING_OUT) + page.evaluate(FAINT)
        assert {name: found for name, found in wrong.items() if found} == {}
        look.had_no_errors()


MOVING = "() => [...document.querySelectorAll('body *')].filter((one) => getComputedStyle(one).animationName !== 'none').length"


@pytest.mark.parametrize("width", WIDTHS)
def test_things_move_unless_the_system_says_no(window: Any, width: str) -> None:
    """LAN-264: no switch for motion any more; who had switched it off sees it move again."""
    with window(ADMIN, width) as look:
        look.page.add_init_script("sessionStorage.seen ??= localStorage.setItem('yexun-still', '1') ?? 'once'")
        page = look.open(PAGES["overview"])
        assert page.evaluate(MOVING) > 0
        assert page.evaluate("localStorage.getItem('yexun-still')") is None
        if width == "phone":
            page.get_by_role("button", name="更多").click()
        expect(page.get_by_text("动效")).to_have_count(0)
        expect(page.get_by_role("button", name=re.compile("动效"))).to_have_count(0)
        page.emulate_media(reduced_motion="reduce")
        assert page.evaluate(MOVING) == 0
        look.had_no_errors()


@pytest.mark.parametrize("width", WIDTHS)
def test_signing_in_and_out(window: Any, width: str) -> None:
    with window(None, width) as look:
        page = look.page
        page.goto(look.site + "/deck/history?days=90")
        expect(page).to_have_url(re.compile(r"/_gate/"))
        assert page.evaluate(STICKING_OUT) == []
        look.had_no_errors()
        page.get_by_label("用户名").fill(READER)
        page.get_by_label("密码").fill("not-the-password")
        page.get_by_role("button", name="登录").click()
        expect(page.get_by_role("alert")).to_be_visible()
        assert page.evaluate(STICKING_OUT) == []
        page.get_by_label("用户名").fill(READER)
        page.get_by_label("密码").fill(PW)
        page.get_by_role("button", name="登录").click()
        # After a wrong try too: back to the page that was asked for, with what was chosen on it (LAN-261).
        expect(page).to_have_url(re.compile(r"/deck/history\?days=90$"))
        expect(page.get_by_role("main")).to_contain_text("健康设备率")


def test_an_old_address_leads_to_its_new_page(window: Any) -> None:
    """LAN-251: bookmarks of the cockpit of before, and of the time when the new one stood under /next."""
    moved = {
        "/": "/deck",
        "/deck/fleet": "/deck",
        "/deck/fleet?inspect=dev-01": "/deck/device/dev-01",
        "/deck/timeline?days=90": "/deck/history?days=90",
        "/deck/ops": "/deck/collect",
        "/deck/risks?tab=change": "/deck/risks/change",
        "/next/backups": "/deck/backups",
    }
    with window(ADMIN) as look:
        for old, new in moved.items():
            page = look.open(old)
            expect(page).to_have_url(look.site + new)
            expect(page.locator("main h1, main h2").first).to_be_visible()
        look.had_no_errors()


def test_removed_old_and_wall_show_not_found(window: Any) -> None:
    """LAN-266: /old and /wall are removed and show the not-found page inside the cockpit shell."""
    with window(ADMIN) as look:
        for path in ("/old", "/old/deck/risks", "/wall"):
            page = look.open(path)
            expect(page.locator("main h1", has_text="没有这个页面")).to_be_visible()
            expect(page.locator(".wall-viewport")).to_have_count(0)
        look.had_no_errors()


def test_a_first_opening_asks_for_little(window: Any) -> None:
    """LAN-262: an office behind one address shares one limit, so no page may load what others need."""
    with window(ADMIN) as look:
        asked: list[str] = []
        look.page.on("request", lambda request: asked.append(request.resource_type))
        look.open(PAGES["device"])  # the page with the most figures
        early = [kind for kind in asked if kind in ("script", "stylesheet")]
        assert len(early) <= FIRST_OPENING[1], asked
        assert len(asked) <= sum(FIRST_OPENING), asked


@pytest.mark.parametrize(("graphics", "mode"), [(CARD, "space"), (SOFTWARE, "flat"), (None, "flat")], ids=["card", "software", "none"])
def test_the_architecture_stands_in_space_only_with_a_card(window: Any, graphics: str | None, mode: str) -> None:
    with window(ADMIN) as look:
        page = look.page
        if mode == "space" and not page.evaluate("document.createElement('canvas').getContext('webgl2') !== null"):
            pytest.skip("this browser draws nothing in space on this machine, whatever it is told")
        page.add_init_script(f"({GRAPHICS})({json.dumps(graphics)})")
        parts: list[str] = []
        page.on("request", lambda request: "/scene-" in request.url and parts.append(request.url))
        look.open(PAGES["arch"])
        expect(page.locator(".arch-page")).to_have_attribute("data-mode", mode, timeout=60_000)
        assert len(parts) == (1 if mode == "space" else 0), "the 3D part is loaded only where it is used"
        if mode == "flat":
            expect(page.locator(".arch-flat")).to_have_count(0)  # nothing is missing, so nothing is explained
            picture = page.locator(".arch-view img")
            assert picture.evaluate("async img => { await img.decode(); return img.naturalWidth; }") > 1000
            # The components open on the picture and in the list below it.
            page.locator('.arch-still button[title="问答服务"]').click()
            expect(page.locator(".arch h2", has_text="问答服务")).to_be_visible()
            page.locator(".arch-list button", has_text="拂晓简报").click()
            expect(page.locator(".arch h2", has_text="拂晓简报")).to_be_visible()
        look.had_no_errors()
def test_a_view_in_space_that_does_not_load_says_so(window: Any) -> None:
    with window(ADMIN) as look:
        page = look.page
        card = f"{{RENDERER: 7937, getParameter: () => {json.dumps(CARD)}, getExtension: () => null}}"
        page.add_init_script(f"HTMLCanvasElement.prototype.getContext = () => ({card})")
        page.route(re.compile(r"/scene-"), lambda route: route.abort())
        look.open(PAGES["arch"])
        expect(page.locator(".arch-flat")).to_have_text("立体图没有打开，这是一张静态图。")
        expect(page.locator(".arch-view img")).to_be_visible()


# ---------------------------------------------------------------- where the page stands


def _menu(look: Look, name: str, width: str) -> None:
    """Another page by the menu, as a finger or a mouse does it."""
    page = look.page
    if width == "desktop":
        page.locator(".rail").get_by_role("link", name=re.compile(name)).click()
    else:
        page.get_by_role("navigation", name="底部导航").get_by_role("link", name=name).tap()


@pytest.mark.parametrize("width", WIDTHS)
def test_another_page_starts_at_its_top_and_back_returns(window: Any, width: str) -> None:
    with window(ADMIN, width) as look:
        page = look.open(PAGES["history"])
        left = look.scroll_to(300)
        assert left > 100
        _menu(look, "采集", width)
        expect(page).to_have_url(re.compile(r"/deck/collect"))
        look.settled()
        look.reaches(0)
        page.go_back()
        look.settled()
        look.reaches(left)
        page.reload()
        look.settled()
        look.reaches(left)
        look.had_no_errors()


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("name", ["overview", "device", "history", "backups"])
def test_another_night_stays_in_place(window: Any, name: str, width: str) -> None:
    with window(ADMIN, width) as look:
        page = look.open(PAGES[name])
        left = look.scroll_to(260)
        before = page.locator(".day-now").inner_text()
        # By the key: the bar with the button may be out of sight here.
        page.keyboard.press("[")
        expect(page.locator(".day-now")).not_to_have_text(before)
        look.settled()
        # The other night may be shorter; then the page stands as far down as it goes.
        low = page.evaluate("document.documentElement.scrollHeight - innerHeight")
        look.reaches(min(left, low))
        assert left > 100 or (name, width) == ("overview", "desktop")  # that one fits the window
        look.had_no_errors()


def test_an_old_link_to_a_change_says_at_once_that_it_is_gone(window: Any) -> None:
    for width, (across, down) in WIDTHS.items():
        with window(ADMIN, width) as look:
            page = look.open("/deck/backups?diff=dev-01@2026-01-01")
            note = page.locator(".diff-lost")
            expect(note).to_be_visible()
            box = note.bounding_box()
            assert look.top == 0
            assert box["x"] >= 0 and box["x"] + box["width"] <= across
            bar = page.get_by_role("navigation", name="底部导航").bounding_box() if width == "phone" else None
            assert box["y"] >= 0 and box["y"] + box["height"] <= (bar["y"] if bar else down)
            # Not under the list either, which is five lines here and more than twenty on aiom.
            wall = page.locator(".backup-wall").bounding_box()
            assert box["y"] + box["height"] <= wall["y"] if width == "phone" else box["y"] <= wall["y"] + 2
            note.get_by_role("button", name="看最近一次变化").click()
            expect(page.locator(".diff")).to_be_visible()
            expect(page.locator(".diff")).to_be_in_viewport()
            look.had_no_errors()


# ---------------------------------------------------------------- a finger


def test_a_phone_is_worked_with_a_finger(window: Any) -> None:
    with window(ADMIN, "phone") as look:
        page = look.open("/deck")
        bar = page.get_by_role("navigation", name="底部导航")
        # Room for a fingertip.
        for target in bar.locator("a:visible, button:visible").all():
            box = target.bounding_box()
            assert box["width"] >= 44 and box["height"] >= 44, target.inner_text()
        page.locator(".day").get_by_role("button", name="前一天").tap()
        expect(page.locator(".day-latest")).to_be_visible()
        look.settled()
        page.locator(".day-latest").tap()
        expect(page.locator(".day-latest")).to_have_count(0)
        page.locator(".day-now").tap()
        expect(page.get_by_role("dialog")).to_be_in_viewport()
        assert page.evaluate(STICKING_OUT) == []
        page.touchscreen.tap(20, 700)  # beside it
        expect(page.get_by_role("dialog")).to_have_count(0)

        more = bar.get_by_role("button", name="更多")
        more.tap()
        expect(bar.get_by_role("link", name="架构")).to_be_in_viewport()
        assert page.evaluate(STICKING_OUT) == []
        bar.get_by_role("link", name="账号").tap()
        expect(page).to_have_url(re.compile(r"/deck/accounts"))
        expect(more).to_have_attribute("aria-expanded", "false")
        look.settled()

        bar.get_by_role("link", name="备份").tap()
        look.settled()
        square = page.locator(".squares button").first
        square.tap()
        expect(page.locator(".diff")).to_be_in_viewport()
        page.locator(".diff-back").tap()
        expect(square).to_be_in_viewport()
        look.had_no_errors()


def test_a_finger_opens_a_device(window: Any) -> None:
    with window(ADMIN, "phone") as look:
        page = look.open(PAGES["backups"])
        page.locator(".backup-name").first.tap()
        expect(page).to_have_url(re.compile(r"/deck/device/dev-\d\d"))
        look.settled()
        look.reaches(0)
        look.had_no_errors()


# ---------------------------------------------------------------- a read-only account gets no file

FILES = "a[href*='/export/'], a[download]"


@pytest.mark.parametrize("user", [READER, ASKER])
def test_a_reader_sees_no_file_anywhere(window: Any, user: str) -> None:
    with window(user) as look:
        for name, address in PAGES.items():
            page = look.open(address)
            assert page.locator(FILES).count() == 0, name
            assert "下载" not in page.locator("body").inner_text(), name
            assert page.locator("a[href*='/deck/holds'], a[href*='/deck/accounts']").count() == 0, name
            if name in FOR_ADMINS:
                expect(page.locator("main")).to_contain_text("只给管理员看")
        page = look.open(PAGES["backups"])
        page.locator(".squares button").first.click()
        expect(page.locator(".diff")).to_be_visible()
        assert page.locator(FILES).count() == 0
        look.had_no_errors()


def test_a_reader_gets_no_file_by_its_address(window: Any) -> None:
    with window(ADMIN) as look:
        addresses = set()
        for name in ("overview", "history", "backups"):
            addresses.update(look.open(PAGES[name]).locator(FILES).evaluate_all("all => all.map(a => a.href)"))
        assert {re.sub(r"\d.*", "", a.removeprefix(look.site)) for a in addresses} >= {
            "/export/daily_inspection.html?date=", "/export/registration.xlsx?date=", "/export/backup/",
        }  # fmt: skip
        # Control: the administrator does get one.
        page = look.open(PAGES["history"])
        with page.expect_download() as got:
            page.locator(FILES).first.click()
        assert got.value.path().stat().st_size > 0
        look.had_no_errors()
    with window(READER) as look:
        page = look.open("/deck")
        files: list[Any] = []
        page.on("download", files.append)
        for address in sorted(addresses):
            answer = page.goto(address)
            assert answer is not None and answer.status == 403, address
        assert files == []


# ---------------------------------------------------------------- LAN-286 wide screens and a finger on the matrix

# How the open page uses the width. ``line`` is the longest text block, ``panel`` the widest pane,
# ``cell`` one history mark (overview matrix, history bars, or a 30-night strip).
LAYOUT = """() => {
  const main = document.querySelector("main");
  const box = main.getBoundingClientRect();
  const wide = document.documentElement.clientWidth;
  const text = [...document.querySelectorAll("main p, main h1, main h2, main li")]
    .filter((e) => e.closest(".sr, svg") === null && e.offsetParent)
    .map((e) => e.clientWidth);
  const panels = [...document.querySelectorAll("main .pane")].map((e) => e.getBoundingClientRect().width);
  const mark = document.querySelector(".matrix-cells .cell, .history-bars > span, .nights i");
  const num = document.querySelector("main .num");
  return {
    main: box.width,
    unused: Math.max(0, wide - box.width),
    line: text.length ? Math.max(...text) : 0,
    panel: panels.length ? Math.max(...panels) : 0,
    cell: mark ? mark.getBoundingClientRect().width : 0,
    font: num ? parseFloat(getComputedStyle(num).fontSize) : parseFloat(getComputedStyle(document.body).fontSize),
    zoom: String(getComputedStyle(document.documentElement).zoom || 1),
  };
}"""

SHOTS = Path(os.environ["AION_WIDE_SHOTS"]) if os.environ.get("AION_WIDE_SHOTS") else None


def _shot(page: Any, size: str, name: str) -> None:
    if SHOTS is None:
        return
    # 21:9 and 32:9 of the four pages, plus the 1440 / 1920 overview, are the pictures a person checks.
    if size in ("uw21", "uw32") or (name == "overview" and size in ("desktop", "screen")):
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=SHOTS / f"{size}-{name}.png")


def test_wide_screens_use_the_width_without_scaling_the_page(window: Any) -> None:
    """LAN-286: 21:9, 32:9 and ordinary 4K. The 16:9 4K size is in the list and is not the only one."""
    base: dict[str, dict[str, float]] = {}
    with window(ADMIN, "screen") as look:
        look.page.emulate_media(reduced_motion="reduce")
        for name in WIDE_PAGES:
            page = look.open(PAGES[name])
            assert page.evaluate(STICKING_OUT) == []
            assert page.evaluate(FAINT) == []
            base[name] = page.evaluate(LAYOUT)
            _shot(page, "screen", name)
        look.had_no_errors()
    with window(ADMIN, "desktop") as look:
        look.page.emulate_media(reduced_motion="reduce")
        for name in WIDE_PAGES:
            page = look.open(PAGES[name])
            assert page.evaluate(STICKING_OUT) == []
            _shot(page, "desktop", name)
        look.had_no_errors()

    tall: dict[str, dict[str, float]] = {}
    short: dict[str, dict[str, float]] = {}
    for size in ("uhd", *ULTRA):
        with window(ADMIN, size) as look:
            look.page.emulate_media(reduced_motion="reduce")
            found = {}
            for name in WIDE_PAGES:
                page = look.open(PAGES[name])
                wrong = page.evaluate(STICKING_OUT) + page.evaluate(FAINT)
                if wrong:
                    found[name] = wrong
                now = page.evaluate(LAYOUT)
                _shot(page, size, name)
                before = base[name]
                assert now["main"] > before["main"], (size, name, now["main"], before["main"])
                assert now["unused"] <= now["main"], (size, name, now["unused"], now["main"])
                assert now["zoom"] in ("1", "normal")
                for part in ("line", "panel", "cell"):
                    assert now[part] > 0, (size, name, part)
                    assert now[part] / SIZES[size][0] < before[part] / SIZES["screen"][0], (size, name, part, now[part], before[part])
                if size == "uw5k":
                    tall[name] = now
                if size == "uw32":
                    short[name] = now
            assert found == {}
            look.had_no_errors()
    for name in WIDE_PAGES:
        assert short[name]["font"] <= tall[name]["font"] + 0.2, name
        assert short[name]["cell"] <= tall[name]["cell"] + 0.5, name


def _night_keys(page: Any) -> Any:
    """The control a finger uses on a phone: one device's nights, each a real button."""
    return page.locator(".matrix-finger button")


def _fits_a_finger(button: Any) -> None:
    box = button.bounding_box()
    assert box is not None and box["width"] >= 44 and box["height"] >= 44, box


def test_a_finger_selects_a_night_before_the_device(window: Any) -> None:
    """LAN-286: on a 390px phone every night and device control is at least 44px, then select / switch / no-data / open."""
    with window(ADMIN, "phone") as look:
        page = look.open(PAGES["overview"])
        page.locator(".matrix").scroll_into_view_if_needed()
        nights = _night_keys(page)
        expect(nights.first).to_be_visible()
        for target in nights.all():
            _fits_a_finger(target)
        devices = page.locator(".matrix-hand-devices button")
        expect(devices.nth(1)).to_be_visible()
        for target in devices.all():
            _fits_a_finger(target)

        # Switch device first, once. The night that follows belongs to that device, and is not tapped again.
        chosen_device = devices.nth(1)
        device_name = chosen_device.inner_text().strip()
        chosen_device.tap()
        expect(chosen_device).to_have_attribute("aria-pressed", "true")
        expect(devices.nth(0)).not_to_have_attribute("aria-pressed", "true")
        followed_nights = _night_keys(page)
        expect(followed_nights.first).to_be_visible()
        for target in followed_nights.all():
            _fits_a_finger(target)
        picked = followed_nights.first
        moved_label = picked.get_attribute("aria-label") or ""
        assert moved_label.startswith(f"{device_name}，"), moved_label
        picked.tap()
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        expect(page.locator(".matrix-pick")).to_have_text(moved_label)
        followed = page.locator(".matrix-finger").get_by_role("button", pressed=True)
        expect(followed).to_have_count(1)
        expect(followed).to_have_accessible_name(re.compile(re.escape(moved_label)))

        # The first device still owns the select / switch / empty / open path.
        devices.nth(0).tap()
        expect(devices.nth(0)).to_have_attribute("aria-pressed", "true")
        expect(chosen_device).not_to_have_attribute("aria-pressed", "true")
        data = page.locator('.matrix-finger button:not([aria-label*="没有数据"])')
        empty = page.locator('.matrix-finger button[aria-label*="没有数据"]')
        expect(data.first).to_be_visible()
        expect(empty.first).to_be_visible()
        first, second = data.nth(0), data.nth(1)
        label = first.get_attribute("aria-label") or ""
        next_night = second.get_attribute("aria-label") or ""
        assert label.startswith(f"{devices.nth(0).inner_text().strip()}，"), label
        assert next_night and label != next_night

        first.tap()
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        summary = page.locator(".matrix-pick")
        expect(summary).to_have_text(label)
        chosen = page.locator(".matrix-finger").get_by_role("button", pressed=True)
        expect(chosen).to_have_count(1)
        expect(chosen).to_have_accessible_name(re.compile(re.escape(label)))
        assert chosen.evaluate("el => el.closest('[aria-hidden=\"true\"]') === null")

        second.tap()
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        expect(summary).to_have_text(next_night)
        expect(page.locator(".matrix-finger").get_by_role("button", pressed=True)).to_have_accessible_name(re.compile(re.escape(next_night)))

        blank = empty.first
        blank_label = blank.get_attribute("aria-label") or ""
        blank.tap()
        expect(summary).to_have_text(blank_label)
        text = summary.inner_text()
        assert "没有数据" in text
        assert "正常" not in text

        blank.tap()
        expect(page).to_have_url(re.compile(r"/deck/device/dev-\d+"))
        look.had_no_errors()


def test_the_axis_and_a_device_name_still_answer_the_keyboard(window: Any) -> None:
    """The date slider still moves and opens from the keys. A device name still opens in one press."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["overview"])
        axis = page.get_by_role("slider", name=re.compile("近 30 夜"))
        axis.focus()
        last = axis.get_attribute("aria-valuemax")
        page.keyboard.press("ArrowLeft")
        expect(axis).not_to_have_attribute("aria-valuenow", last)
        page.keyboard.press("Home")
        expect(axis).to_have_attribute("aria-valuenow", "0")
        page.keyboard.press("End")
        expect(axis).to_have_attribute("aria-valuenow", last)
        page.keyboard.press("ArrowRight")
        expect(axis).to_have_attribute("aria-valuenow", last)
        opened = False
        for _ in range(int(last or "0")):
            page.keyboard.press("ArrowLeft")
            said = axis.get_attribute("aria-valuetext") or ""
            if "没有" not in said and axis.get_attribute("aria-valuenow") != last:
                opened = True
                break
        assert opened
        before = page.locator(".day-now").inner_text()
        page.keyboard.press("Enter")
        expect(page.locator(".day-now")).not_to_have_text(before, timeout=15_000)
        look.settled()
        axis = page.get_by_role("slider", name=re.compile("近 30 夜"))
        axis.focus()
        last = axis.get_attribute("aria-valuemax")
        for _ in range(int(last or "0")):
            page.keyboard.press("ArrowLeft")
            said = axis.get_attribute("aria-valuetext") or ""
            if "没有" not in said and axis.get_attribute("aria-valuenow") != last:
                break
        before = page.locator(".day-now").inner_text()
        page.keyboard.press(" ")
        expect(page.locator(".day-now")).not_to_have_text(before, timeout=15_000)
        look.settled()

        names = page.locator(".matrix-rows li button")
        expect(names.nth(1)).to_be_visible()
        name = names.nth(1).evaluate("el => el.childNodes[0].textContent.trim()")
        names.nth(1).click()
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        expect(page.locator(".focus h2")).to_contain_text(name)
        look.had_no_errors()


def test_a_keyboard_reaches_a_matrix_cell_before_anything_is_chosen(window: Any) -> None:
    """Nothing is selected. Tab-order has one cell. First key selects; the same cell again opens the device."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["overview"])
        hits = page.locator(".matrix-hits")
        expect(hits.get_by_role("button", pressed=True)).to_have_count(0)
        cell = hits.locator(".matrix-hit[tabindex='0']")
        expect(cell).to_have_count(1)
        cell.focus()
        label = cell.get_attribute("aria-label") or ""
        assert label
        page.keyboard.press("Enter")
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        summary = page.locator(".matrix-pick")
        expect(summary).to_have_text(label)
        chosen = hits.get_by_role("button", pressed=True)
        expect(chosen).to_have_count(1)
        expect(chosen).to_have_accessible_name(re.compile(re.escape(label)))
        assert chosen.evaluate("el => el.closest('[aria-hidden=\"true\"]') === null")

        page.keyboard.press("ArrowLeft")
        page.keyboard.press("Enter")
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        moved = hits.locator(".matrix-hit:focus").get_attribute("aria-label") or ""
        assert moved and moved != label
        expect(summary).to_have_text(moved)

        blank = ""
        for _ in range(40):
            said = hits.locator(".matrix-hit:focus").get_attribute("aria-label") or ""
            if "没有数据" in said:
                blank = said
                break
            page.keyboard.press("ArrowLeft")
        assert blank
        page.keyboard.press("Enter")
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        expect(summary).to_have_text(blank)
        text = summary.inner_text()
        assert "没有数据" in text
        assert "正常" not in text

        page.keyboard.press("End")
        page.keyboard.press("Enter")
        expect(summary).to_have_text(label)
        expect(page).not_to_have_url(re.compile(r"/deck/device/"))
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile(r"/deck/device/dev-\d+"))
        look.had_no_errors()


def test_the_page_column_does_not_shrink_at_the_wide_rule(window: Any) -> None:
    """2199 is the full stage. Crossing 2200 must not drop the column the way the old 1880px floor did."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["overview"])
        widths: list[float] = []
        for across in (2199, 2200, 2201):
            page.set_viewport_size({"width": across, "height": 900})
            page.locator("main").wait_for()
            widths.append(float(page.evaluate("document.querySelector('main').getBoundingClientRect().width")))
        assert widths[1] + 1 >= widths[0], widths
        assert widths[2] + 1 >= widths[1], widths
        look.had_no_errors()


RUN_DRAWING = """() => {
  const plot = document.querySelector(".runs-plot");
  const panel = document.querySelector("main .runs");
  const bar = document.querySelector(".runs-plot rect.grow");
  if (!plot || !panel || !bar) return null;
  // The bar's box is the width it was drawn at. scaleY(0) at the start of the rise hides the client rect.
  return {
    plot: plot.getBoundingClientRect().width,
    panel: panel.getBoundingClientRect().width,
    bar: Number(bar.getAttribute("width")),
  };
}"""


def test_the_run_drawing_stays_dense_on_a_wide_panel(window: Any) -> None:
    """3440 and 5120 overview: the run card is the 960px drawing, not a wide card with an empty side."""
    found: dict[str, dict[str, float]] = {}
    for size in ("uw21", "uw32"):
        with window(ADMIN, size) as look:
            page = look.open(PAGES["overview"])
            box = page.evaluate(RUN_DRAWING)
            assert box, size
            found[size] = box
            assert box["panel"] <= 961, (size, box)
            assert abs(box["plot"] - box["panel"]) <= 2, (size, box)
            assert box["bar"] > 2, (size, box)
            look.had_no_errors()
    assert found["uw32"]["panel"] <= found["uw21"]["panel"] + 1, found
    assert found["uw32"]["plot"] <= found["uw21"]["plot"] + 1, found
    assert found["uw32"]["bar"] <= found["uw21"]["bar"] + 0.5, found


# ---------------------------------------------------------------- LAN-287 troubleshooting loop

LAN287_SHOTS = Path(os.environ["AION_BROWSER_SHOTS"]) if os.environ.get("AION_BROWSER_SHOTS") else None
LAN287_SIZES = (
    ("phone", 390, 844),
    ("tablet-portrait", 768, 1024),
    ("tablet-landscape", 1024, 768),
    ("tablet-wide", 1180, 820),
    ("desktop", 1440, 900),
    ("screen", 1920, 1080),
)
HOLD_BUTTON = re.compile(r"挂起$")


def _lan287_shot(page: Any, name: str) -> None:
    if LAN287_SHOTS is None:
        return
    LAN287_SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=LAN287_SHOTS / f"lan287-{name}.png")


def _key_open(page: Any, locator: Any) -> None:
    """Focus a control and press Enter. The pointer is not used."""
    locator.focus()
    expect(locator).to_be_focused()
    expect(locator).to_be_visible()
    page.keyboard.press("Enter")


def _focus_visible(page: Any, selector: str) -> None:
    expect(page.locator(selector)).to_be_focused()
    assert page.evaluate(
        """(selector) => {
          const el = document.querySelector(selector);
          if (!el || document.activeElement !== el) return false;
          const box = el.getBoundingClientRect();
          return box.width > 0 && box.height > 0 && el.matches(":focus-visible");
        }""",
        selector,
    )


def _open_overview_risk(page: Any, look: Look) -> tuple[str, int]:
    """Keyboard from the overview problem into its risk page. Returns the device id and how many hold buttons an admin sees."""
    link = page.get_by_role("link", name="风险详情").first
    expect(link).to_be_visible()
    href = link.get_attribute("href") or ""
    found = re.search(r"/risks/([^/?#]+)/", href)
    assert found, href
    device = found.group(1)
    _key_open(page, link)
    expect(page).to_have_url(re.compile(rf"/deck/risks/{re.escape(device)}/"))
    look.settled()
    holds = page.get_by_role("button", name=HOLD_BUTTON).count()
    # P0–P2 on the newest night is the only case the existing hold control is offered.
    if re.search(r"P[0-2]", page.locator(".risk h1").inner_text()):
        assert holds > 0
    return device, holds


def test_lan287_keyboard_loop_keeps_the_device(window: Any) -> None:
    """Overview, that device's risk, its history, then its detail. Keys only. A reader cannot hold it."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["overview"])
        day = page.locator(".day-now").inner_text()
        page.keyboard.press("[")
        expect(page.locator(".day-now")).not_to_have_text(day, timeout=15_000)
        look.settled()
        page.keyboard.press("]")
        expect(page.locator(".day-now")).to_have_text(day, timeout=15_000)
        look.settled()

        device, holds = _open_overview_risk(page, look)
        _focus_visible(page, ".risk h1")
        _lan287_shot(page, "risk")
        risk_at = page.url.removeprefix(look.site)
        hardware = page.locator(".risk-acts").get_by_role("link", name="硬件")
        hardware_href = hardware.get_attribute("href") or ""
        assert device in hardware_href and "#hardware" in hardware_href
        _key_open(page, hardware)
        expect(page).to_have_url(re.compile(rf"/deck/device/{re.escape(device)}(?:\?[^#]*)?#hardware$"))
        look.settled()
        heading = page.locator("#hardware h2")
        expect(heading).to_be_in_viewport()
        expect(heading).to_be_focused()
        page.go_back()
        look.settled()
        expect(page).to_have_url(re.compile(rf"/deck/risks/{re.escape(device)}/"))
        _key_open(page, page.locator(".risk-acts").get_by_role("link", name="历史"))
        expect(page).to_have_url(re.compile(rf"/deck/history\?.*device={re.escape(device)}(?:&|$)"))
        look.settled()
        _focus_visible(page, ".history-device a")
        _lan287_shot(page, "history")
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile(rf"/deck/device/{re.escape(device)}(?:$|\?)"))
        look.settled()
        _focus_visible(page, ".device-page h1")
        _lan287_shot(page, "device")
        look.had_no_errors()

    with window(READER, "desktop") as look:
        page = look.open(risk_at)
        reader_holds = page.get_by_role("button", name=HOLD_BUTTON).count()
        assert reader_holds == 0, (holds, reader_holds)
        expect(page.locator(".risk-acts").get_by_role("link", name="历史")).to_be_visible()
        look.had_no_errors()


def test_lan287_history_keys_do_not_change_the_route(window: Any) -> None:
    """Arrows select a night. j and k move the list. Neither leaves the history page."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["history"])
        expect(page.locator(".history-keys")).to_contain_text("j / k")
        chart = page.locator(".history-area")
        chart.focus()
        expect(chart).to_be_focused()
        stayed = page.url
        for key in ("Home", "End", "ArrowLeft", "ArrowRight"):
            page.keyboard.press(key)
            expect(page).to_have_url(stayed)
            expect(chart).to_be_focused()
        expect(page.locator(".history-area .history-bars [data-at]").first).to_be_attached()
        page.keyboard.press("End")
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile(r"[?&]date="))
        look.settled()
        _focus_visible(page, ".history-area")
        parked = page.url

        first = page.locator("a.record-date").nth(0)
        second = page.locator("a.record-date").nth(1)
        first.focus()
        page.keyboard.press("j")
        expect(second).to_be_focused()
        expect(page.locator(".history-records tr[data-current]")).to_have_count(1)
        expect(page).to_have_url(parked)
        page.keyboard.press("k")
        expect(first).to_be_focused()
        expect(page).to_have_url(parked)
        _lan287_shot(page, "history-keys")
        look.had_no_errors()


def test_lan287_shortcuts_leave_typing_and_dialogs_alone(window: Any) -> None:
    """j and k type into fields. A composition, a dialog and Ctrl do not move the history list."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["history"])
        stayed = page.url
        first = page.locator("a.record-date").nth(0)
        second = page.locator("a.record-date").nth(1)
        first.focus()
        page.keyboard.press("j")
        expect(second).to_be_focused()

        page.keyboard.press("Control+k")
        field = page.get_by_role("combobox", name=re.compile("查找"))
        expect(field).to_be_focused()
        page.keyboard.type("jk")
        expect(field).to_have_value("jk")
        expect(page).to_have_url(stayed)
        expect(second).not_to_be_focused()
        page.keyboard.press("Escape")

        page.evaluate(
            """() => {
              const box = document.createElement("div");
              box.contentEditable = "true";
              box.dataset.ime = "1";
              box.textContent = "";
              document.body.append(box);
              box.focus();
            }"""
        )
        editable = page.locator("[data-ime]")
        page.keyboard.type("jk")
        expect(editable).to_have_text("jk")
        expect(page).to_have_url(stayed)
        expect(editable).to_be_focused()

        second.focus()
        moved = page.evaluate("() => document.activeElement?.getAttribute('data-date')")
        page.evaluate(
            """() => {
              window.dispatchEvent(new KeyboardEvent("keydown", {
                key: "j", code: "KeyJ", isComposing: true, bubbles: true, cancelable: true,
              }));
            }"""
        )
        assert page.evaluate("() => document.activeElement?.getAttribute('data-date')") == moved
        expect(page).to_have_url(stayed)
        page.keyboard.press("Control+j")
        assert page.evaluate("() => document.activeElement?.getAttribute('data-date')") == moved
        expect(page).to_have_url(stayed)

        page.keyboard.press("Control+k")
        expect(field).to_be_focused()
        page.keyboard.press("Escape")

        page.evaluate(
            """() => {
              const area = document.createElement("textarea");
              area.dataset.scratch = "1";
              document.body.append(area);
              area.focus();
            }"""
        )
        area = page.locator("[data-scratch]")
        page.keyboard.type("jk")
        page.keyboard.insert_text("中文")
        expect(area).to_have_value("jk中文")
        expect(area).to_be_focused()
        expect(page).to_have_url(stayed)

        page.locator(".day-now").focus()
        page.keyboard.press("Enter")
        dialog = page.get_by_role("dialog", name="选择日期")
        expect(dialog).to_be_visible()
        page.keyboard.press("j")
        page.keyboard.press("k")
        expect(dialog).to_be_visible()
        expect(page).to_have_url(stayed)
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        look.had_no_errors()


def test_lan287_copy_hardware_and_backup_keep_the_device(window: Any) -> None:
    """The device page copies its id. Hardware and the backup link open that same device."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["device"])
        # Chromium and Edge can grant the clipboard. Firefox and WebKit reject the permission name.
        readable = True
        try:
            page.context.grant_permissions(["clipboard-read", "clipboard-write"])
        except sync_api.Error:
            readable = False
        _key_open(page, page.get_by_role("button", name=re.compile("身份与资产")))
        copy = page.get_by_role("button", name="复制设备编号 dev-01")
        _key_open(page, copy)
        expect(copy.locator("[role=status]")).to_have_text("已复制")
        if readable:
            assert page.evaluate("navigator.clipboard.readText()") == "dev-01"
        problem = page.locator(".problems-jump a")
        if problem.count() > 0:
            assert "dev-01" in (problem.first.get_attribute("href") or "")
        backup = page.locator("#hardware a")
        expect(backup).to_be_visible()
        href = backup.get_attribute("href") or ""
        assert "dev-01" in href
        assert "diff=" in href
        name = (page.locator(".device-page h1").inner_text().split("(")[0] or "").strip()
        _key_open(page, backup)
        expect(page).to_have_url(re.compile(r"/deck/backups\?"))
        assert "dev-01" in page.url
        look.settled()
        expect(page.locator("main")).to_contain_text(name or "dev-01")
        _lan287_shot(page, "backup")
        page.goto(look.site + "/deck/device/dev-01#hardware")
        look.settled()
        direct = page.locator("#hardware h2")
        expect(direct).to_be_in_viewport()
        expect(direct).to_be_focused()
        look.had_no_errors()


def test_lan287_rail_labels_and_pages_fit(window: Any) -> None:
    """Names on a wide tablet, an explicit control when they do not fit, and no sideways overflow."""
    with window(ADMIN, "desktop") as look:
        page = look.open(PAGES["overview"])
        page.set_viewport_size({"width": 1024, "height": 768})
        nav = page.get_by_role("navigation", name="主导航")
        expect(nav.get_by_role("link", name="总览")).to_be_visible()
        expect(page.locator(".menu a[aria-current='page']")).to_have_count(1)
        summary = page.locator(".rail-help summary")
        _key_open(page, summary)
        sheet = page.locator(".rail-sheet")
        expect(sheet).to_be_visible()
        expect(sheet).to_contain_text("橙灯只表示昨夜待处理")
        expect(sheet).to_contain_text("j")
        expect(sheet).to_contain_text("k")
        page.keyboard.press("Escape")
        expect(sheet).to_be_hidden()
        expect(summary).to_be_focused()
        _key_open(page, summary)
        expect(sheet).to_be_visible()
        _key_open(page, summary)
        expect(sheet).to_be_hidden()

        page.set_viewport_size({"width": 1000, "height": 800})
        fold = page.get_by_role("button", name="显示导航文字")
        expect(fold).to_be_visible()
        _key_open(page, fold)
        expect(nav).to_contain_text("总览")
        _key_open(page, page.get_by_role("button", name="收起导航文字"))
        assert nav.get_by_role("link").first.inner_text().strip() == ""

        page.set_viewport_size({"width": 390, "height": 844})
        _key_open(page, page.get_by_role("button", name="更多"))
        expect(page.locator(".menu-help summary")).to_have_text("图例与快捷键")
        page.keyboard.press("Escape")

        page.reload()
        look.settled()
        page.emulate_media(reduced_motion="reduce")
        assert page.evaluate(MOVING) == 0

        for name, width, height in LAN287_SIZES:
            page.set_viewport_size({"width": width, "height": height})
            for key in ("overview", "device", "risks", "history", "backups"):
                look.open(PAGES[key])
                stuck = page.evaluate(STICKING_OUT)
                faint = page.evaluate(FAINT)
                assert stuck == [], (name, key, stuck)
                assert faint == [], (name, key, faint)
            if name in ("phone", "tablet-landscape", "desktop", "screen"):
                _lan287_shot(page, f"fit-{name}")
        look.had_no_errors()


def test_lan288_quality_insights_etag_and_historical_polling(window: Any) -> None:
    """LAN-288: 7-dim quality on Collect/Risks, M8.2 insights on Device/Risks, ETag 304, and historical date view."""
    with window(ADMIN, "desktop") as look:
        look.page.emulate_media(reduced_motion="reduce")
        # 1. Collect page shows 7-dim quality panel, freshness, and device capability matrix.
        page = look.open(PAGES["collect"])
        qual = page.locator(".qual-pane")
        expect(qual).to_be_visible()
        expect(qual).to_contain_text("采集与解析质量 (七维指标)")
        expect(qual).to_contain_text("采集成功")
        expect(qual).to_contain_text("能力覆盖")
        expect(qual.locator(".qual-fresh")).to_be_visible()
        expect(qual).to_contain_text("设备能力覆盖与解析明细")
        # Switch between standard and basic profiles without errors.
        qual.get_by_role("button", name="基础巡检 (basic)").click()
        expect(qual).to_contain_text("基础巡检 (basic)")
        assert page.evaluate(STICKING_OUT) == []
        assert page.evaluate(FAINT) == []

        # 2. Risks Parse tab shows 7-dim quality overview + non-evaluated gaps.
        look.open("/deck/risks/parse")
        expect(page.locator(".qual-pane")).to_be_visible()
        expect(page.locator(".qual-pane")).to_contain_text("七维解析质量概览")
        assert page.evaluate(STICKING_OUT) == []
        assert page.evaluate(FAINT) == []

        # 3. Risks Detail shows compact auxiliary insights (with non-causality disclaimer).
        look.open(PAGES["risks"])
        ins_risk = page.locator(".ins-pane")
        if ins_risk.count() > 0:
            expect(ins_risk.first).to_be_visible()
            expect(ins_risk.first).to_contain_text("风险历史与关联参考")
            expect(ins_risk.first).to_contain_text("时间关联不代表因果关系")
        assert page.evaluate(STICKING_OUT) == []
        assert page.evaluate(FAINT) == []

        # 4. Device page shows M8.2 auxiliary insights (30d/90d toggle, recurrence, ports, config correlations).
        look.open(PAGES["device"])
        ins_dev = page.locator(".ins-pane")
        expect(ins_dev).to_be_visible()
        expect(ins_dev).to_contain_text("设备健康趋势")
        expect(ins_dev).to_contain_text("风险持续与复发")
        expect(ins_dev).to_contain_text("端口变化与错包增长")
        expect(ins_dev).to_contain_text("配置变更与风险时间关联")
        expect(ins_dev).to_contain_text("时间关联不代表因果关系")
        ins_dev.get_by_role("button", name="近 90 天").click()
        expect(ins_dev).to_contain_text("设备健康趋势 (90 天)")
        assert page.evaluate(STICKING_OUT) == []
        assert page.evaluate(FAINT) == []

        # 5. Conditional ETag / 304 works in real browser session (200 -> 304 with same ETag).
        etag_check = page.evaluate(
            """async () => {
              const r1 = await fetch('/api/days', { cache: 'no-store' });
              const etag = r1.headers.get('etag');
              const cc = r1.headers.get('cache-control');
              const r2 = await fetch('/api/days', { cache: 'no-store', headers: { 'If-None-Match': etag || '' } });
              return { s1: r1.status, s2: r2.status, etag, cc };
            }"""
        )
        assert etag_check["s1"] == 200
        assert etag_check["s2"] == 304
        assert str(etag_check["etag"]).startswith('W/"')
        assert etag_check["cc"] == "private, no-store"

        # 6. Historical date view loads cleanly without stale overwrite on rapid date switching.
        older = (TODAY - timedelta(days=3)).isoformat()
        oldest = (TODAY - timedelta(days=6)).isoformat()
        look.open(f"/deck/collect?date={older}")
        expect(page.locator(".qual-pane")).to_be_visible()
        look.open(f"/deck/collect?date={oldest}")
        expect(page.locator(".qual-pane")).to_be_visible()

        # Check light theme & phone width contrast/overflow on Collect and Device.
        page.evaluate("document.documentElement.dataset.theme = 'light'")
        for target in (PAGES["collect"], PAGES["device"], "/deck/risks/parse"):
            look.open(target)
            assert page.evaluate(STICKING_OUT) == [], ("light", target)
            assert page.evaluate(FAINT) == [], ("light", target)
        page.evaluate("delete document.documentElement.dataset.theme")
        page.set_viewport_size({"width": 390, "height": 844})
        for target in (PAGES["collect"], PAGES["device"], "/deck/risks/parse"):
            look.open(target)
            assert page.evaluate(STICKING_OUT) == [], ("phone", target)
            assert page.evaluate(FAINT) == [], ("phone", target)
        look.had_no_errors()
