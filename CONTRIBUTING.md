# Contributing, forking and building your own version

Thank you for building on Creator Asset Pipeline. It is released under the **Apache License 2.0** (see `LICENSE`). You may use it,
change it, sell it and fork it. In return, the license asks you to do the following, and we would like you to do it in the spirit
as well as the letter:

## What you must keep
1. **Keep `LICENSE` and `NOTICE` in every copy you distribute**, including releases, zips and installers.
2. **Keep the original creator's attribution visible.** The About page's first tab ("Hypothetical Medical", set in the `about` block of
   `desktop/desktop.config.json`) is the original creator's attribution. `NOTICE` says it must stay. Do not delete it, hide it or replace it.
3. **Add yourself, do not replace us.** Put your own name, story and links in a new About tab by editing `desktop/about-contributors.json`
   (one entry = one tab). Everyone who improves the app gets a tab; nobody's tab removes anyone else's.
4. **Say what you changed.** Apache 2.0 section 4(b) asks that files you modify carry a short, visible note that you changed them
   (for example a comment at the top: `Modified by <you>, <date>: <what>`).
5. **Do not use the H-Med.tv / Hypothetical Medical name or logo as the name of your version**, or to suggest we endorse it. Name your fork
   something of your own. (License section 6 does not grant trademark rights.)

This is plain-language guidance, not legal advice. If you are unsure, read `LICENSE` or ask a lawyer.

## Ground rules for code
- Keep the app **privacy-first**: API keys stay on the user's computer, are never logged and never included in backups or diagnostics.
- Run the checks before you open a pull request:
  - `PYTHONPATH=src python -m pytest tests -q` (Windows: `py -m pytest tests -q` with `set PYTHONPATH=src`)
  - `cd desktop` then `npm test`
  - `python tools/scrub_check.py` (finds keys, emails and personal paths)
- New features need a test. Bug fixes need a test that fails without the fix.
- Do not commit `config/config.json`, `config/brand/brand_card.json`, `node_modules`, generated media or `.mp3` files.

## Ideas that would help
Other editors (Premiere, Final Cut) beyond DaVinci Resolve, more languages, more image and voice providers, better waveform and timing
tools. Share what you built in your own About tab.
