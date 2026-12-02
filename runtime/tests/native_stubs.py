"""Lua stand-ins for the runtime's native game queries (native_calls.hpp), built on the fixtures' mock API objects.
An "address" here is the mock object itself: every mock's GetAddress returns it, and these call its methods the
way the native side calls the game's functions. The native call path itself is tested in the game."""
NATIVE_STUBS = r'''
local function call(f) local ok,value=pcall(f);if ok then return value end end
function BiomeRandomizerNativeReady() return '{"battle":true,"party":true,"database":true}' end
function BiomeRandomizerInBattle(b) return call(function() return b:IsInBattle() end) end
function BiomeRandomizerPartyAlive(b,p) return call(function()
    local count=p:GetBattleMemberCount()
    if type(count)~='number' or count<1 or count>8 then return nil end
    local alive=0
    for i=0,count-1 do
        local a=p:GetBattleMember(i);if not a then return nil end
        local hp=b:GetCharaHP(a);if type(hp)~='number' then return nil end
        if hp>0 then alive=alive+1 end
    end
    return alive end) end
function BiomeRandomizerEnemyNames(b) return call(function()
    local out,names={},{};b:GetEnemyMembersRef(out)
    for _,a in ipairs(out) do names[#names+1]=b:GetActorName(a).name end
    return table.concat(names,';') end) end
function BiomeRandomizerAnyStanding(b,text) return call(function()
    for name in text:gmatch('[^;]+') do
        local a=b:GetCharaFromActorName(FName(name),true)
        if a and (b:GetCharaHP(a) or 0)>0 then return true end
    end
    return false end) end
function BiomeRandomizerChapterProgress(d) return call(function() return d:GetChapterProgress() end) end
function BiomeRandomizerStoryFlag(d,flag) return call(function() return d:IsStoryFlag(FName(flag)) end) end
function BiomeRandomizerCharaHP(b,address) return call(function()
    for _,m in ipairs(party_members or {}) do if m:GetAddress()==address then return b:GetCharaHP(m) end end end) end
function self_address(o) o.GetAddress=function(self) return self end;return o end
'''
