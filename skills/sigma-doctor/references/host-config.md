# Host config rule R6: broad command grants

The `host config` rows come from `../scripts/host_config_scan.py`, which reads and never writes.
This page covers R6 (severity `medium`, name `broad-command`).

## What R6 reports

A `Bash` allow rule that puts a wildcard directly after one of these:

- `python`, `python3`, a versioned python such as `python3.12`, or `python*`
- `node`, `bash`, `sh`
- `npx`, `uv`, `uv run`
- `git`, `git push`, `gh`, and gh api

Three spellings of the wildcard count: a space and `*`, `:*`, and `*` with no space. R6 reads the
project's `.claude/settings.json` and `.claude/settings.local.json` and the user's `settings.json`.
It is a report: it does not block, prompt or change a config, and it never prints the matched rule.
One finding per file.

## Not detected

A silent scan does not mean the allow list is narrow. R6 does not see:

- a wildcard before or inside the command (`git -C *`, `git * main`, `* --version`);
- flags or subcommands before the wildcard (`python3 -c *`, `bash -lc *`, `git push origin *`);
- other programs and runners (`npm run`, `pnpm dlx`, `uvx`, `bunx`, `pipx`, `make`, `docker exec`,
  `ssh`, `env`, `pwsh`, `zsh`, `perl`, `ruby`);
- paths to a listed program (`/usr/bin/python3`, `.venv/bin/python`) and other spellings, such as
  `git **` or extra spaces;
- `PowerShell` and `Monitor` rules, exact rules, skill `allowed-tools`, managed settings, and the
  command allow-lists of Cursor and Codex;
- whether an `ask` or `deny` rule, or auto mode, already neutralises a matched rule.

The rule syntax was read from the host's documentation on 2026-12-23. It was not run on a host.
