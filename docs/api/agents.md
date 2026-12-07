# `geotoolkit.agents`

Role-based AI assistant skills that users name themselves (`geotoolkit agents init`).

Usage, configuration and limits are described in the [agents guide](../agents.md). The functions and classes
below are the public API: the names in `geotoolkit.agents.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
from geotoolkit.agents import install_agents, resolve_names, role_keys, validate_name

role_keys()                                    # ['estimation', 'gis', 'review', 'reporting']
resolve_names({"estimation": "Ada"})
# {'estimation': 'Ada', 'gis': 'GIS Assistant', 'review': 'Reviewer', 'reporting': 'Reporting Assistant'}
validate_name("1bad")
# ValueError: invalid agent name '1bad': start with a letter; use letters, digits, space . _ -
install_agents(".claude/skills", {"estimation": "Ada", "gis": "Mira"})   # writes one SKILL.md per role
```

## Reference

::: geotoolkit.agents
