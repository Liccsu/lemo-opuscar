---
name: lemo-opuscar
description: Direct and render original short films, animations, explainers, promos and documentaries in code using the Lemo-Opuscar style library. Use for choosing film styles, planning or making a film from a topic, footage or real data, and creating or reusing personal styles (视频、短片、动画、科普、剪辑纪实、选风格、改风格). Skip simple trimming, conversion and unrelated coding work.
---

# Lemo-Opuscar

Work in the user's language. First look for their own styles in `~/lemo-my-styles/README.md` when accessible, or in an index they provided. Keep the starting workspace and the skill directory separate. Never put user projects in the installed plugin.

## Find the guides

- In the packaged edition read [AGENTS.md](references/library/AGENTS.md) and [the style index](references/library/styles/README.md) relative to this skill. Use the host's skill resource reader if the package is virtual. In a checkout read `AGENTS.md` and `styles/README.md` at the repository root. For a standalone source copy without those files, resolve the library first with the preflight below. Read the chosen `styles/<slug>/STYLE.md` in full.
- For film requests follow **Start**, **Finding the style** and **Workflow** in `AGENTS.md`. Read `DIRECTOR.md` and `TECHNIQUE.md` for production, `core/README.md` for flags and `MY-STYLES.md` for creating, adapting or reusing personal styles.
- Use the host's question control when available or ask in plain chat and wait. When invoked without text ask “Language 语言” first with 中文 and English and allow free text. Keep the full style list in chat. Skip questions already answered. Do not start installing dependencies just to browse styles.
- With no executable workspace, use the bundled guides to choose a style, take the brief, and write the treatment, shot timings and production source that the user wants. If a resource is unavailable, request the matching file or a workspace with this fork. Explain any rendering limits. Never claim to have run tools or produced a verified MP4 without doing so.

## Run in a writable workspace

Use Python 3.11+ (`python -X utf8` on Windows, `python3` on macOS/Linux). Invoke [scripts/setup.py](scripts/setup.py) by absolute path from the starting folder. If a host provides only a virtual bundle, materialize it there with the host's supported tools before running scripts.

1. Run `python "<skill>/scripts/setup.py"` for the preflight. Keep the printed absolute `LIB` as the library root. The packaged edition copies its library to a writable cache. For a standalone source skill without a library use `init` to fetch the Liccsu fork only when network access is available. Use `LEMO_OPUSCAR_HOME` for an existing local checkout or an explicit writable cache. Do not update a user's checkout or install system software.
2. Before the single brief, report missing tools, begin `python "<skill>/scripts/setup.py" deps` for production when available and keep track of it. Add `deps voice` or `deps music` only if needed. Use the native commands in `TECHNIQUE.md` §1 wherever the guides show shell commands. For Chinese narration use offline Kokoro unless the user agrees to send the narration to Microsoft's edge-tts service. Mention needed downloads in the brief.
3. For ✦ styles prefer an available host image tool that can return usable files. Follow `core/README.md` **Image generation**. The CLI check applies only to the CLI route. Never substitute code-drawn characters. If a storyboard is requested, show real frames and wait for approval before production.
4. Make `films/<name>/` inside a checkout or `<name>/` in the starting workspace outside it. Write `TREATMENT.md` with three structures and a choice **before** reading any `DEMO.md` or demo source. Follow the documentary material and personal style exceptions in the guides. Use `demo <slug>` for a sparse clone. A bundle includes demo notes and documentary research tools, omitting the full demo sources and posters. Learn techniques only and direct a new film.
5. Run render tools from `LIB` with absolute project paths. Reference `/core/` and `/node_modules/` in pages. If PATH is incomplete, use `python "<skill>/scripts/setup.py" run node …` or `run python …` from the starting workspace. Quote file paths. On Windows or without a POSIX shell provide a reproducible `build.py` using argument lists and `core/render/mux.py`.
6. Check the actual frames, sound, duration, captions and final files per `DIRECTOR.md` §11. Return the film, requested sources and supporting files through the host's file delivery controls or local paths. Disclose missing checks. In an ephemeral workspace offer an export of confirmed personal styles instead of promising persistence. Leave no running jobs.

Adapted for ChatGPT and Codex from [Lemo-Opuscar by Lemomo (LemoLab)](https://github.com/lemomo-ai/lemo-opuscar). [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).
