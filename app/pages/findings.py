import json

import streamlit as st

from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.app import state
from alzgraph.app.render import card_markdown, md_escape, result_markdown

st.title("Agent findings")
st.caption("An offline library of Critic-accepted hypothesis cards. " + IN_SILICO_LINE)

findings = state.findings_or_stop()
if findings is None:
    st.info("No agent findings published yet.")
    st.stop()

st.caption(md_escape(f"Model {findings.model}, created {findings.created_at}, "
                     f"snapshot {findings.snapshot}"))
if not state.findings_match_pinned_snapshot(findings):
    st.warning("These findings were produced from a different data snapshot.")
query = st.text_input("Filter by gene or keyword").strip().lower()


def _matches(entry) -> bool:
    if not query:
        return True
    text = [entry.question, entry.gene or "", entry.answer]
    for c in entry.cards:
        text += [c.gene, c.rationale, *c.chain, *c.graph_evidence]
    return any(query in t.lower() for t in text)


entries = [e for e in findings.entries if _matches(e)]
st.caption(f"{len(entries)} of {len(findings.entries)} entries")

c1, c2 = st.columns(2)
c1.download_button("Download JSON",
                   json.dumps({**findings.model_dump(), "entries": [e.model_dump() for e in entries]},
                              ensure_ascii=False, indent=2),
                   file_name="findings.json", mime="application/json")
c2.download_button("Download Markdown",
                   "\n\n---\n\n".join(result_markdown(e.question, e.model_dump()) for e in entries),
                   file_name="findings.md", mime="text/markdown")

for e in entries:
    st.subheader(md_escape(e.question))
    st.markdown(md_escape(e.answer))
    if e.error:
        st.caption("Part of this answer could not be completed.")
    if not e.cards:
        st.caption("No verified hypothesis card for this question.")
    for c in e.cards:
        with st.container(border=True):
            st.markdown(card_markdown(c.model_dump()))
    st.caption(IN_SILICO_LINE)
