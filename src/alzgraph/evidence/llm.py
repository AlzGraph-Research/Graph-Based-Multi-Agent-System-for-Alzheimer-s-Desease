"""LLM client and hypothesis writer (OpenAI-compatible)."""
import json
import os
import re
import time
from collections.abc import Mapping

from alzgraph.config import REPORT_LANGUAGE
from alzgraph.io import log

SYSTEM_PROMPT = (
    "You are a careful biomedical writing assistant. Use ONLY the evidence packet you are given. "
    "Cite papers as [PMID:12345678] using PMIDs that appear in the packet. "
    "Never invent facts, papers or numbers. If the evidence is thin, say so plainly. "
    "Association is not causation: present everything as a hypothesis.")



def llm_settings_ok(env: Mapping[str, str], skip: bool) -> bool:
    return (not skip) and all(env.get(k) for k in ("LLM_API_KEY", "LLM_MODEL"))


def make_client():
    from openai import OpenAI
    return OpenAI(api_key=os.environ["LLM_API_KEY"],
                  base_url=os.environ.get("LLM_BASE_URL") or None)


def write_hypothesis(client, disease_name, packet, max_retries=6):
    from openai import RateLimitError
    prompt = (f"Disease: {disease_name}\nWrite in {REPORT_LANGUAGE}, 100-140 words, a hypothesis for "
              f"why gene {packet['gene']} may be involved in this disease. Cover: (1) network "
              f"evidence, (2) pathway context, (3) literature evidence, (4) uncertainty.\n\n"
              f"EVIDENCE PACKET (JSON):\n{json.dumps(packet, ensure_ascii=False)}")
    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=os.environ["LLM_MODEL"], max_tokens=350,
                messages=[{"role": "system", "content": SYSTEM_PROMPT},
                          {"role": "user", "content": prompt}])
            txt = resp.choices[0].message.content or ""
            return re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()
        except RateLimitError as e:
            m = re.search(r"try again in ([\d.]+)(ms|s)", str(e))
            wait = (float(m.group(1)) / (1000 if m.group(2) == "ms" else 1) + 1) if m else 15 * (attempt + 1)
            log(f"      LLM rate limit, waiting {wait:.0f}s")
            time.sleep(wait)
        except Exception as e:
            log(f"      LLM error: {str(e)[:120]}")
            return None
    return None
