# Testing

What was tried, on what, and what came out, including what failed or wasn't reached. Raw logs, state files, screenshots and
recordings are kept outside the repository.

Setup: Steam PC game, RE-UE4SS FF7R 1.0.2 (`UE4SS.dll` SHA-256 `3f5e8d93…c0018f`), Dynamic difficulty. Saves: slot 13 (all
regions open), slot 17 (Grasslands, with some Fiend Intel done). An AI agent drove the game through our test harness.

## Offline

- `python -m pytest runtime/tests`: 62 Lua 5.4 cases for the selector, counters, state file, unlocks and the per-tick cost
  (for example, idle ticks do no lookups, table reads or story-flag reads, and the engine is checked at most once a second).
- `RuntimeArgumentTests.exe`, built with the DLL: the native argument reader, 18 valid combinations plus wrong and missing types.
- `python tools/bench_tick.py --load-workers 8`: the Lua step on the test fixtures, idle and with eight busy-loop
  processes on an 8-core machine (the benchmark itself at below-normal priority). 2026-12-08: median 0.021 ms idle and
  0.045 ms loaded, 99th percentile 0.23 and 0.38 ms, none over 100 ms. The loaded run's largest step, 47 ms, was the
  process waiting for a core.

Offline cases use fake game objects and fake time. They don't count as game results.

## In the game, 2026-12-08 (version 1.1.1, issue #5)

Epic 1.005, UE4SS 3.0.1 with our 1.005 fix, Dynamic difficulty, the test harness's mods loaded. Every launch loaded the
same Grasslands save from our save library into the autosave slot. One launch per build: 1.1.0 (`main.dll`
`9a55e491…`), a candidate without the kept property offsets and window thread (`919071b6…`), and 1.1.1 (`a70b1aba…`). The CPU load was three or eight
busy-loop processes at normal priority for the window. Stalls are the mod's own `slow_tick` lines (any tick over 100 ms);
frame rate and game-thread time came from the OBS monitor.

| Window (3 min unless noted) | 1.1.0 | 1.1.1 |
| --- | --- | --- |
| Standing in the field | 0 slow ticks, 29.8 fps | 0, 30 fps |
| Same, 3 cores busy | 1 (124 ms, 37 other events inside) | 0, 30 fps |
| 8 cores busy, the harness reading the game each second | 0 | 0, candidate build (the harness managed 33 reads, against 127 under 1.1.0) |
| Riding to a camp and fighting it, 3 cores busy (4 min) | 0, 27.4 fps | 0, 28.8 fps (candidate build) |
| Whole launch | 10 in 38 min, 110-219 ms, all in the player query with 19-337 other events inside, during route planning, actor scans and walking | 1 in 24 min: 162 ms at the save load (camp-table lookup 70 ms, writing 76 ms, no other events), under the loading screen |

Per-step cost from 1.1.1's `step_cost` line, field, 3 cores busy: 0.26 ms in all (player 0.13 ms, spawn poll 0.10 ms,
battle state 0.02 ms). Each dispatcher call averaged 0.29 ms, the largest 2.6 ms. The candidate before the last two
changes (the kept property offsets and window thread) spent 0.8-0.9 ms a step, 0.41-0.46 ms of it finding the player.

