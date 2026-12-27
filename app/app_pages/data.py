import io
import os
import zipfile

import pandas as pd
import streamlit as st

import ui
from twin.build import build_twin
from twin.config import OPENING_CASH
from twin.io import OPTIONAL, REQUIRED, clean, load_folder


@st.cache_data(show_spinner=False)
def demo_report():
    return load_folder(ui.DATA)[1]


@st.cache_data(show_spinner=False)
def sample_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in [*REQUIRED, *OPTIONAL]:
            z.write(os.path.join(ui.DATA, f"{n}.csv"), f"{n}.csv")
    return buf.getvalue()


ui.current()                                                # makes sure the sample files exist
with st.card("Use your own shop's files", icon=":material/upload_file:", caption="Nothing leaves this computer"):
    st.markdown("**Needed:** sales, purchases, expenses, stock, products. **Optional:** bills (customers and busy hours) and peers (nearby shops).")
    files = st.file_uploader("CSV files", type="csv", accept_multiple_files=True)
    cash = st.number_input("Cash on the first day of the data (Rs)", value=int(OPENING_CASH), step=1000, width=320)
    with st.container(horizontal=True):
        go = st.button("Clean and build the twin", type="primary", icon=":material/build:", disabled=not files)
        st.download_button("Download sample files", sample_zip(), "sample_shop.zip", "application/zip", icon=":material/download:")
    if go:
        try:
            frames = {os.path.splitext(f.name)[0].lower().split(" ")[0]: pd.read_csv(f) for f in files}
            data, rep = clean(frames)
            with st.spinner("Training on your data (about 30 seconds)..."):
                st.session_state["own"] = build_twin(data, opening_cash=float(cash))
            st.session_state["own_report"] = rep
            st.session_state["own_id"] = st.session_state.get("own_id", 0) + 1
            st.session_state["go_own"] = True
            st.rerun()
        except ValueError as e:                             # also covers unreadable or empty CSV files
            st.error(str(e), title="Could not use these files", icon=":material/error:")

mine = "own_report" in st.session_state
rep = st.session_state["own_report"] if mine else demo_report()
if mine:
    st.success("Your shop is loaded. Every page now shows it.", icon=":material/check_circle:")
with st.card("Cleaning report", icon=":material/cleaning_services:", caption=f"{'Your files' if mine else 'Sample shop'}: {int(rep['rows'].sum())} rows needed fixing"):
    ui.table(rep, alt="What was fixed in each file")
