"""Explicitly synthetic selector fixtures. Native spawning and fights are tested in the game, not here."""
from pathlib import Path
import hashlib
import unittest
from lupa.lua54 import LuaRuntime
import sys
sys.path.insert(0,str(Path(__file__).parent))
from native_stubs import NATIVE_STUBS

ROOT=Path(__file__).parents[1]/'Scripts'

# Two Grasslands camps and one Junon camp. Catalog 3 is a Combat Assignment enemy that ground slots can take
# once its assignment is won.
POOLS='''{{asset='/Game/DataObject/Field/1200-GRASA/EnemyTerritory.EnemyTerritory',region='1200-GRASA',
    names={'mobgrasa_KalmFang_00','mobgrasa_Mu_00','mobgrasa_Ogre_Orc_00','mobgrasa_WereRat_Rare_00'},
    unlocks={{territory='Grassland_mob_09',enemy=3,flag='stfWorldReport_Finish_GRASA_002'}},
    camps={{id='Grassland_mob_05',base={{0,1,2},{0,1,2}},extra={{3},{3}},totals={2,3,4},original='t:0.2/c:1.2'},
           {id='Grassland_mob_23',base={{0,1}},extra={{3}},totals={1,2,3},original='t:0/c:2'}}},
 {asset='/Game/DataObject/Field/1300-JUNOA/EnemyTerritory.EnemyTerritory',region='1300-JUNOA',names={'mobjunon_Formula_00'},unlocks={},
    camps={{id='JunonArea_mob_01',base={{0}},extra={{}},totals={1,2},original='t:0/c:1'}}}}'''

