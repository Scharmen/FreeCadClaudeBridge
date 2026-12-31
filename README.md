# FreeCadClaudeBridge

Design **models for 3D printing by chat**: describe what you want to Claude in a chat panel inside FreeCAD (or from Claude Code), and Claude builds it in your open FreeCAD document, checks walls, overhangs and fits, and exports print-ready files. Every Claude step is one undo step.

The main focus of this project is printable models: toys, storage, figures, scale models and spare parts that come out of the printer ready to use.

![FreeCAD with an Audi RS5 at 1:24 and the Claude chat, whose table lists the details that are delicate to print](docs/images/freecad-window.png)

*An Audi RS5 at 1:24, built by Claude from photos, and Claude's answer to which details are delicate to print. Version 1.31.1 with FreeCAD 1.1 on macOS; the 3D view is FreeCAD's own image export.*

## Made by chat

Each built from a few sentences in the chat panel (renders of the real files):

| | |
|---|---|
| ![A modular Duplo-compatible dollhouse with furniture in every room](docs/images/model-dollhouse.png) | ![A storage house for Tonie figures](docs/images/model-tonie-house.png) |
| **Dollhouse** for a two-year-old: three modules that click together, furnished rooms | **Tonie storage house:** a slot for every figure, tiled roof |
| ![A 20 × 20 cm Duplo-compatible play board with a house, trees and a river](docs/images/model-playboard.png) | ![The Audi RS5 at 1:24 from the front](docs/images/rs5-front.png) |
| **Play board:** 20 × 20 cm Duplo-compatible tiles | **Audi RS5** at 1:24, built from photos ([rear view](docs/images/rs5-rear.png)) |

## Install

