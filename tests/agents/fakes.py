"""Scripted fake LLM for unit tests (never touches the network)."""


class FakeLLM:
    def __init__(self, script: dict[str, list]):
        self.script = {role: list(items) for role, items in script.items()}
        self.calls: list[tuple[str, str, str]] = []

    def structured(self, role, system, user, schema):
        self.calls.append((role, user, system))
        queue = self.script.get(role) or []
        if not queue:
            raise AssertionError(f"FakeLLM: no response left for {role}")
        response = queue.pop(0)
        if isinstance(response, Exception):
            raise response
        assert isinstance(response, schema), f"FakeLLM: expected {schema}, got {type(response)}"
        return response
