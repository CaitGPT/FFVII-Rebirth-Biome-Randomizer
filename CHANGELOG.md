# Changelog

## 1.1.2 (2026-12-09)

- Fixed: a Grasslands or Corel desert bandit squad could include the bandit who rides the Devil Ride. The game seats
  him on the bike, so on his own he stood half sunk in the ground, with his health bar off to one side, and fights with
  him dragged on. Squads now use the same bandit on foot (the spiked-bat one) and never the rider.
- Only the squad list changed. The DLL is 1.1.1's, so `UE4SS.log` still names it 1.1.1.

## 1.1.1 (2026-12-08)

- No more long frame stalls in the field ([#5](https://github.com/CaitGPT/FFVII-Rebirth-Biome-Randomizer/issues/5)).
  In 1.1.0 each game query in the mod's tick was a game function call, and the loader runs every other mod's queued
  game-thread work inside each such call. That queued work showed up as 100 ms-3 s "pawn" ticks. The tick now reads
  the game's objects directly and makes no game function calls, so other mods' queued work no longer runs inside it.
- The tick runs only when a step is due (about 4 times a second in the field, 2 in battle, 1 at the title), down from
  every 100 ms. It checks the game's interfaces and the world once a second instead of on every step.
- The player is found through property offsets kept from the first lookup, not by name on every step. The game
  window's thread is kept for a second instead of being searched for on every query.
- Measured on Epic 1.005 in the Grasslands (one launch each, same save, 3-minute windows, the test harness loaded):

  | | 1.1.0 | 1.1.1 |
  | --- | --- | --- |
  | Ticks over 100 ms in the launch | 10 in 38 min (110-219 ms, 19-337 other events inside) | 1 in 24 min: 162 ms at the save load, under the loading screen, preparing a camp table |
  | Field, idle and with 3 busy CPU cores | 0 and 1 (124 ms) | 0 and 0 |
  | Time in each tick call, field (average, largest) | 0.37-0.71 ms, up to 210 ms | 0.29 ms, up to 2.6 ms |

  Offline, the Lua step itself takes 0.02 ms on an idle machine and 0.05 ms with every core busy
  (`tools/bench_tick.py`). The long ticks were other work run inside the mod's game calls, made longer when the CPU was
  busy. We did not reproduce the issue's rate (688 slow ticks in 16 minutes) on this machine, even with 1.1.0.
- Camps still change as before: Grassland_mob_02 came back as Enmidunk A and B with a Venorat in both builds, and the
  fight moved it on.
- Two test switches for crash investigation, off unless their file exists: `verify-native.txt` (`on`) compares each
  direct read with the game call once and logs both, and `spawn-fill.txt` (`off`) leaves every camp to the game.

## 1.1.0 (2026-11-08)

- Shinra and bandit squads: about one roll in five, a camp in Midgar's outskirts, the Grasslands, Junon, Corel or
  Nibelheim comes back as a squad of that region's humans or machines. Per-region lists from the owner's plan, Corel
  split into desert and southern coast, chapter-select extras, at most one J-Unit Sweeper. No squads in Gongaga or
  Cosmo Canyon.
- Squad enemies use the game's always-loaded simulator templates, which point at the ordinary field enemies, from a
  reviewed list only.
- Each region uses its measured number of squad types per visit (one or two), drawn again each visit.

- Shorter stalls when camps load: only the tables of the camps that arrived are prepared, one table per tick, and a
  table found once is kept for the session rather than looked up again. Table rows are written with a guarded store
  instead of `WriteProcessMemory`, which flushed the instruction cache on every write. Before, every arrival looked up
  all seven tables by path: 350-590 ms ticks at loads. Measured on slot 17 (load, idle, one fast travel): no table
  preparation over 100 ms, and the load's game-thread stalls matched a run with the mod off (3.6 s both).
- Save records of won assignments are read once per load instead of at each camp arrival.
- Any tick over 100 ms is logged at once (at most one line a second) with how many game events ran inside it, and the
  Lua logs a `slow_step` event naming which part took the time. Other mods' queued game-thread work can run inside this
  mod's game calls, so those parts can include time that isn't ours. Before, only the five-minute maximum was logged.
- The SHA-256 provider is opened once instead of for every hash.

## 1.0.0

- 210 open-world camps in seven regions change composition each time they've been fought.
- Each slot picks its own enemy from the region's camp enemies, of any size. The total is random between the region's
  smallest and largest camp. A new roll never repeats the one before.
- Any fight against a camp moves it on, unless it ends in a Game Over.
- Won Combat Assignments add their fiend to the region's pool, read from the save (so ones won before installing count) and
  from the fight.
- Empty spawn-size lists are filled from the nearest size, so bigger or smaller enemies have somewhere to stand.
- Story, quest, assignment, boss, hunt and interior encounters are excluded by a census of every table that names a camp.
- No data package: tables are changed in memory, after a fingerprint check, and read back.
- The DLL checks the loader's hash and stays off on an untested UE4SS build.
- Fixed: frame stalls from repeated object lookups (60–88 ms a tick, now under 1 ms idle), a stall when arriving in a region
  (one batched check per table), and a crash on quitting from this mod's own callback.

## 0.1.0-dev (2026-11-04, Codex)

- Four Grasslands camps, Kalm Fang or Mu with two Orcs, chosen at build time in a packed data table. Superseded by the
  runtime design; kept in [research](research/README.md).
