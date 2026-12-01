#pragma once
#include <LuaMadeSimple/LuaMadeSimple.hpp>
#include <Unreal/UObject.hpp>
#include <Unreal/NameTypes.hpp>
#include <Unreal/Common.hpp>
#include <DynamicOutput/Output.hpp>
#include <Windows.h>
#include <atomic>
#include <chrono>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <string_view>

// Exported by the tested c0a8d4c loader; absent from the older template header.
namespace RC::Unreal {
class UFunction;
namespace Hook {
using ProcessEventCallback=std::function<void(UObject*,UFunction*,void*)>;
RC_UE_API auto RegisterProcessEventPreCallback(ProcessEventCallback) -> void;
}
}

// No async Lua, transient coroutines, or cross-thread Lua hooks. The loader
// starts main.lua on its update thread, then hands its idle persistent state
// to synchronous, verified-window-thread callbacks. Modelled on the parent's
// proven persistent telemetry sampler, without its telemetry or game input.
class PersistentDispatch {
    using Clock=std::chrono::steady_clock;
    struct State {
        std::recursive_mutex mutex;
        RC::LuaMadeSimple::Lua* current{};
        RC::LuaMadeSimple::Lua* pending{};
        // Read on every ProcessEvent of every thread without the lock, so other threads leave at once.
        std::atomic<DWORD> thread{};
        // When the next tick is due (steady clock count); 0 = now. Written by the game thread and by activate().
        std::atomic<long long> next_at{};
        bool alive{true},dispatching{},fault{};
        unsigned long long calls{};
        double max_ms{};
        double total_ms{};
        // Game events the engine processed while our tick was running. Other mods' queued game-thread
        // work runs inside those, so a slow tick with many of them may not be this mod's own cost.
        unsigned long long nested{};
        Clock::time_point slow_logged{};
        unsigned long long slow_unlogged{};
#ifdef BIOME_DIAG
        // Diagnostic builds only: gaps between ProcessEvent calls on the game
        // thread approximate frame stalls, with the selector on or off.
        Clock::time_point last_event{};
        unsigned long long gaps50{},gaps100{},gaps250{},over5{},over16{};
        double max_gap{};
#endif
        Clock::time_point refresh{};
        RC::Unreal::FName begin,end;
        // Which game event our tick runs inside. "any" (the released behaviour) uses the first event
        // after the period, wherever the game is; "tick" waits for a per-frame Blueprint event (an actor's
        // ReceiveTick or the camera's BlueprintModifyCamera), where the game's own Blueprint logic runs.
        // A game with neither (a bare Steam 1.005 has no Blueprint ReceiveTick) would never tick, so after
        // fallback_after of a due tick with no such event, the next event of any kind runs it.
        // Chosen by dispatch-host.txt in the mod folder.
        RC::Unreal::FName tick,camera;
        bool tick_only{};
        Clock::time_point due_since{};
        unsigned long long fallbacks{};
        bool fallback_logged{},fallback_active{};
        bool exiting{};
        // The installed SDK spells FName as class; the historical headers
        // spell it struct, changing this getter's mangled return type.
        using NameGetter=const RC::Unreal::FName& (*)(const RC::Unreal::UObject*);
        NameGetter name{};
        DWORD (*window_thread)(){};
    };
    static constexpr auto fallback_after=std::chrono::seconds(3);
    std::shared_ptr<State> state=std::make_shared<State>();
    static void log(std::string message) noexcept {
        if(message.size()>1024) message.resize(1024);
        message="[BiomeRandomizerRuntime] "+message+"\n";
        printf_s("%s",message.c_str());
        try {
            const std::wstring wide(message.begin(),message.end());
            RC::Output::send(std::wstring_view(wide));
        } catch(...) {} // logging cannot reopen a failed callback
    }
    static std::string ascii(std::wstring_view value) {
        std::string out;out.reserve(value.size());
        for(auto c:value){if(c>127) return {};out.push_back(static_cast<char>(c));}
        return out;
    }
    static void dispatch(const std::shared_ptr<State>& shared,RC::Unreal::UObject* actor,
                         RC::Unreal::UFunction* function,void* parameters) {
#ifdef BIOME_DIAG
        if(shared->thread.load() && GetCurrentThreadId()==shared->thread.load()) {
            const auto at=Clock::now();
            if(shared->last_event!=Clock::time_point{}) {
                const auto gap=std::chrono::duration<double,std::milli>(at-shared->last_event).count();
                if(gap>shared->max_gap) shared->max_gap=gap;
                if(gap>50) ++shared->gaps50;
                if(gap>100) ++shared->gaps100;
                if(gap>250) ++shared->gaps250;
            }
            shared->last_event=at;
        }
#endif
        // Cheapest checks first: only the game thread goes past here, and only it touches dispatching,
        // nested, exiting and the fallback fields, so they need no lock.
        const DWORD game=shared->thread.load(std::memory_order_relaxed);
        if(!game || GetCurrentThreadId()!=game) return;
        if(shared->dispatching) {++shared->nested;return;}
        if(shared->exiting) return;
        const auto called=shared->name(reinterpret_cast<RC::Unreal::UObject*>(function));
        // The engine ends every actor with reason Quit when the game shuts down. Calling into the
        // game after that crashes it, so this latch stops all our work for good.
        if(called==shared->end && parameters) {
            unsigned char reason{};SIZE_T copied{};
            if(ReadProcessMemory(GetCurrentProcess(),parameters,&reason,1,&copied) && copied==1 && reason==4) {
                shared->exiting=true;return;
            }
        }
        const auto now=Clock::now();
        if(now.time_since_epoch().count()<shared->next_at.load(std::memory_order_relaxed)) return;
        if(shared->tick_only) {
            const bool host=called==shared->tick || called==shared->camera;
            if(host) shared->fallback_active=false;
            else {
                // Latched: once 3 s pass with no per-frame event (a loading screen, a menu, a bare Steam install),
                // every due tick runs in the next event, every 100 ms as released, until one shows up again. So
                // camp tables are still prepared under a loading screen.
                if(!shared->fallback_active) {
                    if(shared->due_since==Clock::time_point{}) {shared->due_since=now;return;}
                    if(now-shared->due_since<fallback_after) return;
                    shared->fallback_active=true;
                    if(!shared->fallback_logged) {
                        shared->fallback_logged=true;
                        log("no ReceiveTick or BlueprintModifyCamera for 3 s; ticking in any event until one returns (logged once)");
                    }
                }
                ++shared->fallbacks;
            }
        }
        shared->due_since={};
        std::unique_lock guard(shared->mutex,std::try_to_lock);
        if(!guard || !shared->alive || shared->fault || !shared->current) return;
        // Names only (copied now): the host object may not survive the tick, so nothing else of it is read later.
        const RC::Unreal::FName host_function=called;
        const RC::Unreal::FName host_object=shared->name(actor);
        auto* lua=shared->current;
        const int top=lua->get_stack_size();
        shared->dispatching=true;
        try {
            {
                const auto started=Clock::now();
                shared->nested=0;
                lua->call_function("BiomeRandomizerTick",0,0);
                const auto elapsed=std::chrono::duration<double,std::milli>(Clock::now()-started).count();
                // Every build: a tick over 100 ms is logged at once (at most one line a second), so a report
                // shows when it happened. The Lua side logs which part of the tick took the time.
                if(elapsed>100) {
                    const auto at=Clock::now();
                    if(at-shared->slow_logged>=std::chrono::seconds(1)) {
                        log("slow_tick ms="+std::to_string(elapsed)+" nested_events="+std::to_string(shared->nested)+
                            " unlogged_since_last="+std::to_string(shared->slow_unlogged)+
                            " host="+ascii(host_function.ToString())+" on="+ascii(host_object.ToString()));
                        shared->slow_logged=at;shared->slow_unlogged=0;
                    } else ++shared->slow_unlogged;
                }
                if(elapsed>shared->max_ms) shared->max_ms=elapsed;
                shared->total_ms+=elapsed;
                ++shared->calls;
#ifdef BIOME_DIAG
                if(elapsed>5) ++shared->over5;
                if(elapsed>16) ++shared->over16;
                // At once, so the log's own timestamp and the events just above it say when and why.
                if(elapsed>50) log("diag slow_tick_ms="+std::to_string(elapsed));
                if(shared->calls%100==0) {
                    log("diag ticks="+std::to_string(shared->calls)+" tick_avg_ms="+std::to_string(shared->total_ms/100)+
                        " tick_max_ms="+std::to_string(shared->max_ms)+" ticks_over5="+std::to_string(shared->over5)+
                        " ticks_over16="+std::to_string(shared->over16)+" gaps50="+std::to_string(shared->gaps50)+
                        " gaps100="+std::to_string(shared->gaps100)+" gaps250="+std::to_string(shared->gaps250)+
                        " max_gap_ms="+std::to_string(shared->max_gap));
                    shared->total_ms=0;shared->max_ms=0;shared->over5=shared->over16=shared->gaps50=shared->gaps100=shared->gaps250=0;shared->max_gap=0;
                }
#else
                // One line every five minutes, so a bug report shows the cost.
                if(shared->calls==1 || shared->calls%3000==0) {
                    const auto window=shared->calls==1?1ull:3000ull;
                    log("persistent calls="+std::to_string(shared->calls)+" avg_ms="+std::to_string(shared->total_ms/window)+
                        " max_ms="+std::to_string(shared->max_ms)+(shared->tick_only?" host_fallbacks="+std::to_string(shared->fallbacks):""));
                    shared->total_ms=0;shared->max_ms=0;
                }
#endif
                shared->next_at.store((Clock::now()+std::chrono::milliseconds(100)).time_since_epoch().count(),std::memory_order_relaxed);
            }
        } catch(const std::exception& error) {
            shared->fault=true;
            log(std::string("persistent callback stopped: ")+error.what());
        }
        while(lua->get_stack_size()>top) lua->discard_value(-1);
        if(lua->get_stack_size()<top){shared->fault=true;log("persistent stack imbalance; stopped");}
        shared->dispatching=false;
    }
public:
    // spawn-fill.txt beside dlls\ containing "off": a test switch that leaves every camp to the game (read once).
    static bool spawn_fill_off() noexcept {
        static const bool off=mod_file(L"spawn-fill.txt")=="off";
        return off;
    }
    // dispatch-host.txt beside dlls\: "tick" or "any". Missing or unreadable means "any".
    static std::string host_mode() noexcept {
        const auto value=mod_file(L"dispatch-host.txt");
        return value=="tick" || value=="any" ? value : std::string{};
    }
    static std::string mod_file(const wchar_t* name) noexcept {
        try {
            HMODULE self{};
            if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                                   reinterpret_cast<LPCWSTR>(&PersistentDispatch::mod_file),&self)) return {};
            wchar_t path[MAX_PATH*2]{};
            const auto length=GetModuleFileNameW(self,path,MAX_PATH*2);
            if(!length || length>=MAX_PATH*2) return {};
            std::wstring file(path,length);
            for(int up=0;up<2;++up) {const auto slash=file.find_last_of(L"\\/");if(slash==std::wstring::npos) return {};file.resize(slash);}
            file+=L"\\";file+=name;
            const auto handle=CreateFileW(file.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
            if(handle==INVALID_HANDLE_VALUE) return {};
            char buffer[16]{};DWORD read{};
            const bool ok=ReadFile(handle,buffer,sizeof(buffer)-1,&read,nullptr);
            CloseHandle(handle);
            if(!ok) return {};
            std::string value(buffer,read);
            while(!value.empty() && (value.back()=='\n' || value.back()=='\r' || value.back()==' ')) value.pop_back();
            return value;
        } catch(...) {return {};}
    }
