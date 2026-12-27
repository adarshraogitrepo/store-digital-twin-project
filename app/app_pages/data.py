import hashlib
import io
import os
import zipfile

import pandas as pd
import streamlit as st

import ui
from twin import importer
from twin.build import build_twin
from twin.explain import rupees
from twin.io import OPTIONAL, REQUIRED, cash_history, clean, load_folder

KINDS = list(importer.FIELDS)
TITLES = {"sales": "Sales", "bills": "Bills", "purchases": "Purchases", "expenses": "Expenses", "stock": "Stock counts",
          "products": "Product list", "peers": "Nearby shops"}
SKIP, NONE = "Do not use this file", "(not in my file)"


@st.cache_data(show_spinner=False)
def demo_report():
    return load_folder(ui.DATA)[1]


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


@st.cache_data(show_spinner=False)
def sample_zip():
    files = {}
    for n in [*REQUIRED, *OPTIONAL]:
        with open(os.path.join(ui.DATA, f"{n}.csv"), encoding="utf-8") as f:
            files[f"{n}.csv"] = f.read()
    return zipped(files)


@st.cache_data(show_spinner="Reading your file...", max_entries=20)
def read(raw, name):
    df = importer.read_table(raw)
    return df, *importer.guess(df, name)


@st.cache_data(show_spinner=False, max_entries=60)
def match(raw, name, kind):
    return importer.match_columns(read(raw, name)[0], kind)


@st.cache_data(show_spinner=False, max_entries=60)
def convert(raw, name, kind, columns, order):
    return importer.convert(read(raw, name)[0], kind, dict(columns), order)


def show_guide():
    st.markdown("**You only need one file to start: your sales.** Each row needs a **date**, a **product** and a **quantity**, plus a price or a total. "
                "For a cash warning you can trust, add your **purchases** and **expenses** too.")
    st.markdown("- Column names, their order, the date style and extra columns do not matter. The app works them out and you can correct it.\n"
                f"- You need at least **{importer.MIN_DAYS} days** of sales. A year or more is better, because the app can only learn a Diwali it has seen.\n"
                "- Files must be **CSV**. In Excel or your billing app, choose Export or Save as, then CSV.")
    kind = st.pills("Show me the file for", KINDS, default="sales", required=True, format_func=TITLES.get, key="guide_kind")
    st.caption(importer.ABOUT[kind] + (". **Needed**" if kind == "sales" else ". Optional") + ".")
    ui.table(importer.guide(kind), labels=dict(column="Column", also="Names it also understands"), alt=f"Columns of the {kind} file")
    st.markdown("For example:")
    st.dataframe(pd.read_csv(io.StringIO(importer.template(kind))).dropna(axis=1, how="all"), hide_index=True, width="content", alt=f"Example {kind} file")
    with st.container(horizontal=True):
        st.download_button("Templates", zipped({f"{k}.csv": importer.template(k) for k in KINDS}), "templates.zip", "application/zip",
                           icon=":material/draft:", help="One small example file of each kind. Replace the rows with yours.")
        st.download_button("Full sample shop", sample_zip(), "sample_shop.zip", "application/zip", icon=":material/download:",
                           help="Two years of made-up data, to try the upload with.")


def review(file):
    """One uploaded file: show what was understood and let the user correct it. Returns (kind, table) or None."""
    raw = file.getvalue()
    fid = hashlib.md5(raw + file.name.encode()).hexdigest()[:10]
    try:
        df, kind0, _ = read(raw, file.name)
    except (ValueError, UnicodeError) as e:
        st.error(f"**{file.name}**: {e}", icon=":material/error:")
        return None
    box = st.container()
    with st.expander(f"{file.name}: check the columns", icon=":material/rule:"):
        kind = st.selectbox("What is this file?", [*KINDS, SKIP], index=KINDS.index(kind0), format_func=lambda k: TITLES.get(k, k), key=f"{fid}_kind")
        if kind == SKIP:
            box.caption(f"{file.name}: not used")
            return None
        found, columns = match(raw, file.name, kind), {}
        options = [NONE, *df.columns]
        with st.grid(3, min_column_width=200):
            for f, (needed, _, meaning, _) in importer.FIELDS[kind].items():
                col, sure = found.get(f, (NONE, 0))
                pick = st.selectbox(f.replace("_", " ").capitalize() + (" (needed)" if needed else ""), options, index=options.index(col), help=meaning,
                                    key=f"{fid}_{kind}_{f}")
                columns[f] = None if pick == NONE else pick
        order, proven = "day", True
        date_cols = [columns[f] for f, spec in importer.FIELDS[kind].items() if spec[1] == "date" and columns[f]]
        if date_cols:
            order, proven = importer.date_order(df[date_cols[0]])
            order = st.segmented_control("Dates like 03/11/2026 mean", ["day", "month"], default=order, required=True, key=f"{fid}_{kind}_order",
                                         format_func={"day": "3 November", "month": "March 11"}.get)
        st.caption("First rows of your file")
        st.dataframe(df.head(5), hide_index=True, alt=f"First rows of {file.name}")
    lost = importer.missing_fields(df, kind, columns)
    if lost:
        words = ", ".join(f.replace("_", " ") for f in lost)
        box.warning(f"**{file.name}** looks like **{TITLES[kind]}**, but I could not find: {words}. Choose the column below, change the file type, or leave it out.",
                    icon=":material/help:")
        return None
    try:
        table, notes = convert(raw, file.name, kind, tuple(columns.items()), order)
    except ValueError as e:
        box.error(f"**{file.name}**: {e}", icon=":material/error:")
        return None
    text = f"**{file.name}** is **{TITLES[kind]}**: {len(table):,} rows"
    if date_cols:
        d = table[next(f for f, spec in importer.FIELDS[kind].items() if spec[1] == "date")]
        text += f" from {d.min():%d %b %Y} to {d.max():%d %b %Y}"
    unsure = [f"{f.replace('_', ' ')} = '{c}'" for f, (c, sure) in found.items() if sure < 0.75 and columns.get(f) == c]
    if unsure:
        notes = [f"Please check this guess: {', '.join(unsure)}.", *notes]
    if not proven:
        notes = ["The dates could be day first or month first. Day first is used.", *notes]
    (box.warning if notes else box.success)("  \n".join([text + ".", *notes]), icon=":material/help:" if notes else ":material/check_circle:")
    return kind, table


