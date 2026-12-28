import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "src"))
from agent import MODEL, Tools, ask  # noqa: E402

st.title("OpsReview")
st.caption(f"Model: {MODEL}. It picks the function; code writes the answer. "
           "Each question is handled on its own.")
tools = Tools()  # reloaded on every question, so changed files are picked up
history = st.session_state.setdefault("history", [])

for role, text in history:
    st.chat_message(role).text(text)

question = st.chat_input("For example: which sites are worst on SLA?")
if question:
    st.chat_message("user").text(question)
    try:
        answer, call = ask(question, tools)
    except Exception as error:
        answer, call = f"Could not reach Gemini. Check your key, model name and limits. ({error})", None
    if call:
        answer += f"\n\n[ran {call[0]} {call[1]}]"
    st.chat_message("assistant").text(answer)
    history += [("user", question), ("assistant", answer)]
