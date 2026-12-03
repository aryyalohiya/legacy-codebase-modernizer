"""The list of known agents, filled by @register_agent in each agent module."""

from project.agents.base import Agent
from project.discovery import import_submodules

_AGENTS: dict[str, type[Agent]] = {}


def register_agent[A: type[Agent]](agent_cls: A) -> A:
    """Class decorator: add an agent class to the list under its name."""
    name = agent_cls.name
    if name in _AGENTS:
        raise ValueError(f"Agent '{name}' is registered twice")
    _AGENTS[name] = agent_cls
    return agent_cls


def get_agents() -> dict[str, type[Agent]]:
    """Import every agent module (so each registers itself), then return a copy of the list."""
    import_submodules("project.agents")
    return dict(_AGENTS)
