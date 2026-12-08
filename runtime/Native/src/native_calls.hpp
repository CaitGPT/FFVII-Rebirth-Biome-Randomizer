#pragma once
#include <Unreal/UObject.hpp>
#include <Unreal/UClass.hpp>
#include <Unreal/UFunction.hpp>
#include <Unreal/FProperty.hpp>
#include <Unreal/FField.hpp>
#include <Unreal/FMemory.hpp>
#include <Unreal/NameTypes.hpp>
#include <Unreal/UnrealFlags.hpp>
#include <Windows.h>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

// The game queries the tick needs (the player pawn, IsInBattle, the party and enemy rosters, story flags), made
// without UObject::ProcessEvent.
//
// UE4SS runs every mod's queued ExecuteInGameThread work, and every registered ProcessEvent callback, inside each
// ProcessEvent. A UFunction call from the tick's Lua is a ProcessEvent, so it ran all of that inside whatever game
// event the tick was hosted in: the 0.1-12 s "pawn" steps with thousands of nested events. Here a native UFunction
// is called the way ProcessEvent calls one (a frame over a parameter buffer, its out-parameter list and the return
// slot), straight through its native function pointer, so nothing else runs inside it. The pawn is read from
// reflected properties, as GameplayStatics::GetPlayerPawn would find it for player 0.
//
// Nothing here registers a callback or queues game-thread work. Every call is made on the game thread by the tick.
namespace native_calls {
using namespace RC::Unreal;

// FFrame as UE 4.26 lays it out (UE4SS's FFrame_50_AndBelow), with its FOutputDevice base spelled out.
struct OutParm {FProperty* property;std::uint8_t* address;OutParm* next;};
struct Frame {
    void* const* vtable;bool suppress_event_tag;bool auto_emit_line_terminator;
    UFunction* node;UObject* object;std::uint8_t* code;std::uint8_t* locals;
    FProperty* most_recent_property;std::uint8_t* most_recent_property_address;
    std::uint8_t flow_stack[0x30];
    Frame* previous_frame;OutParm* out_parms;FField* property_chain;UFunction* current_native_function;
    bool array_context_failed;
};
static_assert(offsetof(Frame,node)==0x10 && offsetof(Frame,locals)==0x28 && offsetof(Frame,flow_stack)==0x40 &&
              offsetof(Frame,out_parms)==0x78 && offsetof(Frame,current_native_function)==0x88 && sizeof(Frame)==0x98,
              "FFrame layout for UE 4.26");
// A native function only reaches FOutputDevice through Stack.Logf on a script error. Those virtuals become no-ops
// (any argument list, 0 returned) instead of a crash.
inline std::uintptr_t ignore_output() {return 0;}
inline void* const* output_vtable() {
    static void* table[32];
    static const bool filled=[]{for(auto& entry:table) entry=reinterpret_cast<void*>(&ignore_output);return true;}();
    (void)filled;
    return table;
}

constexpr std::uint64_t parm=0x80,out_parm=0x100,return_parm=0x400;
constexpr std::uint32_t native_flag=0x400;

struct Function {
    UFunction* function{};
    UnrealScriptFunction native{};
    FField* chain{};
    int size{};
    struct Param {FProperty* property;int offset,size;std::uint64_t flags;};
    std::vector<Param> params; // in declaration order; the return value last, as UHT orders them
    int return_index=-1;
};

// Looked up on the object's class chain; refused unless native with a function pointer and the expected shape.
inline bool resolve(UObject* object,const wchar_t* name,std::size_t inputs,bool returns,Function& out) {
    out={};
    if(!object) return false;
    auto* function=object->GetFunctionByNameInChain(name);
    if(!function) return false;
    if(!(static_cast<std::uint32_t>(function->GetFunctionFlags())&native_flag)) return false;
    auto native=function->GetFuncPtr();
    if(!native) return false;
    out.function=function;out.native=native;out.chain=function->GetChildProperties();
    out.size=function->GetPropertiesSize();
    if(out.size<0 || out.size>512) return false;
    for(FProperty* property:function->ForEachProperty()) {
        const auto flags=static_cast<std::uint64_t>(property->GetPropertyFlags());
        if(!(flags&parm)) break; // parameters come first; locals of a native function don't exist
        Function::Param param{property,property->GetOffset_Internal(),property->GetElementSize(),flags};
        if(param.offset<0 || param.size<=0 || param.offset+param.size>out.size) return false;
        if(flags&return_parm) out.return_index=static_cast<int>(out.params.size());
        out.params.push_back(param);
    }
    const std::size_t count=out.params.size()-(out.return_index>=0?1:0);
    return count==inputs && (out.return_index>=0)==returns;
}

// The call itself, kept free of C++ objects so a fault in the game's code is a failed call, not a crash.
inline bool guarded(UnrealScriptFunction native,UObject* context,Frame* frame,void* result) noexcept {
    __try {native(context,*reinterpret_cast<FFrame*>(frame),result);return true;}
    __except(EXCEPTION_EXECUTE_HANDLER) {return false;}
}

// Calls with the parameters already written into `buffer` (at least function.size bytes, 8-byte aligned).
inline bool invoke(const Function& function,UObject* context,std::uint8_t* buffer) {
    OutParm outs[8]{};OutParm* head=nullptr;OutParm** tail=&head;std::size_t used=0;
    void* result=nullptr;
    for(const auto& param:function.params) {
        if(param.flags&return_parm) result=buffer+param.offset;
        if(param.flags&out_parm) {
            if(used==8) return false;
            outs[used]={param.property,buffer+param.offset,nullptr};*tail=&outs[used];tail=&outs[used].next;++used;
        }
    }
    Frame frame{};
    frame.vtable=output_vtable();
    frame.node=function.function;frame.object=context;frame.locals=buffer;
    frame.out_parms=head;frame.property_chain=function.chain;frame.current_native_function=function.function;
    return guarded(function.native,context,&frame,result);
}

class Buffer {
    std::vector<std::uint64_t> words;
public:
    explicit Buffer(const Function& function):words(static_cast<std::size_t>(function.size+7)/8+1,0) {}
    std::uint8_t* data() {return reinterpret_cast<std::uint8_t*>(words.data());}
    template<class T> bool put(const Function& function,std::size_t index,const T& value) {
        if(index>=function.params.size() || function.params[index].size!=static_cast<int>(sizeof(T))) return false;
        std::memcpy(data()+function.params[index].offset,&value,sizeof(T));return true;
    }
    template<class T> bool take(const Function& function,std::size_t index,T& value) {
        if(index>=function.params.size() || function.params[index].size!=static_cast<int>(sizeof(T))) return false;
        std::memcpy(&value,data()+function.params[index].offset,sizeof(T));return true;
    }
};

static_assert(sizeof(FName)==8,"FName without case-preserving display index");
struct ScriptArray {void* data;std::int32_t num,max;};
static_assert(sizeof(ScriptArray)==16);

inline std::string narrow(const std::wstring& wide) {
    std::string out;out.reserve(wide.size());
    for(auto c:wide){if(c>127) return {};out.push_back(static_cast<char>(c));}
    return out;
}
inline std::string name_text(const FName& name) {return narrow(const_cast<FName&>(name).ToString());}

// One class of cached functions per API object. A new object (a reload of the API's class) resolves again.
struct Api {
    UObject* object{};
    Function in_battle,enemies,actor_name,hp,chara_from_name,member_count,member,story_flag,chapter_progress;
    bool battle_ok{},party_ok{},database_ok{};
};
inline Api& battle_api(UObject* object) {
    static Api api;
    if(api.object!=object) {
        api={};api.object=object;
        api.battle_ok=resolve(object,L"IsInBattle",0,true,api.in_battle) &&
            resolve(object,L"GetEnemyMembersRef",1,false,api.enemies) &&
            resolve(object,L"GetActorName",1,true,api.actor_name) &&
            resolve(object,L"GetCharaHP",1,true,api.hp) &&
            resolve(object,L"GetCharaFromActorName",2,true,api.chara_from_name);
    }
    return api;
}
inline Api& party_api(UObject* object) {
    static Api api;
    if(api.object!=object) {
        api={};api.object=object;
        api.party_ok=resolve(object,L"GetBattleMemberCount",0,true,api.member_count) &&
            resolve(object,L"GetBattleMember",1,true,api.member);
    }
    return api;
}
inline Api& database_api(UObject* object) {
    static Api api;
    if(api.object!=object) {
        api={};api.object=object;
        api.database_ok=resolve(object,L"IsStoryFlag",1,true,api.story_flag) &&
            resolve(object,L"GetChapterProgress",0,true,api.chapter_progress);
    }
    return api;
}

// Results: false when the call can't be made (the caller treats that as "unknown", as a failed game call was).
inline bool in_battle(UObject* battle,bool& value) {
    auto& api=battle_api(battle);if(!api.battle_ok) return false;
    Buffer buffer(api.in_battle);
    if(!invoke(api.in_battle,battle,buffer.data())) return false;
    std::uint8_t raw{};if(!buffer.take(api.in_battle,0,raw)) return false;
    value=raw!=0;return true;
}
inline bool chara_hp(Api& api,UObject* battle,UObject* actor,std::int32_t& hp) {
    Buffer buffer(api.hp);
    if(!buffer.put(api.hp,0,actor) || !invoke(api.hp,battle,buffer.data())) return false;
    return buffer.take(api.hp,1,hp);
}
// One character's HP (for the verify-native test check), false when unknown.
inline bool chara_hp_of(UObject* battle,UObject* actor,std::int32_t& hp) {
    auto& api=battle_api(battle);if(!api.battle_ok || !actor) return false;
    return chara_hp(api,battle,actor,hp);
}
// The party members alive in battle, or -1.
inline int party_alive(UObject* battle,UObject* party) {
    auto& b=battle_api(battle);auto& p=party_api(party);
    if(!b.battle_ok || !p.party_ok) return -1;
    Buffer count_buffer(p.member_count);
    if(!invoke(p.member_count,party,count_buffer.data())) return -1;
    std::int32_t count{};if(!count_buffer.take(p.member_count,0,count)) return -1;
    if(count<1 || count>8) return -1;
    int alive=0;
    for(std::int32_t index=0;index<count;++index) {
        Buffer member(p.member);
        if(!member.put(p.member,0,index) || !invoke(p.member,party,member.data())) return -1;
        UObject* actor{};if(!member.take(p.member,1,actor) || !actor) return -1;
        std::int32_t hp{};if(!chara_hp(b,battle,actor,hp)) return -1;
        if(hp>0) ++alive;
    }
    return alive;
}
// The battle's enemy actor names, ';'-separated; false when unknown.
inline bool enemy_names(UObject* battle,std::string& names) {
    auto& api=battle_api(battle);if(!api.battle_ok) return false;
    Buffer buffer(api.enemies);
    if(!invoke(api.enemies,battle,buffer.data())) return false;
    ScriptArray array{};if(!buffer.take(api.enemies,0,array)) return false;
    bool ok=array.num>=0 && array.num<=256 && (array.num==0 || array.data);
    names.clear();
    for(std::int32_t i=0;ok && i<array.num;++i) {
        UObject* actor=static_cast<UObject**>(array.data)[i];
        if(!actor) continue;
        Buffer name(api.actor_name);
        FName value{};
        if(!name.put(api.actor_name,0,actor) || !invoke(api.actor_name,battle,name.data()) ||
           !name.take(api.actor_name,1,value)) {ok=false;break;}
        const auto text=name_text(value);
        if(text.empty() || text=="None") continue;
        if(!names.empty()) names.push_back(';');
        names+=text;
    }
    if(array.data) FMemory::Free(array.data); // the out-array the call filled
    return ok;
}
// Whether any of the named actors is still standing; false when unknown.
inline bool any_standing(UObject* battle,const std::vector<std::string>& actor_names,bool& standing) {
    auto& api=battle_api(battle);if(!api.battle_ok) return false;
    standing=false;
    for(const auto& text:actor_names) {
        const std::wstring wide(text.begin(),text.end());
        const FName name(wide.c_str(),FNAME_Find);
        if(name.GetComparisonIndex()==0) continue; // never made, so no such actor
        Buffer buffer(api.chara_from_name);
        const std::uint8_t allow_pop_manager=1;
        if(!buffer.put(api.chara_from_name,0,name) || !buffer.put(api.chara_from_name,1,allow_pop_manager) ||
           !invoke(api.chara_from_name,battle,buffer.data())) return false;
        UObject* actor{};if(!buffer.take(api.chara_from_name,2,actor)) return false;
        if(!actor) continue;
        std::int32_t hp{};if(!chara_hp(api,battle,actor,hp)) return false;
        if(hp>0) {standing=true;return true;}
    }
    return true;
}
inline bool chapter_progress(UObject* database,std::int32_t& progress) {
    auto& api=database_api(database);if(!api.database_ok) return false;
    Buffer buffer(api.chapter_progress);
    if(!invoke(api.chapter_progress,database,buffer.data())) return false;
    return buffer.take(api.chapter_progress,0,progress);
}
inline bool story_flag(UObject* database,const std::string& flag,bool& value) {
    auto& api=database_api(database);if(!api.database_ok) return false;
    const std::wstring wide(flag.begin(),flag.end());
    const FName name(wide.c_str(),FNAME_Find);
    if(name.GetComparisonIndex()==0) {value=false;return true;} // a flag name the game never made is not set
    Buffer buffer(api.story_flag);
    // const FName& is passed by reference in the native thunk's frame, but its slot in the buffer holds the value.
    if(!buffer.put(api.story_flag,0,name) || !invoke(api.story_flag,database,buffer.data())) return false;
    std::uint8_t raw{};if(!buffer.take(api.story_flag,1,raw)) return false;
    value=raw!=0;return true;
}

// A reflected property's place in objects of one class, found by name once per class and then read by offset.
// Finding it by name each time made an FName from the text (the game's name table, behind its lock) and walked the
// class chain: six of those on every step were most of the "pawn" part (1.0-1.6 ms a step in the 2026-12-02 runs).
struct Field {
    const wchar_t* name;
    UClass* type{};
    std::int32_t offset{-1};
};
inline void* field_ptr(UObject* object,Field& field) {
    if(!object) return nullptr;
    auto* type=object->GetClassPrivate();
    if(!type) return nullptr;
    if(type!=field.type) {
        field.type=type;field.offset=-1;
        if(auto* property=object->GetPropertyByNameInChain(field.name)) field.offset=property->GetOffset_Internal();
    }
    if(field.offset<0) return nullptr;
    return reinterpret_cast<std::uint8_t*>(object)+field.offset;
}

// The player pawn: GameEngine.GameViewport.World.OwningGameInstance.LocalPlayers[0].PlayerController.Pawn, all
// reflected properties, read without a call. nullptr when any link is missing.
inline UObject* object_at(UObject* object,Field& field) {
    if(!object || object->IsUnreachable()) return nullptr;
    auto** slot=static_cast<UObject**>(field_ptr(object,field));
    if(!slot) return nullptr;
    UObject* value=*slot;
    return value && !value->IsUnreachable() ? value : nullptr;
}
inline UObject* player_pawn(UObject* engine) {
    static Field viewport_field{L"GameViewport"},world_field{L"World"},instance_field{L"OwningGameInstance"},
        players_field{L"LocalPlayers"},controller_field{L"PlayerController"},pawn_field{L"Pawn"};
    auto* viewport=object_at(engine,viewport_field);
    auto* world=object_at(viewport,world_field);
    auto* instance=object_at(world,instance_field);
    if(!instance) return nullptr;
    auto* players=static_cast<ScriptArray*>(field_ptr(instance,players_field));
    if(!players || players->num<1 || players->num>8 || !players->data) return nullptr;
    auto* local=static_cast<UObject**>(players->data)[0];
    if(!local || local->IsUnreachable()) return nullptr;
    return object_at(object_at(local,controller_field),pawn_field);
}
// The checks the Lua side made on a new pawn: a playable character or vehicle class, in the main game level.
inline bool playable(UObject* pawn) {
    auto* type=pawn->GetClassPrivate();
    if(!type) return false;
    // The class's own name, from its full name ("Class /Game/.../X.X_C"): GetName's FName return is spelled
    // differently by these headers than by the loader.
    auto full=narrow(type->GetFullName());
    const auto dot=full.find_last_of('.');
    const auto name=dot==std::string::npos?full:full.substr(dot+1);
    const auto digits=[&](std::size_t at){for(std::size_t i=at;i<at+4;++i) if(i>=name.size() || name[i]<'0' || name[i]>'9') return false;return true;};
    const bool character=name.size()>7 && ((name[0]=='P' && name[1]=='C') || (name[0]=='V' && name[1]=='E')) && digits(2) && name[6]=='_';
    if(!character) return false;
    return pawn->GetFullName().find(L"/Game/Level/Game/EndGame.EndGame:")!=std::wstring::npos;
}
}
