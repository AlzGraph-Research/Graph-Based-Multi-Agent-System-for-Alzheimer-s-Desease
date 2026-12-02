import json

import streamlit as st

from alzgraph.agents.findings import SAMPLE_QUESTIONS
from alzgraph.agents.graph import IN_SILICO_LINE, MAX_QUESTION_CHARS
from alzgraph.app import state
from alzgraph.app.chat import handle_question
from alzgraph.app.render import card_markdown, md_escape, result_markdown, trace_rows

UNCONFIGURED = "Agent chat is not configured on this deployment."

kb = state.kb_or_stop()
gate = state.get_gate()
llm = state.get_llm()
session = st.session_state

st.title("Ask the agents")
st.caption("Questions are answered by agents over the frozen knowledge graph. " + IN_SILICO_LINE)

if llm is None:
    st.info(UNCONFIGURED)
counts = st.empty()


def _can_ask() -> bool:
    return llm is not None and gate.session_remaining(session) > 0 and gate.daily.remaining() > 0


clicked = None
cols = st.columns(3)
for i, q in enumerate(SAMPLE_QUESTIONS[:3]):
    if cols[i].button(q, key=f"example_{i}", disabled=not _can_ask()):
        clicked = q
typed = st.chat_input("Ask about candidate genes or pathways", max_chars=MAX_QUESTION_CHARS,
                      disabled=not _can_ask())
question = typed or clicked

notice = None
if question:
    with st.spinner("The agents are working on your question..."):
        reply = handle_question(question, session, gate, kb, llm)
    if reply["result"] is None:
        notice = reply["message"] or "Something went wrong while answering."

counts.caption(f"Questions left: {gate.session_remaining(session)} of {gate.session_limit} "
               f"this session, {gate.daily.remaining()} today for the public demo.")

for item in session.get("history", []):
    r = item["result"]
    with st.chat_message("user"):
        st.markdown(md_escape(item["question"]))
    with st.chat_message("assistant"):
        st.markdown(md_escape(r.get("answer")))
        if r.get("stopped_by_budget"):
            st.caption("The agents stopped early because they reached their step budget.")
        if r.get("error"):
            st.caption("Part of this answer could not be completed.")
        for card in r.get("cards") or []:
            with st.container(border=True):
                st.markdown(card_markdown(card))
        st.caption(IN_SILICO_LINE)
        with st.expander("Trace"):
            st.dataframe(trace_rows(r.get("trace")), hide_index=True)

if notice:
    st.warning(notice)

history = session.get("history", [])
if history:
    c1, c2 = st.columns(2)
    c1.download_button("Download session (JSON)", json.dumps(history, ensure_ascii=False, indent=2),
                       file_name="alzgraph-session.json", mime="application/json")
    c2.download_button("Download session (Markdown)",
                       "\n\n---\n\n".join(result_markdown(h["question"], h["result"])
                                          for h in history),
                       file_name="alzgraph-session.md", mime="text/markdown")
