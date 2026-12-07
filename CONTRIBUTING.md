# Contributing

Thanks for helping. A few rules keep the toolkit reliable:

1. **Set up:** `python -m pip install -e ".[all,dev]"`.
2. **Test first:** add or update a test in `tests/` for every change; `pytest` must pass.
3. **Lint:** `ruff check .` must be clean.
4. **Synthetic data only:** never commit real project data, coordinates, client or company names. Extend the
   generators in `geotoolkit.datasets` (or a module's `synthetic.py`) and plant the case you want to test.
5. **Config, not constants:** new paths, column names and thresholds belong in the YAML config.
6. **Document:** update the module page in `docs/` and add a line to `CHANGELOG.md`.

Report bugs and ideas through GitHub issues, with a minimal synthetic example if possible.