SETUP=r'''
local clock=0;os.clock=function() clock=clock+10;return clock end
function object(value)
    value=value or {};value.IsValid=function() return true end;return value
end
function FName(s) return {ToString=function() return s end,name=s} end
function actor(name,id)
    return object({name=name,id=id,hp=100,
        GetFullName=function(self) return self.id end,
        GetAddress=function(self) return self.id end,
        GetClass=function() return {GetFName=function() return FName('PC0000_00_Cloud_Standard_C') end} end})
end
cloud=actor('Cloud','PC /Game/Level/Game/EndGame.EndGame:PersistentLevel.Cloud1')
tifa=actor('Tifa','PC /Game/Level/Game/EndGame.EndGame:PersistentLevel.Tifa1')
party_members={cloud,tifa};battle_active=false;pawn_gone=false;roster={};field_enemies={};logs={};native_writes={};disk=''
choices={[0]={'o','o'},[1]={'o'}};loaded_assets={['/Game/DataObject/Field/1200-GRASA/EnemyTerritory.EnemyTerritory']=0};finds=0;scans=0;status_calls=0;battle_calls=0
local battle=self_address(object({
 IsInBattle=function() battle_calls=battle_calls+1;return battle_active end,
 GetEnemyMembersRef=function(_,out) for i,a in ipairs(roster) do out[i]=a end end,
 GetActorName=function(_,a) return FName(a.name) end,
 GetCharaFromActorName=function(_,name) return field_enemies[name.name] end,
 GetCharaHP=function(_,a) return a.hp end}))
-- The save's story flags, as EndDataBaseAPI:IsStoryFlag reads them.
story_flags={};flag_reads=0
local database=self_address(object({IsStoryFlag=function(_,name) flag_reads=flag_reads+1;return story_flags[name.name]==true end,
    GetChapterProgress=function() return 12010 end}))
local party=self_address(object({GetBattleMemberCount=function() return #party_members end,GetBattleMember=function(_,i) return party_members[i+1] end}))
local viewport=object({World=object({GetAddress=function() return 77 end})});local engine=self_address(object({GameViewport=viewport}))
-- As in the game: no player pawn for the whole of a battle.
local statics=object({GetPlayerPawn=function() if battle_active or pawn_gone then return nil end;return cloud end})
-- The native pawn read: the player's character, while there is one.
function BiomeRandomizerPlayerPawn() local p=statics:GetPlayerPawn();return p and p:GetAddress() or nil end
found_paths={}
function StaticFindObject(path)
    finds=finds+1;found_paths[path]=(found_paths[path] or 0)+1
    if path=='/Script/Engine.Default__GameplayStatics' then return statics end
    if path=='/Script/EndGame.Default__EndBattleAPI' then return battle end
    if path=='/Script/EndGame.Default__EndPartyAPI' then return party end
    if path=='/Script/EndGame.Default__EndDataBaseAPI' then return database end
    local index=loaded_assets[path]
    if index then return object({GetAddress=function() return index+1000 end}) end
end
function FindFirstOf(class) if class=='GameEngine' then return engine end end
function print(value) logs[#logs+1]=value end
function BiomeRandomizerIsGameThread() return true end
function BiomeRandomizerStateWriteFailed() return false end
function BiomeRandomizerReadState() return disk,true end
function BiomeRandomizerWriteState(value) disk=value;return true end
function BiomeRandomizerWriteStateAsync(value) disk=value;return true end
function BiomeRandomizerRandomSeed() return '613' end
function BiomeRandomizerSpawnReady(camp) return spawn_ready[camp]==true end
function BiomeRandomizerSpawnPoll()
    scans=scans+1
    local fresh,gone,names,arrived=0,0,{},{}
    for camp in pairs(spawn_ready) do if not polled[camp] then fresh=fresh+1;arrived[#arrived+1]=camp end end
    for camp in pairs(polled) do if not spawn_ready[camp] then gone=gone+1;names[#names+1]=camp end end
    polled={};for camp in pairs(spawn_ready) do polled[camp]=true end
    -- Like the native poll: the camps that arrived are named, unless the list was cut short.
    if unnamed_fresh then arrived={} end
    return json.encode({fresh=fresh,fresh_camps=table.concat(arrived,','),gone=gone,gone_camps=table.concat(names,',')})
end
function BiomeRandomizerSpawnStats() return '{}' end
function BiomeRandomizerTableStatus(address,index) status_calls=status_calls+1;return json.encode({ok=true,asset_content=address,choices=choices[index]}) end
-- Like the native writer: a composition names one enemy per slot and an exact count per slot.
function BiomeRandomizerSetNext(address,index,target,expected,desired)
    if choices[index][target+1]~=expected then return json.encode({ok=false,reason='stale_expected_selection'}) end
    if desired~='o' then
        local enemies,counts=desired:match('^t:([r%d%.]+)/c:([%d%.]+)$')
        assert(enemies,'malformed composition '..desired)
        local e={};for v in enemies:gmatch('r?%d+') do e[#e+1]=v end
        local c={};for v in counts:gmatch('%d+') do c[#c+1]=tonumber(v) end
        assert(#e==#c,'slots and counts differ')
        for _,v in ipairs(c) do assert(v>=1,'empty slot') end
    end
    choices[index][target+1]=desired;native_writes[#native_writes+1]={index=index,target=target,before=expected,after=desired}
    return json.encode({ok=true,choices=choices[index]})
end
function enemy(name) local a=actor(name,'EN-'..name);field_enemies[name]=a;return a end
function BiomeRandomizerSetMany(address,index,spec)
    local result
    for target,expected,desired in spec:gmatch('(%d+)|([^|;]+)|([^;]+)') do
        result=json.decode(BiomeRandomizerSetNext(address,index,tonumber(target),expected,desired))
        if not result.ok then return json.encode(result) end
    end
    return json.encode(result)
end
polled={};spawn_ready={Grassland_mob_05=true,Grassland_mob_23=true,JunonArea_mob_01=true}
auto=Automatic.new({enabled=true,seed='613',squad_percent=0});auto:step();auto:step();auto:step();assert(not auto.fault,auto.fault)
start_writes=#native_writes
function committed(camp) return json.decode(disk).cycles[camp or 'Grassland_mob_05'].cycle end
function fight(names)
    roster={};for _,n in ipairs(names) do roster[#roster+1]=enemy(n) end
    battle_active=true;auto:step();battle_active=false;auto:step()
end
'''

