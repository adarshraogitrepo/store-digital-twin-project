"""Opens every page of the app without a browser and fails on any error."""
import os

import pytest
from streamlit.testing.v1 import AppTest

from twin.build import DATA

APP = os.path.join(os.path.dirname(__file__), "..", "app", "app.py")
PAGES = ["Overview", "Forecast", "Cash and what-if", "Pricing and markdown", "Stock and waste", "3D shop", "Evaluation", "Data"]


@pytest.mark.skipif(not os.path.exists(os.path.join(DATA, "sales.csv")), reason="run python -m twin.data_gen first")
@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("day", ["2025-10-01", "2025-12-31"])
def test_page_opens(page, day):
    app = AppTest.from_file(APP, default_timeout=180)
    app.session_state["page"] = page
    app.session_state["when"] = day
    app.run()
    assert not app.exception, app.exception
    assert app.title[0].value == page