public:
    explicit PersistentDispatch(DWORD (*thread)()){state->window_thread=thread;}
    void install() {
        state->name=reinterpret_cast<State::NameGetter>(GetProcAddress(GetModuleHandleW(L"UE4SS.dll"),
            "?GetNamePrivate@UObjectBase@Unreal@RC@@QEBAAEBVFName@23@XZ"));
        if(!state->name){state->fault=true;log("pinned name getter unavailable; stopped");return;}
        state->begin=RC::Unreal::FName(L"ReceiveBeginPlay",RC::Unreal::FNAME_Find);
        state->end=RC::Unreal::FName(L"ReceiveEndPlay",RC::Unreal::FNAME_Find);
        state->tick=RC::Unreal::FName(L"ReceiveTick",RC::Unreal::FNAME_Find);
        state->camera=RC::Unreal::FName(L"BlueprintModifyCamera",RC::Unreal::FNAME_Find);
        const auto mode=host_mode();
        state->tick_only=mode=="tick" && (state->tick.GetComparisonIndex()!=0 || state->camera.GetComparisonIndex()!=0);
        log("dispatch host="+std::string(state->tick_only?"tick":"any")+" (requested "+(mode.empty()?"default":mode)+
            ") spawn_fill="+(spawn_fill_off()?"off":"on"));
        auto shared=state;
        RC::Unreal::Hook::RegisterProcessEventPreCallback([shared](auto* a,auto* f,void* p){dispatch(shared,a,f,p);});
    }
    void prepare(RC::LuaMadeSimple::Lua& main){std::lock_guard guard(state->mutex);state->pending=&main;}
    void activate() {
        std::lock_guard guard(state->mutex);
        if(Clock::now()>=state->refresh){state->thread.store(state->window_thread(),std::memory_order_relaxed);state->refresh=Clock::now()+std::chrono::seconds(1);}
        if(!state->pending) return;
        auto* main=state->pending;state->pending=nullptr;
        if(!main->is_global_function("BiomeRandomizerTick")){state->fault=true;log("paired persistent entry points missing; stopped");return;}
        state->current=main;state->next_at.store(0,std::memory_order_relaxed);
        log("persistent main state attached, period=100ms");
    }
    void detach(){std::lock_guard guard(state->mutex);state->current=nullptr;state->pending=nullptr;}
    ~PersistentDispatch(){std::lock_guard guard(state->mutex);state->alive=false;state->current=nullptr;state->pending=nullptr;}
};
