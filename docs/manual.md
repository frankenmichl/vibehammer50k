# Vibehammer 50.000 – the manual

Vibehammer keeps track of your Warhammer 40,000 collection, builds army lists
with an AI of your choice (or with you, by hand), checks every list against the
rules, and helps you get the list into the official GW app. It runs on your own
computer or server and works well on an iPad.

How to install and run it is in the [README](../README.md). This manual is about
using it.

- [Overview](#overview)
- [Your collection](#your-collection)
- [Armies of other games](#armies-of-other-games)
- [The hobby notebook](#the-hobby-notebook)
- [Lists](#lists)
- [Editing a list](#editing-a-list)
- [Building a list with AI](#building-a-list-with-ai)
- [Entering a list in the GW app](#entering-a-list-in-the-gw-app)
- [Settings and your data](#settings-and-your-data)
- [Tips for the iPad](#tips-for-the-ipad)

> The pictures show a demo collection. Datasheet profiles are hidden in them,
> since rules texts belong to Games Workshop; in the app you see them in full.

## Overview

![All armies at a glance](images/overview.png)

The app opens on all your armies at once: how much is battle ready, how big
your **Pile of Opportunity** ✨ is (built or still on the sprue: projects for
years to come), which units are in your core ★, your saved lists and the first
line of each army's colour scheme. The army you worked on last comes first.

Each card takes you straight to that army's **📦 Collection**, its **📜 Lists**,
or to **🤖 Build** a new list. (🏠 in the tab bar brings you back here.)

## Your collection

![The inventory](images/inventory.png)

Pick an army at the top. Every datasheet of the army is listed in the GW app's
order (characters, battleline, dedicated transports, fortifications, other
datasheets), alphabetically within each section. **Owned Only** hides what
you don't have.

For every unit, count your models in three stages: **battle ready** (painted),
**built**, and **on the sprue**. The **+** buttons move models along: one more
battle ready takes one from built (or from the sprue), one more built takes one
from the sprue. The bars and the ring at the top follow along.

On each unit:

- **★ Core** – units you want in your lists. The AI builder includes starred
  units whenever it can, and the list summary tells you how many it used.
- **🚫 Ban** – units the AI should never use (you can still add them yourself
  in the list editor).
- **Loadouts & notes** – how your models are built: glued weapons, or
  magnetized. When the AI builds from built or battle-ready models only, it
  respects what is actually glued on.

**+ New army** adds your own army on any base: a successor chapter on Blood
Angels, or a second Necron dynasty with its own collection, notebook and lists.
**Move to…** moves a collection between armies, e.g. Space Marines that turned
out to be Raven Guard.

## Armies of other games

> **Preview.** Support for other games works, but it is new: the pack format
> and the list checks may still change. Export the packs you make now and then,
> and tell us on GitHub what your game needs.

Collecting for more than 40k? Switch on **⚙️ Settings → 🎲 Other games**. A
**🎲 Games** tab appears, and **+ New army** offers **Another game**.

The app has no rules data for other games (and doesn't ship any), so a game
comes as a **game pack**: its factions and their units, each with a section
(*HQ*, *Troops*… they become the headings), squad sizes and points. That is
everything collection and list building need, and nothing more: no
datasheets, profiles or rules texts.

![The game pack editor](images/game-pack-editor.png)

In **🎲 Games**, start a pack with **+ New game**, add factions and units, and
**💾 Save**. **⬇ Export** gives you a file to share; **⬆ Import a pack…** reads
one that a friend made. Importing keeps only the known fields, so nothing else
travels along in a pack.

![A Horus Heresy army](images/other-game.png)

A unit can also have **⚙️ Wargear & limits**: options with points and a
limit (*at most 1 per 5 models*, or *at most 2*), and how many of it a list may
hold. **Organisation charts** say how many units of each section a list needs
and allows (*HQ 1–2, Troops 2–6*).

Then make an army of that game in the inventory (**+ New army → Another game**,
pick the game and faction). Its units come from the pack; **+ Add unit** and
**✏️** add or change units right there, and they go into the pack for every army
of that faction. Counting, the Pile of Opportunity, ★ core units, the notebook,
the overview and backups work just as for 40k.

![A list for a Horus Heresy army](images/game-list.png)

**📜 Lists → New list** builds lists for such an army: pick an organisation
chart and a points limit, add units, set squad sizes and wargear, choose a
Warlord among the characters. Every change is checked: points, squad sizes,
wargear limits, copies, and the chart's slots. Save it, open it again later,
or **📋 Copy list** as text.

![The list editor for other games](images/game-list-editor.png)

The AI builder is for 40k only, for now: it needs the rules data the app has
for 40k.

## The hobby notebook

![The hobby notebook](images/notebook.png)

Every army has a notebook (📓 above the unit list), for when you come back to an
army after a year and wonder how you painted it: colour scheme, basing, lore and
names, notes. It understands a little Markdown (`**bold**`, `- lists`,
`- [ ] to-dos`), and colour codes like `#2fd3b4` get a swatch.

**🤖 Rules for the AI** is special: whatever you write there is given to the AI
every time it builds a list for this army, above the meta advice. "Always take
the Nightbringer", "no Flayed Ones", "I play on a small table": your rules win.

## Lists

![Saved lists](images/saved-lists.png)

**📜 Lists** keeps every list you made, per army: the newest 50 of each, plus
any you **★ Keep** forever. **📝 New list** starts an empty list in the editor;
**✨ Build one with AI** opens the AI builder.

![A list](images/list.png)

A list shows the army setup (detachments, points, Force Disposition), a short
summary (how many of your core units are in, how many proven meta picks), the
game plan, and the units in the GW app's order, each with its wargear and
badges: ★ CORE, PAINTED, or what you still have to build or buy. At the bottom,
a hobby and shopping checklist says what's missing for this list.

- **📋 Copy List** – the list as plain text, e.g. for a message to your
  opponent.
- **📱 For the GW app** – see [below](#entering-a-list-in-the-gw-app).
- **✏️ Edit** – change it (the original stays).
- **🧠 Explain** – the AI explains why the list works, unit by unit. It doesn't
  know every rule's exact wording, so take it as advice.

## Editing a list

![The list editor](images/editor.png)

The editor changes any list, or builds one from scratch without an AI. Every
change is checked right away: the status at the top shows the points and
whether the list is legal, and lists any problems.

Per unit you can change the squad size (in points steps: 6 to 10 Immortals cost
the same, so **+** goes from 5 straight to 10), the Warlord, an enhancement,
and whom a leader leads.

![Wargear in the editor](images/editor-wargear.png)

**Wargear** follows the datasheet: a stepper for each real choice, within what
the unit's size allows (here at most 2 Plasmacytes on 6 Skorpekh Destroyers),
and a switch where the whole unit takes the same weapon (all Immortals take
gauss blasters, or all take tesla carbines). Choose what you care about; the
rest of the unit keeps its standard weapons. **↺ standard** goes back to the
datasheet's default.

![Adding a unit](images/unit-picker.png)

**＋ Add unit** opens a searchable list of the army's datasheets, in the GW
app's order, with your collection counts. **Only owned** narrows it to what you
have.

**💾 Save as new list** keeps the edited list next to the original.

## Building a list with AI

![The AI list builder](images/builder.png)

The builder asks an AI for a list and then checks it: points, squad sizes,
detachments, enhancements, leaders, Warlord, copies of a datasheet, wargear and
your collection. What the AI gets wrong, the app repairs where it can (moving
a leader, dropping a copy too many), or sends back with exact feedback. When a
list ends up a few hundred points short, the app tops it up with units that
tournament players actually take.

Bring your own AI: a local model through Ollama (free, needs a strong graphics
card), Claude, or any OpenAI-compatible service. Choose it once in **⚙️ Settings
→ 🤖 AI model**; each device remembers its own. The builder shows which AI is in
use, and **Change** takes you there, e.g. to switch to Claude while the computer
with Ollama sleeps.

For Ollama, Settings lists the models installed on that machine, with their
size (e.g. *qwen3.6:35b · 35.5B · 22.6 GB*): a model has to fit into the graphics
card's memory to be fast. Which models work well, and how to give a model more
room to read big armies, is in the README under *Choosing a local model* and
*Context size*; whoever runs the server sets that up once.

Then choose:

1. **Your army**, and whether to follow your 🤖 rules from the notebook.
2. **Use models that are…** – only battle ready, built and battle ready,
   everything you own, or the best list regardless of your collection (with a
   shopping list).
3. **Army setup** – battle size, detachments (or let the AI choose) and Force
   Disposition.
4. **Opponent** – their faction, and optionally their list.

![Reading the opponent's list](images/opponent-list.png)

Paste your opponent's list as they sent it, from the GW app (English or German),
New Recruit, ListForge and others. The app reads it, sets their faction and puts
a summary into the notes, so the AI builds against what you'll actually face.
If a list can't be read, the text still goes to the AI as it is.

**✨ Generate Optimal List** shows its progress while the AI writes. With a
local model, a 2000-point list takes one to three minutes. The result is a
strong starting list, not the last word: adjust it in the editor.

The **Meta briefing** at the bottom is what the AI is told about proven
detachments and units for your army. You can edit it.

Space Marine chapters (Blood Angels, Space Wolves…) don't have tournament
statistics of their own yet, so they get the general Space Marine briefing, and
the editor says so. The AI is then asked to include some units of your chapter.
Saving the briefing makes one for your chapter; once it names the chapter's own
units (e.g. *Sanguinary Guard with a Sanguinary Priest* in the synergies), the AI
relies on it instead. A good chapter briefing is worth sharing: ⚙️ Settings →
📊 Meta briefing → ⬇ Export.

## Entering a list in the GW app

The official Warhammer 40,000 app can't import lists, so **📱 For the GW app**
lays the list out exactly the way the app does, for typing it in by hand.

![The GW app checklist](images/gw-checklist.png)

The army setup comes first, then attached units (leader, then the unit it
joins), characters, battleline and the rest, each with its models and wargear,
in the same order and wording as the app (English or German). Tick each line
once it's in the app; the ticks are remembered, so you can switch between the
two apps on your iPad without losing your place. **📋 Copy as text** gives the
same in the app's own export format.

## Settings and your data

![Backups and rules data](images/data.png)

Everything you enter stays on your machine. Under **⚙️ Settings**, besides the
AI model and the switch for other games:

- **Backups** – download everything (collection, notebooks, lists, your meta
  edits) as one file, and restore it later or on another machine. The app also
  keeps the state from before the first change of each day (the last 30 days),
  and one from before every restore or move, so a slip can be undone.
- **Meta briefing** – where the AI builder's tournament statistics come from and
  how old they are; a warning shows when they were collected before the latest
  balance update. A newer briefing (a `.vhmeta.json` file someone shared) is
  imported here, and the current one exported.
- **Rules data** – which version of the rules data you have, and whether a newer
  one is out (new points, detachments). Updating is one command on the server.
- **Import problems** – lists from other apps that weren't fully understood
  (a new language, a renamed detachment) are logged here, with a button for a
  pre-filled report on GitHub.

API keys for Claude or other AI services are never part of a backup: they only
live in the server's settings.

## Tips for the iPad

![On a phone](images/phone-list.png)

- In Safari, **Share → Add to Home Screen** gives you an app icon and a full
  screen.
- Everything works by touch; there is nothing you can only reach by hovering.
- Portrait and landscape both work, on phones too.
