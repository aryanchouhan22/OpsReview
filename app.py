import re
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "src"))
from agent import MODEL, Tools, ask  # noqa: E402
from kpis import compare, get_kpi  # noqa: E402

EXAMPLES = ["Which sites are worst on SLA?",
            "Why did the overdue rate change this month?",
            "What data problems are there this month?",
            "Who has not sent their file for 2026-09?",
            "Draft a reminder to South-C"]
STATUS = {"met": "✅ On target", "missed": "⚠️ Target missed",
          "no_target": "No target set", "no_data": "No data"}


@st.cache_resource(show_spinner="Reading site files...")
def load_tools():
    return Tools()


def scoreboard(tools, scope, period):
    columns = st.columns(len(tools.kpis))
    for column, (metric, spec) in zip(columns, tools.kpis.items()):
        now = get_kpi(tools.data, tools.kpis, scope, metric, period)
        moved = compare(tools.data, tools.kpis, scope, metric, period)
        change = moved["change"]
        with column.container(border=True):
            st.metric(
                spec["label"],
                "No data" if now["value"] is None else f"{now['value']:.2f}",
                None if change is None else f"{change:+.2f}",
                delta_color="off" if moved["trend"] == "flat"
                else "normal" if spec["higher_is_better"] else "inverse")
            st.caption(STATUS[now["status"]])
            if now["used"] < now["expected"]:
                st.caption(f"Data for {now['used']} of {now['expected']} sites")


def safe(text):
    """Stop names and values being read as Markdown formatting."""
    return re.sub(r"([\\`*_$\[\]#<>~|])", r"\\\1", text)


def show_answer(text, call):
    if text.startswith("DRAFT"):
        st.code(text, language=None)  # has a copy button
    else:
        head, colon, tail = text.partition(": ")
        items = tail.rstrip(".").split("; ")
        if colon and len(items) > 1:  # show lists as bullets
            st.markdown(safe(head) + ":\n" + "\n".join(f"- {safe(i)}" for i in items))
        else:
            st.markdown(safe(text))
    if call:
        with st.expander("How this was answered"):
            st.write(f"Function: `{call[0]}`")
            st.json(call[1])


st.set_page_config(page_title="OpsReview", page_icon="📋", layout="wide")
tools = load_tools()
history = st.session_state.setdefault("history", [])

with st.sidebar:
    st.header("OpsReview")
    scope = st.selectbox("Show figures for", ["All", *sorted(tools.data.region.unique()),
                                              *sorted(tools.data.site.unique())])
    period = st.selectbox("Month", sorted(tools.months, reverse=True))
    st.subheader("Try asking")
    picked = None
    for example in EXAMPLES:
        if st.button(example, use_container_width=True):
            picked = example
    st.divider()
    if st.button("Clear chat", use_container_width=True):
        history.clear()
    if st.button("Reload data", use_container_width=True):
        load_tools.clear()
        st.rerun()
    st.caption(f"Model: {MODEL}. It picks a function and code writes the answer. "
               "All data is synthetic.")

st.title("Operations review")
scoreboard(tools, scope, period)
st.caption("Change is from the previous month, for the same sites. Grey means little change. "
           "The dropdowns change these cards, not the chat.")

typed = st.chat_input("Ask about KPIs, sites or data problems")
question = typed or picked

if not history and not question:
    st.info("Ask a question below or pick one from the side. Each question is answered "
            "on its own, so include the site and month if you mean a specific one.")

for item in history:
    with st.chat_message(item["role"]):
        if item["role"] == "user":
            st.markdown(safe(item["text"]))
        else:
            show_answer(item["text"], item["call"])

if question:
    with st.chat_message("user"):
        st.markdown(safe(question))
    with st.chat_message("assistant"):
        try:
            with st.spinner("Working..."):
                answer, call = ask(question, tools)
        except Exception as error:
            answer, call = ("Could not reach Gemini. Check your API key, model name "
                            f"and limits, then ask again. ({type(error).__name__})"), None
        show_answer(answer, call)
    history += [{"role": "user", "text": question},
                {"role": "assistant", "text": answer, "call": call}]