ui.current()                                                # makes sure the sample files exist
with st.card("What should my data look like?", icon=":material/menu_book:"):
    show_guide()

with st.card("Use your own shop's files", icon=":material/upload_file:", caption="Files are read on the computer running this app and are not sent anywhere else"):
    files = st.file_uploader("CSV files, one or many", type=["csv", "txt", "tsv"], accept_multiple_files=True, key="files")
    parts = {}
    for file in files or []:
        done = review(file)
        if done:
            parts.setdefault(done[0], []).append(done[1])

    if parts:
        st.markdown("**A few questions about your shop**")
        margin, costs = 18, 0
        with st.grid(3, min_column_width=220):
            cash = st.number_input("Cash you had on the last day of the sales file (Rs)", value=None, step=1000, placeholder="For example 60000", key="cash_now")
            if "expenses" not in parts:
                costs = st.number_input("Fixed costs a month (Rs)", 0, step=1000, key="costs_now", help="Rent, wages, electricity, loan, and what you take home.")
            if "products" not in parts or not any("cost" in t and t["cost"].notna().all() for t in parts["products"]):
                margin = st.slider("Usual profit margin", 1, 60, 18, format="%d%%", key="margin_now", help="Used only for products whose cost is not in your files.")
        try:
            frames, said = importer.assemble({k: [t.copy() for t in v] for k, v in parts.items()}, margin / 100, costs)
        except ValueError as e:
            frames = None
            st.error(str(e), title="Not enough to build the shop yet", icon=":material/error:")
        if frames:
            if said:
                with st.expander(f"What was filled in or changed ({len(said)})", icon=":material/info:", expanded=True):
                    st.markdown("\n".join(f"- {t}" for t in said))
            if cash is None:
                st.caption("Enter your cash to continue. The cash forecast starts from it.")
            if st.button("Build my shop", type="primary", icon=":material/build:", disabled=cash is None):
                try:
                    data, rep = clean(frames)
                    with st.spinner("Learning your shop (about 30 seconds)..."):
                        opening = float(cash) - float(cash_history(data, 0.0).iloc[-1])      # work back from today's cash
                        twin = build_twin(data, opening_cash=opening)
                except ValueError as e:
                    st.error(str(e), title="Could not build the shop", icon=":material/error:")
                else:
                    st.session_state.update(own=twin, own_report=rep, own_notes=said, own_lost=[k for k in ("purchases", "expenses") if k not in parts],
                                            own_id=st.session_state.get("own_id", 0) + 1, go_own=True)
                    st.rerun()

mine = "own_report" in st.session_state
rep = st.session_state["own_report"] if mine else demo_report()
if mine:
    own = st.session_state["own"]
    st.success(f"Your shop is loaded: {len(own['names'])} products, cash {rupees(own['cash0'])} on {own['today']:%d %b %Y}. Every page now shows it.",
               icon=":material/check_circle:")
    if st.session_state.get("own_notes"):
        with st.card("What the app assumed about your shop", icon=":material/info:"):
            st.markdown("\n".join(f"- {t}" for t in st.session_state["own_notes"]))
with st.card("Cleaning report", icon=":material/cleaning_services:", caption="Your files" if mine else "Sample shop"):
    fixed = rep[rep["rows"] > 0]
    if len(fixed):
        ui.table(fixed, alt="What was fixed in each file")
    else:
        st.markdown(f"Checked {len(rep)} kinds of mistakes, such as duplicate rows and absurd prices. Nothing more needed fixing.")