Camps: `Grassland_mob_02` (the game's Mandragora with two Ogre Orcs) came back as Enmidunk A, Enmidunk B and a Venorat
under 1.1.0, the candidate and 1.1.1. Each fight was won, logged `fight_observed`, and moved the camp on to the same next
roll. Settled battle frames showed Enmidunk A in 1.1.0 and the candidate, and a Shinra squad (Security Officer A) at
`Grassland_midgamob_01` under the candidate. 1.1.1's fight was confirmed from the enemies the harness saw and the log,
without a frame.

Not covered: the rate in the issue (688 slow ticks in 16 minutes on 2026-12-06) did not happen here, even under 1.1.0,
so the comparison is the shape of the stalls rather than that rate. Steam 1.005 was not run, because the change doesn't
depend on the build.

## In the game, 2026-11-05 (version 1.0.0 candidates)

### Camp changes

| What | Result |
| --- | --- |
| All seven region tables recognised by their fingerprint and prepared | Passed: `table_ready` for each region on load |
| Grasslands camp fights move their camp on | Passed: five fights, each committing its camp's counter, including a Mandragora with two Orcs, three Mus, and a Venorat with a Kalm Fang |
| Mixed slots and random counts | Passed: a camp of four Kalm Fangs, and Elfadunk ×2 with Levrikon ×2 at a camp that had different enemies before |
| Any size of enemy | Passed: size-0 Mandragoras and bigger enemies spawned and fought in camps built for other sizes. The owner judged a screenshot of a large mix fine |
| A respawn outside the Grasslands comes back different | Passed once: Gongaga's `Gongaga_tomako_mob_11` went from three Kimara Bugs to the predicted three Gagighandis |
| The same in a second region (Corel or Nibelheim), two fights each | **Not reached.** The harness couldn't route to camps there (no baked navmesh on that continent yet). Left to the owner's own playtest |
| A Game Over doesn't count | Passed: the counter didn't move, and the retry met the same enemies |
| Assignment camps themselves untouched | Passed: Intel 3 and 4 fought their own three Mi and three Mandrakes |

### Combat Assignment unlocks

| What | Result |
| --- | --- |
| Winning an assignment unlocks its fiend | Passed twice on slot 17: Mandrake (`Grassland_mob_08`, a Retry) and Mi (`Grassland_swampmob_03`), each logging `assignment_unlocked` |
| Assignments won before install unlock on load | Passed: with the state cleared, loading slot 17 unlocked exactly the four whose `stfWorldReport_Finish_*` flags the harness read as true (002, 009, 017, 024) and not the two read as false (014, 029) |
| Unlocks happen before camps are prepared | Passed: the unlock events share their timestamp with `selector_ready` |

### Frames

Measured with a diagnostic build that logs every mod tick over 50 ms and times each part of the Lua step.

| When | Our cost |
| --- | --- |
| Loading a save or fast travelling | Up to about 600 ms in total while the camp tables are prepared. Matched to timestamped OBS frames: all of it while the loading screen was still black |
| Walking 800 m across the Grasslands | No tick over 50 ms |
| Standing in the field, only this mod installed | No step over 15 ms in two minutes |
| With the test harness's own mods loaded | Occasional 40–114 ms in the call that asks for the player. Not seen without the harness, so players won't have it |

1.0.1, measured 2026-11-08 on slot 17 with the test harness loaded. Each run loaded the save, stood 2 minutes, fast travelled
to Thresher Waterwheel and stood 1 minute. Stalls are the OBS monitor's game-thread measurement over the load.

| Build | Load stalls | Our slow ticks |
| --- | --- | --- |
| Runtime off | 3.6 s, 12 over 100 ms, 1 over 250 ms | none |
| First 1.0.1 candidate | 4.8 s, 16 over 100 ms, 3 over 250 ms | Grasslands table 586 ms; Midgar 103 ms (31 ms lookup, 66 ms writing) |
| 1.0.1 | 3.6 s, 9 over 100 ms, 1 over 250 ms | No table preparation over 100 ms |

The other slow ticks, in every build, were inside the single call that asks for the player, with up to 2,400 of other
mods' game events run inside it (the harness's queued work). With the runtime off, the same work runs elsewhere: fast
travel showed no extra stalls with the mod on. Players without the harness don't have it.

### Install, remove, quit

| What | Result |
| --- | --- |
| Release DLL `65287f2f…` with only this mod enabled | Loaded the latest save, tables ready, quit cleanly in 4 s, no crash report |
| Mod switched off | Game loads into the field normally, nothing from the mod in the log, quit cleanly |
| The public loader download | The `UE4SS.dll` in RE-UE4SS FF7R 1.0.2 from Nexus is byte-identical to the tested one |
| A loader that isn't the tested one | Not run in the game. The DLL hashes `UE4SS.dll` before registering anything and stays off with an `inactive` line on a mismatch |
| Fatal error on quitting | Seen only with the harness's telemetry mods loaded, with or without this mod. Not seen with this mod alone |

