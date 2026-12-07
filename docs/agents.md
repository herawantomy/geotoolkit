# agents - AI assistant skills you name yourself

Four role-based skill files for AI coding assistants (Claude Code skills or similar), each describing how an
assistant should work on one part of an exploration / resource-geology workflow and when to hand over to the
others. You choose each assistant's name when you install them. Status: **beta**.

| Role key | Skill | Does | Hands over to |
|---|---|---|---|
| `estimation` | resource-estimation-assistant | database lineage, compositing, domains, estimation design and validation | gis, review, reporting |
| `gis` | gis-spatial-assurance | CRS, collars, grids and surfaces, conversions, map QA | estimation, review |
| `review` | independent-reviewer | reproduces numbers, reconciles reports, release-gate advice | all |
| `reporting` | reporting-assurance | assembles reports and decks, consistency, visual QA | review |

All four keep the same boundary: they support a Competent / Qualified Person and never sign off.

## Install

```bash
geotoolkit agents init                      # asks one name per role (Enter keeps the default)
```

```
Name for the geology and resource-estimation assistant [Resource Assistant]: Ada
Name for the GIS and spatial-assurance assistant [GIS Assistant]: Mira
Name for the independent reviewer [Reviewer]: Rex
Name for the reporting and assurance lead [Reporting Assistant]: Noor
wrote .claude/skills/ada-resource-estimation-assistant/SKILL.md
...
```

Without questions (for scripts): `geotoolkit agents init --name estimation=Ada --name gis=Mira --yes`.
Use `--target` for another folder and `--force` to replace existing files.

From Python:

```python
from geotoolkit.agents import install_agents
install_agents(".claude/skills", {"estimation": "Ada", "gis": "Mira"})
```

## How naming works

Templates contain `{{AGENT_NAME}}` for the assistant itself and `{{ESTIMATION_AGENT}}`, `{{GIS_AGENT}}`,
`{{REVIEW_AGENT}}`, `{{REPORTING_AGENT}}` for the others, so every hand-over uses the names you chose. Names must
start with a letter, be distinct, and use letters, digits, spaces, `.`, `_` or `-` (max 40 characters).

## Limits

The skills are instructions, not code: how well they work depends on the assistant that reads them. They refer
to `geotoolkit` commands for the mechanical checks.
