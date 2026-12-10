"""Hybrid cloud + physical load balancing for AlzGraph over a Tailscale network.

Pieces (see docs/cluster.md):

- `cloud.CloudOrchestrator`: the one orchestrator, in the cloud (a Hugging Face Space on
  the tailnet). It sees every resource (the Space's own worker slots and every physical
  device) and decides where each job runs.
- `node.NodeAgent`: runs on every laptop and talks straight to the cloud orchestrator. It
  knows whether its owner is "asleep" (inside the configured sleep window and no
  keyboard/mouse input for a while), runs jobs only then, and stops them at once when the
  owner comes back.
- `policy`: the placement policies (rule-based load balancer, and an LLM "brain").
- `gateway`: a free, OpenAI-compatible "makeshift API" in front of Claude Code and the
  Gemini CLI / free Gemini API key, for the agents' LLM calls.
- `sim` / `bench`: a simulator and the rules-vs-LLM benchmark.
"""