### Earlier, by Codex (2026-11-04)

The first four-camp version passed clear-to-respawn in both directions, restart persistence and living-group streaming at camp
05, and found the transient Lua-state failure that led to the persistent dispatcher. Those notes are in
[the research folder](../research/README.md).

## Owner playtest, 2026-11-06

The owner reports also playtesting the mod in Corel. This is additional human playtesting, separate from the
agent-run results above. Individual camps, fight counts and respawn outcomes were not recorded in that report;
it does not mark the earlier two-fight agent test as completed.

### Squads (in progress, 2026-11-08)

Live on slot 13 (chapter select, Chapter 12) and slot 17, with a test config that made every camp in a squad region a
squad. Nothing was saved.

| What | Result |
| --- | --- |
| Save gates | `squad_gates` read Chapter 12 and chapter select released on slot 13 |
| Grasslands (experiment build) | Security Officer, Slug-Ray and Bandit squads spawned, looked like the field enemies, fought and counted; an in-game reload restored and re-prepared without a crash |
| Junon | J-Unit Sweeper squads (one per squad) fought and counted twice; Junon Elite Security Officers spawned (chapter-select gate). The game spawned the Sweeper as its Junon variant |
| Corel desert | Bandits and Thugs spawned, but only two enemy types of the eight in the pool |
| Corel southern coast | Its squad camps spawned nothing, after the desert's two types |
| Nibelheim | Security Officer squads spawned |

The limit: a region spawns at most two squad enemy types it doesn't already load for itself. Slots naming a third type
spawn nothing (no crash, no fault). Shown by the desert: four types requested, two spawned (other members of the same
camps missing); a different two on another run; one type requested, it spawned everywhere. The empty southern coast in
that run was mostly where we stood: from Clamshell Beach, below the cliff, its camps hadn't spawned yet.

So squads now share a two-type budget among the units loaded at once (a region, or a Corel half). Measured the same
evening on the 2026-11-05 Proof of Concept backup (chapter select) in test slot 10, every camp a squad, nothing saved:

| Unit | Types drawn | Result |
| --- | --- | --- |
| Corel desert | Bandit (Scimitar) | All 14 camps in range full |
| Corel southern coast | Slug-Ray | All 8 camps full, seen from the clifftop |
| Junon (alone) | Junon Elite Security Officer, Type G Slug-Ray | Both types in 13 camps, some camps holding both |
| Nibelheim (alone) | Security Officer, Flametrooper | Security Officers in the three camps in range; no Flametrooper seen (its camps were further out) |

Leaving each region released its budget (`level_left` restored every camp). No faults; every slow tick was inside the
call that asks for the player, with the test harness loaded.

#### Why some camps came out short (investigated 2026-11-08)

Each run forced a pair of squad types into one region, then compared every camp in range with what the seed says it
should hold (by `scan_actor_inventory`, whose actor names read `<template>_NNN@<camp>`).

| Test | Result |
| --- | --- |
| Gongaga's pair (Spiked Bat Bandit, Thug C) in Junon, Hunting Grounds | All 12 camps exactly right, mixed camps included |
| Same pair in Gongaga from South Gate, twice | Bandits only; every Thug missing |
| Same pair in Gongaga from the airstrip side | Thugs only; every Bandit missing |
| Two small enemies (11 MB and 5 MB of assets) in Gongaga | One spawned, the other missing |
| Three types in Junon | Two spawned, the third missing |
| Two types in Midgar outskirts, with two Bandit types in the Grasslands at once | All exactly right |

So each region spawns a fixed number of squad types it doesn't load itself: the first ones its camps ask for, for the
whole visit, whatever their size. Junon, Corel, Midgar outskirts and the Grasslands take two; Gongaga, Cosmo Canyon and
Nibelheim one. Ruled out: timing (later camps still miss), asset size, and the size of the region's own enemy table.
The game's own cause isn't known; its `CharaPop` settings (a 128-character cap and a character memory pool) don't
explain a one-or-two count. The mod uses these measured numbers per region (`squads.type_budget`). At the owner's
request Gongaga and Cosmo Canyon have no squads.
