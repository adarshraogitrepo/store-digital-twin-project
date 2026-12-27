"""Opens every page of the app without a browser and fails on any error."""
import os

import pytest
from streamlit.testing.v1 import AppTest

from twin.build import DATA, load_or_build

APP = os.path.join(os.path.dirname(__file__), "..", "app", "app.py")
PAGES = ["overview", "shop", "cash", "forecast", "prices", "stock", "customers", "footfall", "market", "evaluation", "data"]
pytestmark = pytest.mark.skipif(not os.path.exists(os.path.join(DATA, "bills.csv")), reason="run python -m twin.data_gen first")


def open_page(page, **state):
    app = AppTest.from_file(APP, default_timeout=240)
    for k, v in state.items():
        app.session_state[k] = v
    app.run()
    if page != "overview":
        app.switch_page(f"app_pages/{page}.py").run()
    assert not app.exception, app.exception
    return app


def views(app):
    """The options of the view switch, if the page has one."""
    return [w for w in app.get("button_group") if w.label in ("View", "Topic", "Show")]


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("day", ["2026-10-20", "2026-12-26"])
def test_page_opens_in_every_view(page, day):
    app = open_page(page, when=day)
    assert app.session_state["when"] == day              # the date must survive a page change
    for switch in views(app):
        for option in switch.options:
            views(app)[0].set_value(option).run()
            assert not app.exception, (option, app.exception)


def test_presets_change_the_answer():
    app = open_page("cash", when="2026-10-20")
    before = app.metric[0].value
    app.button(key="preset_:material/warning: Everything goes wrong").click().run()
    assert not app.exception
    assert app.session_state["w_shock"] == -20
    assert app.metric[0].value != before


@pytest.mark.parametrize("page", PAGES)
def test_upload_without_optional_files(page):
    """A shop with only the five needed files must open every page."""
    twin = load_or_build("2026-10-20")
    own = {**twin, "data": {k: v for k, v in twin["data"].items() if k not in ("bills", "peers")}}
    app = open_page(page, when="own", own=own, own_id=1)
    assert app.session_state["when"] == "own"
