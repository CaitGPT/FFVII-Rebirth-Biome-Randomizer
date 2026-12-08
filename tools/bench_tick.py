"""Time the runtime's Lua step offline, on an idle machine and under a fixed synthetic CPU load.

    python tools/bench_tick.py [--seconds 20] [--load-workers 3] [--json out.json]

The step runs against the offline fixtures (runtime/tests/test_automatic.py): the native queries are stubs, so this
measures the mod's own Lua work per step (choosing, bookkeeping, the spawn-poll decode), not the game's. Each arm runs
the same sequence of field steps with a battle every 40 steps. The load arm starts `--load-workers` busy-loop processes
at normal priority (the issue's case was a text search on a full core plus two analysis jobs) and stops them afterwards.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import pathlib
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'runtime' / 'tests'))


def burn(stop):
    while not stop.is_set():
        for _ in range(100000):
            pass


def runtime():
    import test_automatic as fixture  # the same fixtures the offline tests use
    from lupa.lua54 import LuaRuntime
    import hashlib
    lua = LuaRuntime()
    lua.globals().python_hash = lambda value: hashlib.sha256(value.encode()).hexdigest()
    lua.execute('BiomeRandomizerSHA256=function(s) return python_hash(s) end')
    root = fixture.ROOT
    for module in ('biome_json', 'lifecycle', 'state_store', 'squads'):
        lua.globals().source = (root / (module + '.lua')).read_text(encoding='utf-8')
        value = lua.execute('return assert(load(source))()')
        lua.globals().package.loaded[module] = value
        if module == 'biome_json':
            lua.globals().json = value
    lua.execute('package.loaded.world_pools=' + fixture.POOLS)
    lua.globals().source = (root / 'automatic.lua').read_text(encoding='utf-8')
    lua.globals().Automatic = lua.execute('return assert(load(source))()')
    lua.execute(fixture.NATIVE_STUBS + fixture.SETUP)
    lua.globals().now_ms = lambda: time.perf_counter() * 1000.0
    lua.execute('''
        local t=200000;os.clock=function() return t end
        local fights=0
        function bench_steps(n)
            local times={}
            for i=1,n do
                t=t+0.25
                if i%40==0 then fights=fights+1;roster={enemy('mobgrasa_Mu_00'..(fights%3)..'@Grassland_mob_05')};battle_active=true end
                if i%40==2 then battle_active=false end
                local a=now_ms();auto:step();times[i]=now_ms()-a
            end
            assert(not auto.fault,auto.fault)
            return times
        end''')
    return lua


def arm(seconds):
    lua = runtime()
    lua.globals().bench_steps(200)  # warm up
    samples = []
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        times = lua.globals().bench_steps(200)
        samples.extend(times[i] for i in range(1, 201))
    samples.sort()
    pick = lambda q: samples[min(len(samples) - 1, int(q * len(samples)))]
    return {'steps': len(samples), 'median_ms': round(statistics.median(samples), 4), 'p90_ms': round(pick(0.9), 4),
            'p99_ms': round(pick(0.99), 4), 'max_ms': round(samples[-1], 3),
            'over_8ms': sum(1 for s in samples if s > 8), 'over_100ms': sum(1 for s in samples if s > 100)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=float, default=20)
    parser.add_argument('--load-workers', type=int, default=3)
    parser.add_argument('--json')
    args = parser.parse_args()
    result = {'cpus': multiprocessing.cpu_count(), 'load_workers': args.load_workers, 'seconds': args.seconds}
    result['idle'] = arm(args.seconds)
    stop = multiprocessing.Event()
    workers = [multiprocessing.Process(target=burn, args=(stop,)) for _ in range(args.load_workers)]
    for worker in workers:
        worker.start()
    try:
        time.sleep(1)
        result['load'] = arm(args.seconds)
    finally:
        stop.set()
        for worker in workers:
            worker.join(10)
            if worker.is_alive():
                worker.terminate()
    text = json.dumps(result, indent=2)
    print(text)
    if args.json:
        pathlib.Path(args.json).write_text(text + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