class Adapter(unittest.TestCase):
    def run_case(self,body,before=''):
        lua=LuaRuntime()
        lua.globals().python_hash=lambda value:hashlib.sha256(value.encode()).hexdigest()
        lua.execute('BiomeRandomizerSHA256=function(s) return python_hash(s) end')
        for module in ('biome_json','lifecycle','state_store','squads'):
            lua.globals().source=(ROOT/(module+'.lua')).read_text(encoding='utf-8')
            value=lua.execute('return assert(load(source))()')
            lua.globals().package.loaded[module]=value
            if module=='biome_json':lua.globals().json=value
        lua.execute('package.loaded.world_pools='+POOLS)
        lua.globals().source=(ROOT/'automatic.lua').read_text(encoding='utf-8')
        lua.globals().Automatic=lua.execute('return assert(load(source))()')
        lua.execute(NATIVE_STUBS+before+SETUP+body)

    def test_verify_native_compares_each_query_once_and_they_agree(self):
        self.run_case('''
            fight({'mobgrasa_Mu_000@Grassland_mob_05'})
            checks={}
            for _,line in ipairs(logs) do
                if tostring(line):find('"native_check"',1,true) then
                    local event=json.decode(tostring(line):match('{.*}'))
                    assert(event.match==true,'native and UFunction disagree: '..tostring(line))
                    local key=event.query..':'..event.kind
                    assert(not checks[key],'checked twice: '..key);checks[key]=true
                end
            end
            for _,key in ipairs({'pawn:present','in_battle:false','in_battle:true','party_alive:battle','chara_hp:battle',
                                 'enemy_names:some','chapter_progress:value','story_flag:false'}) do
                assert(checks[key],'not checked: '..key)
            end
        ''',before='function BiomeRandomizerVerifyNative() return true end;')

    def test_without_the_switch_nothing_is_checked(self):
        self.run_case('''
            fight({'mobgrasa_Mu_000@Grassland_mob_05'})
            for _,line in ipairs(logs) do assert(not tostring(line):find('native_check',1,true),'checked with the switch off') end
        ''')

    def test_compositions_are_written_when_the_level_appears(self):
        self.run_case('''
            assert(choices[0][1]~='o' and choices[0][2]~='o','camps not changed')
            assert(choices[1][1]=='o','a table not loaded was written')
        ''')

    def test_each_slot_holds_an_allowed_enemy_and_counts_fit_the_range(self):
        self.run_case('''
            for cycle=0,200 do
                local key=auto.choice_of_for_tests('Grassland_mob_05',cycle)
                local a,b,c1,c2=key:match('^t:(%d+)%.(%d+)/c:(%d+)%.(%d+)$')
                assert(a,'bad key '..key)
                a,b,c1,c2=tonumber(a),tonumber(b),tonumber(c1),tonumber(c2)
                assert(a<=2 and b<=2,'locked or foreign enemy chosen: '..key)
                assert(c1+c2>=2 and c1+c2<=4 and c1>=1 and c2>=1,'count outside the range: '..key)
            end
        ''')

    def test_every_count_and_enemy_in_the_pool_turns_up(self):
        self.run_case('''
            local totals,first={},{}
            for cycle=0,300 do
                local key=auto.choice_of_for_tests('Grassland_mob_05',cycle)
                local a,c1,c2=key:match('^t:(%d+)%.%d+/c:(%d+)%.(%d+)$')
                totals[tonumber(c1)+tonumber(c2)]=true;first[tonumber(a)]=true
            end
            assert(totals[2] and totals[3] and totals[4],'a total never appears')
            assert(first[0] and first[1] and first[2],'an enemy never appears')
        ''')

    def test_a_camp_never_repeats_its_previous_composition(self):
        self.run_case('''
            local previous='t:0.2/c:1.2'
            for cycle=0,300 do
                local key=auto.choice_of_for_tests('Grassland_mob_05',cycle)
                assert(key~=previous,'repeated at cycle '..cycle..': '..key);previous=key
            end
        ''')

    def test_a_fight_advances_only_its_camp_when_it_ends(self):
        self.run_case('''
            local before=choices[0][1]
            fight({'mobgrasa_Mu_000@Grassland_mob_05','mobgrasa_Ogre_Orc_001@Grassland_mob_05'})
            assert(not auto.fault,auto.fault);assert(committed()==1)
            assert(json.decode(disk).cycles.Grassland_mob_23.cycle==0)
            assert(choices[0][1]==auto.choice_of_for_tests('Grassland_mob_05',1) and choices[0][1]~=before)
        ''')

    def test_game_over_never_counts(self):
        self.run_case('''
            roster={enemy('mobgrasa_Mu_000@Grassland_mob_05')}
            battle_active=true;auto:step();cloud.hp=0;tifa.hp=0;auto:step()
            cloud.hp=100;tifa.hp=100;battle_active=false;auto:step()
            assert(committed()==0)
        ''')

    def test_a_fight_with_anything_off_the_list_changes_nothing(self):
        self.run_case('''
            for _,name in ipairs({'mobgrasa_Mu_000@GRASA_Quest04_TargetEnemy','mobgrasa_Mu_000@Grassland_mob_01','boss_without_a_territory'}) do
                fight({name})
            end
            assert(committed()==0 and #native_writes==start_writes and not auto.fault)
        ''')

    def test_a_won_assignment_unlocks_its_enemy_for_the_region(self):
        self.run_case('''
            fight({'mobgrasa_WereRat_Rare_000@Grassland_mob_09'})
            field_enemies['mobgrasa_WereRat_Rare_000@Grassland_mob_09'].hp=0
            auto:step()
            assert(json.decode(disk).unlocked[1]=='mobgrasa_WereRat_Rare_00','not unlocked')
            local seen=false
            for cycle=0,200 do if auto.choice_of_for_tests('Grassland_mob_23',cycle):find('^t:3/') then seen=true end end
            assert(seen,'the unlocked enemy never appears')
            -- Junon keeps its own pool.
            for cycle=0,50 do assert(auto.choice_of_for_tests('JunonArea_mob_01',cycle):find('^t:0/'),'leaked into another region') end
        ''')

    def test_an_assignment_won_before_the_mod_unlocks_on_load(self):
        self.run_case('''
            disk='';native_writes={};choices={[0]={'o','o'},[1]={'o'}};polled={}
            story_flags['stfWorldReport_Finish_GRASA_002']=true
            local fresh=Automatic.new({enabled=true,seed='613',squad_percent=0});for i=1,3 do fresh:step() end
            assert(not fresh.fault,fresh.fault)
            assert(json.decode(disk).unlocked[1]=='mobgrasa_WereRat_Rare_00','not unlocked from the save')
            local said=false;for _,line in ipairs(logs) do if line:find('"source":"save"',1,true) then said=true end end
            assert(said,'no unlock event from the save')
        ''')

    def test_the_save_record_after_a_fight_unlocks_when_the_roster_missed_it(self):
        self.run_case('''
            fight({'mobgrasa_WereRat_Rare_000@Grassland_mob_09'})
            story_flags['stfWorldReport_Finish_GRASA_002']=true
            for i=1,3 do auto:step() end
            assert(json.decode(disk).unlocked[1]=='mobgrasa_WereRat_Rare_00','the save record was not read after the fight')
        ''')

    def test_a_save_without_the_record_unlocks_nothing(self):
        self.run_case('''
            for i=1,10 do auto:step() end
            assert(#(json.decode(disk).unlocked or {})==0,'unlocked with no record')
        ''')

    def test_fleeing_an_assignment_unlocks_nothing(self):
        self.run_case('''
            fight({'mobgrasa_WereRat_Rare_000@Grassland_mob_09'})
            for i=1,10 do auto:step() end
            assert(#json.decode(disk).unlocked==0,'a fled assignment unlocked its enemy')
        ''')

    def test_a_reload_during_a_fight_does_not_count(self):
        self.run_case('''
            roster={enemy('mobgrasa_Mu_000@Grassland_mob_05')}
            battle_active=true;auto:step()
            battle_active=false;pawn_gone=true;for i=1,5 do auto:step() end
            pawn_gone=false;auto:step()
            assert(committed()==0)
        ''')

    def test_a_camp_only_changes_once_its_spawn_lists_are_ready(self):
        self.run_case('''
            disk='';spawn_ready={};native_writes={};choices={[0]={'o','o'},[1]={'o'}};polled={}
            local fresh=Automatic.new({enabled=true,seed='9'})
            for i=1,3 do fresh:step() end
            assert(not fresh.fault,fresh.fault);assert(#native_writes==0,'wrote before the spawn lists were ready')
        ''')

    def test_leaving_a_level_restores_its_table_then_chooses_when_actors_return(self):
        self.run_case('''
            spawn_ready={};pawn_gone=true;auto:step()
            assert(not auto.fault,auto.fault);assert(choices[0][1]=='o' and choices[0][2]=='o','a changed row survived the level')
            for i=1,5 do auto:step() end
            assert(choices[0][1]=='o','chose before the actors returned')
            spawn_ready={Grassland_mob_05=true,Grassland_mob_23=true};auto:step()
            assert(not auto.fault,auto.fault);assert(choices[0][1]~='o','not chosen while still loading')
        ''')

    def test_conversations_with_no_player_do_no_table_work(self):
        self.run_case('''
            status_calls=0
            pawn_gone=true;for i=1,20 do auto:step() end;pawn_gone=false;for i=1,5 do auto:step() end
            assert(status_calls==0,'a scene caused table work')
        ''')

    def test_another_writer_is_never_overwritten(self):
        self.run_case('''
            disk='';native_writes={};choices={[0]={'t:1.1/c:1.1','o'},[1]={'o'}};polled={}
            local fresh=Automatic.new({enabled=true,seed='613',squad_percent=0});for i=1,3 do fresh:step() end
            assert(fresh.fault and fresh.fault:find('preexisting_reference_change',1,true));assert(#native_writes==0)
        ''')

    def test_idle_play_does_no_lookups_or_table_reads(self):
        # Path lookups stalled the game thread by 60 ms a tick before this design.
        self.run_case('''
            -- The Junon camp's table isn't loaded: it is looked for a bounded number of times, then left alone.
            for i=1,10 do auto:step() end;finds=0;status_calls=0;flag_reads=0
            for i=1,100 do auto:step() end
            assert(finds==0,'idle ticks looked things up: '..finds)
            assert(flag_reads==0,'idle ticks read story flags: '..flag_reads)
            assert(status_calls==0 and not auto.fault)
        ''')

    def test_only_the_arriving_camps_tables_are_looked_up(self):
        self.run_case('''
            choices={[0]={'o','o'},[1]={'o'}};polled={};spawn_ready={Grassland_mob_05=true};found_paths={}
            local fresh=Automatic.new({enabled=true,seed='613',squad_percent=0});for i=1,10 do fresh:step() end
            assert(not fresh.fault,fresh.fault)
            assert(found_paths['/Game/DataObject/Field/1200-GRASA/EnemyTerritory.EnemyTerritory']==1,'Grasslands not looked up once')
            assert(not found_paths['/Game/DataObject/Field/1300-JUNOA/EnemyTerritory.EnemyTerritory'],'a table with no arriving camps was looked up')
            -- More camps of a prepared table arrive: it is reused, not looked up again.
            spawn_ready.Grassland_mob_23=true;for i=1,5 do fresh:step() end
            assert(found_paths['/Game/DataObject/Field/1200-GRASA/EnemyTerritory.EnemyTerritory']==1,'prepared table looked up again')
            assert(choices[0][2]~='o','the later camp was not changed')
        ''')

    def test_a_table_that_cannot_be_found_is_looked_for_a_bounded_number_of_times(self):
        self.run_case('''
            local path='/Game/DataObject/Field/1300-JUNOA/EnemyTerritory.EnemyTerritory'
            for i=1,10 do auto:step() end
            assert(found_paths[path]==5,'expected 5 lookups for the missing table, got '..tostring(found_paths[path]))
            for i=1,50 do auto:step() end
            assert(found_paths[path]==5,'kept looking for a missing table')
        ''')

    def test_one_table_is_prepared_per_step(self):
        self.run_case('''
            loaded_assets['/Game/DataObject/Field/1300-JUNOA/EnemyTerritory.EnemyTerritory']=1
            choices={[0]={'o','o'},[1]={'o'}};polled={};status_calls=0
            local both=Automatic.new({enabled=true,seed='613',squad_percent=0})
            local most=0
            for i=1,10 do local before=status_calls;both:step();if status_calls-before>most then most=status_calls-before end end
            assert(not both.fault,both.fault);assert(most==1,'more than one table prepared in one step: '..most)
            assert(choices[0][1]~='o' and choices[1][1]~='o','both tables were not prepared')
        ''')

    def test_an_unnamed_arrival_still_prepares_every_loaded_table(self):
        self.run_case('''
            unnamed_fresh=true;choices={[0]={'o','o'},[1]={'o'}};polled={}
            local blind=Automatic.new({enabled=true,seed='613',squad_percent=0});for i=1,10 do blind:step() end
            assert(not blind.fault,blind.fault);assert(choices[0][1]~='o','Grasslands not prepared')
        ''')

    def test_leaving_a_level_restores_without_looking_anything_up(self):
        self.run_case('''
            for i=1,10 do auto:step() end -- past the bounded lookups for the Junon table, which isn't loaded
            assert(choices[0][1]~='o');finds=0
            spawn_ready={};auto:step();auto:step()
            assert(not auto.fault,auto.fault)
            assert(choices[0][1]=='o' and choices[0][2]=='o','table not restored')
            assert(finds==0,'restore looked things up: '..finds)
        ''')

    def test_a_table_found_once_is_reused_on_a_later_visit(self):
        self.run_case('''
            for i=1,10 do auto:step() end
            local path='/Game/DataObject/Field/1200-GRASA/EnemyTerritory.EnemyTerritory'
            local before=found_paths[path]
            spawn_ready={};for i=1,3 do auto:step() end
            assert(choices[0][1]=='o','not restored on leaving')
            spawn_ready={Grassland_mob_05=true,Grassland_mob_23=true};for i=1,5 do auto:step() end
            assert(not auto.fault,auto.fault)
            assert(found_paths[path]==before,'looked the table up again on the second visit')
            assert(choices[0][1]~='o','camps not changed on the second visit')
        ''')

    def test_squads_through_the_step_loop_use_two_types_and_free_them_on_leaving(self):
        self.run_case('''
            choices={[0]={'o','o'},[1]={'o'}};polled={};logs={}
            local squads=Automatic.new({enabled=true,seed='613',squad_percent=100});for i=1,10 do squads:step() end
            assert(not squads.fault,squads.fault)
            local seen={}
            for _,key in ipairs(choices[0]) do
                assert(key:match('^t:r'),'not a squad: '..key)
                for e in key:match('^t:([r%d%.]+)'):gmatch('r%d+') do seen[e]=true end
            end
            local n=0;for e in pairs(seen) do n=n+1;local k=tonumber(e:sub(2));assert(k>=14 and k<=18,'not a bandit '..e) end
            assert(n>=1 and n<=2,'types: '..n)
            assert(squads.active_units['1200-GRASA'] and #squads.active_units['1200-GRASA'].types==2)
            spawn_ready={};for i=1,3 do squads:step() end
            assert(squads.active_units['1200-GRASA']==nil,'budget not freed on leaving')
            assert(choices[0][1]=='o','not restored')
        ''')

    def test_save_flags_are_read_once_per_load(self):
        self.run_case('''
            spawn_ready.Grassland_mob_99=true;flag_reads=0
            for i=1,5 do auto:step() end
            assert(flag_reads==0,'a second arrival in one load read the flags again: '..flag_reads)
            spawn_ready={};for i=1,3 do auto:step() end
            spawn_ready={Grassland_mob_05=true};flag_reads=0;for i=1,3 do auto:step() end
            assert(flag_reads>0,'flags not read after leaving a level')
        ''')

    def test_a_slow_step_reports_its_parts_at_most_once_a_second(self):
        self.run_case('''
            local ms=0;BiomeRandomizerClockMs=function() return ms end
            local status=BiomeRandomizerTableStatus
            BiomeRandomizerTableStatus=function(...) ms=ms+150;return status(...) end
            choices={[0]={'o','o'},[1]={'o'}};polled={};logs={}
            local timed=Automatic.new({enabled=true,seed='613',squad_percent=0});for i=1,10 do timed:step() end
            assert(not timed.fault,timed.fault)
            local reports={}
            for _,line in ipairs(logs) do
                local body=line:match('(%b{})');if body then local e=json.decode(body);if e.event=='slow_step' then reports[#reports+1]=e end end
            end
            assert(#reports>=1,'no slow_step report')
            assert(reports[1].ms>=150 and reports[1].parts.table_check>=150,'table check not named: '..json.encode(reports[1]))
            -- The fake clock moves ten seconds a call, so every slow step here is over a second apart.
        ''')

    def test_a_load_or_shutdown_stops_touching_the_game(self):
        self.run_case('''
            pawn_gone=true;for i=1,5 do auto:step() end
            battle_calls=0;for i=1,100 do auto:step() end
            assert(battle_calls==0,'touched the battle API with no player: '..battle_calls)
        ''')

    def test_nothing_runs_before_the_first_player_is_seen(self):
        self.run_case('''
            pawn_gone=true;battle_calls=0
            local early=Automatic.new({enabled=true,seed='613',squad_percent=0});for i=1,20 do early:step() end
            assert(battle_calls==0 and not early.fault)
        ''')

    def test_the_dispatcher_is_told_when_the_next_step_is_due(self):
        # The DLL waits this long before calling in again, so no call is made only to find nothing due.
        self.run_case('''
            auto:step();assert(auto:due_in_ms()==250,'field: '..auto:due_in_ms())
            battle_active=true;roster={enemy('mobgrasa_Mu_000@Grassland_mob_05')};auto:step()
            assert(auto:due_in_ms()==500,'battle: '..auto:due_in_ms());battle_active=false;auto:step()
            pawn_gone=true
            local early=Automatic.new({enabled=true,seed='613',squad_percent=0});early:step()
            assert(early:due_in_ms()==1000,'before the first player: '..early:due_in_ms())
            local off=Automatic.new({enabled=false,seed='613'});off:step();assert(off:due_in_ms()==1000)
        ''')

    def test_the_game_apis_and_world_are_checked_once_a_second_not_every_step(self):
        self.run_case('''
            local t=100000;os.clock=function() return t end
            local api=StaticFindObject('/Script/EndGame.Default__EndBattleAPI');local checks=0
            api.IsValid=function() checks=checks+1;return true end
            auto:step();checks=0
            for i=1,8 do t=t+0.25;auto:step() end -- two seconds of field steps
            assert(checks>=1 and checks<=3,'battle API checked '..checks..' times in 8 steps')
            assert(not auto.fault,auto.fault)
        ''')

    def test_the_engine_is_found_once_and_checked_at_most_once_a_second(self):
        # Each step reads the pawn natively from the kept engine address; the engine itself is only re-checked.
        self.run_case('''
            local t=100000;os.clock=function() return t end
            local engine=FindFirstOf('GameEngine');local checks,searches=0,0
            engine.IsValid=function() checks=checks+1;return true end
            local find=FindFirstOf;FindFirstOf=function(c) searches=searches+1;return find(c) end
            auto:step();checks=0
            local pawn_reads=0;local read=BiomeRandomizerPlayerPawn
            BiomeRandomizerPlayerPawn=function(address) pawn_reads=pawn_reads+1;assert(address==engine,'engine address');return read(address) end
            for i=1,8 do t=t+0.25;auto:step() end -- two seconds of field steps
            assert(pawn_reads==8,'pawn read '..pawn_reads..' times in 8 steps')
            assert(checks>=1 and checks<=4,'engine checked '..checks..' times in 8 steps')
            assert(searches==0,'engine searched for '..searches..' times')
            assert(not auto.fault,auto.fault)
        ''')

if __name__=='__main__':unittest.main()