You need **[FreeCAD](https://www.freecad.org/downloads.php) 1.0+** and **[Claude Desktop](https://claude.ai/download)**, signed in (on Linux, [Claude Code](https://claude.com/claude-code) is enough).

**Download the installer and open it:** [macOS](https://github.com/Scharmen/FreeCadClaudeBridge/releases/latest/download/FreeCAD-Claude-Installer-macOS.dmg) · [Windows](https://github.com/Scharmen/FreeCadClaudeBridge/releases/latest/download/FreeCAD-Claude-Installer-Windows.cmd) · [Linux](https://github.com/Scharmen/FreeCadClaudeBridge/releases/latest/download/FreeCAD-Claude-Installer-Linux.sh) (run it with `sh`). The links always lead to the newest [release](https://github.com/Scharmen/FreeCadClaudeBridge/releases/latest).

**macOS blocks it the first time**, because it is not signed by Apple: double-click *Install FreeCAD Claude* in the disk image, close the warning, then choose *System Settings → Privacy & Security → Open Anyway* and confirm. On macOS 14 and older, right-click → *Open* is enough.

**Or one line:**

```bash
curl -fsSL https://raw.githubusercontent.com/Scharmen/FreeCadClaudeBridge/main/install.sh | sh
```

```powershell
irm https://raw.githubusercontent.com/Scharmen/FreeCadClaudeBridge/main/install.ps1 | iex
```

The setup window checks what is missing, offers to install it, then adds the `freecad` plugin to Claude and the chat panel to FreeCAD. Run it again to repair.

<details><summary>Manual install, settings, update, remove</summary>

- **Manual:** install [uv](https://docs.astral.sh/uv/), then in Claude Code `/plugin install freecad --marketplace Scharmen/FreeCadClaudeBridge` and `/freecad:setup` (pass `--freecad <path>` if FreeCAD isn't found). `/freecad:status` checks everything.
- **Settings:** *Preferences → Claude Bridge* in FreeCAD (general, chat, saving, learning, advanced), or `/freecad:settings`.
- **Update:** the panel checks once a day and offers **Update now**; or the **…** menu → *Check for updates*. Restart FreeCAD to load a new version.
- **Remove:** `/freecad:setup --uninstall` (add `--purge` for history and snapshots), then `/plugin uninstall freecad@freecad-claude`.

</details>

## Use

![The Claude chat on the dollhouse: a main chat with three sub chats, a table answer and the line that names the model](docs/images/panel.png)

- **Ask in the panel**, e.g. "a 40 × 30 × 10 mm block with a 10 mm hole, export it as STEP". Your active document and selection go along, so "make this face 2 mm thicker" works. ⚡ **Auto** skips the approvals; **Stop** ends a turn.
- **Chats belong to models:** clicking one opens its model and continues the same session. **New model** starts an empty file with its own chat, **New sub chat** another chat about the current model. For a model in parts, ask for sub chats ("open sub chats for the roof and the ground floor", or `/sub Roof`): each starts with the main chat's history and changes only its part.
- **One folder per model:** `~/Documents/FreeCAD Projects/<Name>/` with the model, `exports/`, `print/` and `references/`. The two lines under the panel's title always link the model file and its newest print files; a click shows them in Finder or Explorer.
- **From pictures:** drop a photo or sketch into the chat; Claude reads its details, also in shadow, can trace it, turn it into a relief, or compare the model against it. The chat shows which pictures it compares and which web pages it reads.
- **See what changed:** after an answer that changed the model, the chat shows it before and after with the changes outlined, and buttons to export or check it without Claude.
- **Model, effort, permissions** sit in the text field, with the exact model version (Opus 5.6 by default); the line under each answer names the model that gave it. Hover over any control for what it does. The header shows your plan and usage.
- **Plan used up?** The chat says which limit it was and when it resets, keeps your message, and offers to continue automatically after the reset. FreeCAD has to stay open with the model in front.
- **In Claude Code:** just ask; the `freecad` tools talk to the running FreeCAD.

![The chat with pictures of the car before and after its rims turned gold, and the buttons Export 3MF, Only the selected part and Check print](docs/images/panel-before-after.png)

## Printing

![The 3D print dialog for the dollhouse next to three pages of the assembly guide it made](docs/images/print-export.png)

- **3D print** (the cube) in the panel (or the File menu) asks for your printer and whether to plug or glue, and writes into the model's `print/` folder.
- **One print where possible:** the whole model as one coloured 3MF and STL; moving parts (wheels, knobs) apart with axles. What one print cannot hold becomes a kit: bodies that touch print together in as many colours as your printer has slots, and each remaining part plugs into its host with a keyed peg, a pocket or its own seat. Glue is the last resort, and the guide says where and why.
- **A running export is always visible:** a strip above the text field shows the step and the time, with **Cancel**, and offers the folder when it is done.
- **No slicer program** is needed, looked for or started; you open the finished 3MF in the slicer you like.
- **A PDF assembly guide** with what to print, the steps and what to paint.
- **Before export**, Claude checks walls, overhangs, fits and stability with `check_all`. With `slice_check` it slices the model itself, with no slicer program installed, and simulates the print layer by layer for your printer: parts that would start in mid air, arms that hang free, bridges, walls thinner than the nozzle, what supports would cost, print time and filament. It also writes G-code for a look in any G-code viewer.

## Tools

32 tools (`mcp__plugin_freecad_freecad__<tool>` in Claude Code):

- **Build:** `make_part` (gears, springs, threads, hinges, boxes, wheels, stud plates, tile connectors…), `sculpt` (people, animals), `study_picture` (details of a reference picture, also in shadow), `image_to_3d`, `run_python`
- **Check:** `check_all`, `check_print`, `check_fit`, `check_design`, `check_surface`, `flex_test`, `compare_to_picture`, `slice_check` (built-in slicer: simulates the print and writes G-code)
- **Work with FreeCAD:** `status`, `get_tree`, `get_object`, `document`, `view`, `selection`, `export`, `print_export`, `import`, `run_headless` and more

The bundled skill holds tested FreeCAD 1.1 patterns and guides for printable, good-looking models; screws, nuts and fits follow ISO sizes (ISO 4017, 4032, 4762, 10642, 273, 286).

## Troubleshooting

`/freecad:status` checks everything and names the fix.

| Message | Fix |
| --- | --- |
| `NOT_RUNNING` | Start FreeCAD; panel missing → `/freecad:setup`, restart FreeCAD |
| `AUTH_FAILED` | `/freecad:setup`, restart FreeCAD |
| `VERSION_MISMATCH` | Restart FreeCAD; else update and `/freecad:setup` |
| `GUI_BUSY` / `TIMEOUT` | FreeCAD is busy; heavy work goes to `run_headless` |

Stuck or crashed? The **…** menu → **Create debug report** writes one file with everything needed (secrets removed).

## Security

Local only (Unix socket or TCP on 127.0.0.1) with a mutual token handshake; every call is in an audit log. `run_python` runs code with your rights by design, so Claude Code's permission prompts stay on. Treat FCStd files from strangers like code. Details: [docs/security.md](docs/security.md).

## Development

`make test` (unit tests), `make itest` (against a running FreeCAD), `make lint`, `make bench` (design benchmark in a separate FreeCAD). User numbers: the daily `Traffic` workflow keeps GitHub's clone and visitor counts on branch `stats` (needs the repository secret `TRAFFIC_TOKEN`); the plugin itself sends nothing. Layout and conventions: [CLAUDE.md](CLAUDE.md).

## License

MIT
