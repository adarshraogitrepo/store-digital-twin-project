"""Streamlit app for the shop digital twin. Run with: streamlit run app/app.py"""
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui                                                                         # noqa: E402

st.set_page_config(page_title="Shop digital twin", page_icon=":material/storefront:", layout="wide")


def page(file, title, icon, text):
    return st.Page(f"app_pages/{file}.py", title=title, icon=f":material/{icon}:", help=text)


pages = {
    "Today": [page("overview", "Overview", "dashboard", "Cash risk, alerts and the key numbers."),
              page("shop", "3D shop", "view_in_ar", "The shelves today, and a film of one possible future.")],
    "Plan": [page("cash", "Cash and what-if", "account_balance_wallet", "The next 90 days of cash, and what would change it."),
             page("forecast", "Forecast", "trending_up", "Expected sales of each product, with reasons."),
             page("prices", "Prices and markdowns", "sell", "Recommended prices inside legal limits."),
             page("stock", "Stock and suppliers", "inventory_2", "Festival buying, waste, slow stock, suppliers, reorder rules.")],
    "Shoppers": [page("customers", "Customers and baskets", "groups", "Customer types, who may have left, what sells together."),
                 page("footfall", "Busy hours and staff", "schedule", "Expected bills per hour and people needed.")],
    "Market": [page("market", "What to stock next", "add_business", "New product ideas and a comparison with nearby shops.")],
    "About": [page("evaluation", "Evaluation", "fact_check", "How well every model does against the truth."),
              page("data", "Data", "database", "Upload your own files and see what was cleaned.")],
}
chosen = st.navigation(pages)

with st.sidebar:
    options, names = list(ui.DEMO_DATES), dict(ui.DEMO_DATES)
    if "own" in st.session_state:
        options.append("own")
        names["own"] = f"My upload ({st.session_state['own']['today']:%d %b %Y})"
    if st.session_state.pop("go_own", False):
        st.session_state["when"] = "own"
    # keep the choice when moving between pages
    st.session_state["when"] = st.session_state.get("when", options[0]) if st.session_state.get("when") in options else options[0]
    st.selectbox("Pretend today is", options, format_func=names.get, key="when", help="The twin only uses data up to this day.")
    st.caption(":material/dark_mode: Light or dark: open the :material/more_vert: menu at the top right.")
    st.caption("Demo data is synthetic. A planning tool, not financial or legal advice. Festival dates are approximate.")

st.title(chosen.title, icon=chosen.icon)
if st.session_state["when"] == "own" and st.session_state.get("own_notes") and chosen.title != "Data":
    st.caption(":material/info: Some of your data was missing, so parts of this are estimates. The Data page lists what was assumed.")
    lost = st.session_state.get("own_lost", [])
    if lost and chosen.title in ("Overview", "Cash and what-if", "Prices and markdowns"):
        st.warning(f"The cash risk is only a rough guess, because you gave no {' or '.join(lost)} file. It can be far too high or too low.",
                   icon=":material/warning:")
chosen.run()
