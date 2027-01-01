"""Executa o Lua real do addon em Lua 5.3, com APIs do WoW substituídas.

Não emula cliente, entrada protegida, interface nem secrets reais do WoW.
"""
import ctypes
import ctypes.util
from pathlib import Path
import unittest

ADDON = Path(__file__).resolve().parents[1]/'addon'/'SanTTosFarmTelemetry'/'Telemetry.lua'
STUB = r'''
frames={}; textures={}; now=10; rank=1; dead=true; level=3
guid='Creature-0-1-2-3-3124-0000001234'; mouseGuid=nil
secret={}; secretGUID=false; secretCombat=false
function issecretvalue(v) return v == secret end
function GetTime() return now end
UIParent={GetEffectiveScale=function() return .8 end}
SlashCmdList={}
function CreateFrame()
    local f={scripts={}}
    function f:SetPoint() end; function f:SetSize() end; function f:SetFrameStrata() end
    function f:EnableMouse() end; function f:SetScale(v) self.scale=v end
    function f:Hide() end; function f:Show() end; function f:RegisterEvent() end
    function f:SetScript(k,v) self.scripts[k]=v end
    function f:CreateTexture()
        local t={}
        function t:SetPoint() end; function t:SetSize() end
        function t:SetColorTexture(r,g,b) self.value=math.floor(r*255+.5)*65536+math.floor(g*255+.5)*256+math.floor(b*255+.5) end
        table.insert(textures,t); return t
    end
    table.insert(frames,f); return f
end
function UnitGUID(u) if secretGUID then return secret end; if u=='mouseover' then return mouseGuid end; return guid end
function UnitIsDeadOrGhost(u) if u=='mouseover' then return mouseGuid~=nil end; return dead end
function UnitExists() return guid~=nil end
function UnitCanAttack() return true end
function UnitIsPlayer() return false end
function UnitAffectingCombat() if secretCombat then return secret end; return false end
function UnitLevel(u) if u=='player' then return 5 end; return level end
function UnitReaction() return 4 end
function GetUnitSpeed() return 0 end
function GetProfessions() return nil,nil,3 end
function GetProfessionInfo(i) assert(i==3); return 'Esfolamento',nil,rank,75,nil,nil,393 end
function GetBindingKey(action) return ({INTERACTTARGET='F',TARGETNEARESTENEMY='TAB',TARGETLASTTARGET='G',MOVEBACKWARD='S'})[action] end
function GetCVar() return '1' end
function GetActionInfo() return 'spell',686 end
C_Container={GetContainerNumFreeSlots=function() return 4 end}
C_Spell={GetSpellName=function(id) if id==8613 or id==8617 or id==8618 or id==10768 then return 'Esfolamento' end; return 'Seta Sombria' end,
    IsSpellInRange=function() return false end}
function event(name,...) frames[1].scripts.OnEvent(frames[1],name,...) end
function update() now=now+.11; frames[1].scripts.OnUpdate(frames[1],.11) end
function half(i)
    local value=textures[37+i].value
    return math.floor(math.floor(value/65536)/17+.5)*256
        +math.floor((math.floor(value/256)%256)/17+.5)*16+math.floor((value%256)/17+.5)
end
function cell(i) return half(i*2)*4096+half(i*2+1) end
'''


class LuaRuntime:
    def __init__(self):
        name = ctypes.util.find_library('lua5.3') or ctypes.util.find_library('texlua53')
        if not name:
            raise unittest.SkipTest('Lua 5.3 compartilhado não disponível neste ambiente.')
        self.lib = ctypes.CDLL(name)
        self.lib.luaL_newstate.restype = ctypes.c_void_p
        self.lib.luaL_openlibs.argtypes = [ctypes.c_void_p]
        self.lib.luaL_loadbufferx.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_char_p]
        self.lib.lua_pcallk.argtypes = [ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_ssize_t,ctypes.c_void_p]
        self.lib.lua_tolstring.argtypes = [ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p]
        self.lib.lua_tolstring.restype = ctypes.c_char_p
        self.lib.lua_close.argtypes = [ctypes.c_void_p]
        self.state = self.lib.luaL_newstate()
        self.lib.luaL_openlibs(self.state)

    def run(self, source):
        raw = source.encode('utf-8')
        result = self.lib.luaL_loadbufferx(self.state, raw, len(raw), b'test', None)
        if not result:
            result = self.lib.lua_pcallk(self.state, 0, 0, 0, 0, None)
        if result:
            raise AssertionError(self.lib.lua_tolstring(self.state, -1, None).decode('utf-8'))

    def close(self):
        self.lib.lua_close(self.state)


class AddonTests(unittest.TestCase):
    def test_manifest_targets_forever_and_loads_delivered_lua(self):
        from prototype import __addon_version__
        toc = ADDON.with_name('SanTTosFarmTelemetry.toc').read_text(encoding='utf-8')
        self.assertEqual([line for line in toc.splitlines() if line.startswith('## Interface:')],
                         ['## Interface: 16001'])
        self.assertIn('## Version: '+__addon_version__, toc.splitlines())
        for line in toc.splitlines():
            if line.strip() and not line.startswith('#'):
                self.assertTrue(ADDON.parent.joinpath(line.strip()).is_file())

    def test_never_registers_the_combat_log(self):
        """11/12: taint.log: o RegisterEvent do registro de combate é proibido a addons no WoW Forever."""
        source = ADDON.read_text(encoding='utf-8')
        self.assertNotIn("'COMBAT_LOG_EVENT_UNFILTERED'", source)
        self.assertNotIn('CombatLogGetCurrentEventInfo(', source)

    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.run(STUB)
        self.lua.run(ADDON.read_text(encoding='utf-8'))

    def tearDown(self): self.lua.close()

    def test_layout_checksum_binding_and_gapped_professions(self):
        self.lua.run('''update(); assert(#textures==144); assert(cell(0)==0x535446); assert(cell(1)==2)
            assert(cell(5)==3124); assert(cell(29)==1); assert(cell(25)==70); assert(cell(26)==9)
            assert(cell(28)==83); assert(cell(19)==1); assert(cell(21)==0)
            assert(cell(35)>0)''')

    def test_real_lua_colors_decoded_by_python_with_crc(self):
        from PIL import Image,ImageDraw
        from prototype.telemetry import read_packet
        self.lua.run("update(); serialized=''; for _,t in ipairs(textures) do serialized=serialized..tostring(t.value)..',' end")
        self.lua.lib.lua_getglobal.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
        self.lua.lib.lua_getglobal(self.lua.state,b'serialized')
        data=self.lua.lib.lua_tolstring(self.lua.state,-1,None).decode()
        colors=[int(value) for value in data.split(',') if value]
        image=Image.new('RGB',(216,18))
        draw=ImageDraw.Draw(image)
        for index,value in enumerate(colors):
            row,col=divmod(index,36)
            draw.rectangle((col*6,row*6,col*6+5,row*6+5),fill=(value>>16,(value>>8)&255,value&255))
        packet=read_packet(image)
        self.assertEqual(packet.npc_id,3124)
        self.assertEqual(packet.skill,1)
        self.assertEqual(packet.protocol,2)
        self.assertEqual((packet.last_vk, packet.corpse_vk, packet.corpse_pending, packet.soft_api), (71, 0, 0, 1))

    def test_public_tooltip_reports_skinnable_corpse(self):
        self.lua.run("""C_TooltipInfo={GetUnit=function() return {lines={{leftText='Escorpídeo Operário'},{leftText='Esfolável'}}} end}
            update(); assert(cell(3)>=512); assert(math.floor(cell(4)/256)%2==1)""")

    def test_non_skinnable_tooltip_is_known_negative(self):
        self.lua.run("""C_TooltipInfo={GetUnit=function() return {lines={{leftText='Humanoide'},{leftText='Cadáver'}}} end}
            update(); assert(cell(3)<512); assert(math.floor(cell(4)/256)%2==1)""")

    def test_secret_tooltip_remains_unknown(self):
        self.lua.run("""C_TooltipInfo={GetUnit=function() return {lines={{leftText=secret}}} end}
            update(); assert(cell(3)<512); assert(math.floor(cell(4)/256)%2==0)""")

    def test_success_learns_npc_before_future_live_battle(self):
        self.lua.run('''event('UNIT_SPELLCAST_START','player','cast1',8613)
            rank=2; event('UNIT_SPELLCAST_SUCCEEDED','player','cast1',8613)
            event('UNIT_SPELLCAST_STOP','player','cast1',8613)
            dead=false; update(); assert(cell(21)==1); assert(cell(22)==2); assert(cell(14)==1)
            assert(cell(15)==3124); assert(cell(16)==cell(6)); assert(cell(18)==0)
            guid='Creature-0-1-2-3-3124-0000001235'
            level=4; update(); assert(cell(21)==1 and cell(22)==2)
            dead=true; update(); assert(cell(21)==0)
            guid='Creature-0-1-2-3-3415-0000001236'
            dead=false; update(); assert(cell(21)==0)''')

    def test_aggressor_requires_public_combat_and_targeting_player(self):
        self.lua.run("""dead=false
            function UnitAffectingCombat() return true end
            function UnitIsUnit(a,b) return a=='targettarget' and b=='player' end
            update(); assert(math.floor(cell(3)/1024)%2==1)
            function UnitIsUnit() return secret end
            update(); assert(math.floor(cell(3)/1024)%2==0)
            function UnitIsUnit() return true end
            function UnitAffectingCombat(u) return u=='player' end
            update(); assert(math.floor(cell(3)/1024)%2==0)
            function UnitThreatSituation() return 3 end
            update(); assert(math.floor(cell(3)/1024)%2==1)""")

    def test_tap_denied_flag_and_capability(self):
        self.lua.run("""dead=false
            update(); assert(math.floor(cell(4)/1024)%2==0)
            function UnitIsTapDenied() return false end
            update(); assert(math.floor(cell(4)/1024)%2==1); assert(math.floor(cell(3)/8192)%2==0)
            function UnitIsTapDenied() return true end
            update(); assert(math.floor(cell(3)/8192)%2==1)
            function UnitIsTapDenied() return secret end
            update(); assert(math.floor(cell(4)/1024)%2==0); assert(math.floor(cell(3)/8192)%2==0)""")

    def test_failed_skin_never_learns(self):
        self.lua.run('''event('UNIT_SPELLCAST_START','player','cast1',8613)
            event('UNIT_SPELLCAST_FAILED','player','cast1',8613)
            update(); assert(cell(21)==0); assert(cell(14)==0)''')

    def test_success_from_another_cast_does_not_learn(self):
        self.lua.run('''event('UNIT_SPELLCAST_START','player','cast1',8613)
            event('UNIT_SPELLCAST_SUCCEEDED','player','cast2',8613)
            update(); assert(cell(21)==0); assert(cell(15)==0); assert(cell(16)==0)''')

    def test_previous_corpse_not_reused_for_next_success(self):
        self.lua.run('''event('UNIT_SPELLCAST_START','player','cast1',8613)
            event('UNIT_SPELLCAST_SUCCEEDED','player','cast1',8613)
            guid='Creature-0-1-2-3-3099-0000004444'
            event('UNIT_SPELLCAST_SUCCEEDED','player','cast2',8613)
            update(); assert(cell(15)==0); assert(cell(16)==0); assert(cell(21)==0)
            assert(SanTTosFarmDB.known[3099]==nil)''')

    def test_ambiguous_mouseover_never_learns(self):
        self.lua.run('''mouseGuid='Creature-0-1-2-3-3099-0000004444'
            event('UNIT_SPELLCAST_START','player','cast1',8613)
            event('UNIT_SPELLCAST_SUCCEEDED','player','cast1',8613)
            update(); assert(cell(21)==0); assert(cell(15)==0)''')

    def test_secret_data_is_unavailable(self):
        self.lua.run('''secretGUID=true; secretCombat=true; update()
            assert(cell(5)==0); assert(cell(6)==0); assert(math.floor(cell(4)/128)%2==0)
            assert(cell(4)%2==0); assert(cell(21)==0)''')

    def test_unknown_movement_is_not_assumed_stopped_and_public_events_confirm_it(self):
        self.lua.run('''function GetUnitSpeed() return secret end
            update(); assert(math.floor(cell(4)/8)%2==0)
            event('PLAYER_STARTED_MOVING'); update()
            assert(math.floor(cell(4)/8)%2==1); assert(math.floor(cell(3)/64)%2==1)
            event('PLAYER_STOPPED_MOVING'); update()
            assert(math.floor(cell(4)/8)%2==1); assert(math.floor(cell(3)/64)%2==0)''')

    def test_public_combat_events_provide_state_without_secret_api_values(self):
        self.lua.run('''secretCombat=true; update(); assert(math.floor(cell(4)/128)%2==0)
            event('PLAYER_REGEN_DISABLED'); update()
            assert(math.floor(cell(4)/128)%2==1); assert(math.floor(cell(3)/32)%2==1)
            event('PLAYER_REGEN_ENABLED'); update()
            assert(math.floor(cell(4)/128)%2==1); assert(math.floor(cell(3)/32)%2==0)''')

    def test_world_transition_does_not_reuse_previous_movement_or_combat(self):
        self.lua.run('''secretCombat=true; function GetUnitSpeed() return secret end
            event('PLAYER_REGEN_ENABLED'); event('PLAYER_STOPPED_MOVING'); update()
            assert(math.floor(cell(4)/8)%2==1); assert(math.floor(cell(4)/128)%2==1)
            event('PLAYER_ENTERING_WORLD'); update()
            assert(math.floor(cell(4)/8)%2==0); assert(math.floor(cell(4)/128)%2==0)''')

    def test_public_api_can_refresh_event_state(self):
        self.lua.run('''event('PLAYER_REGEN_DISABLED'); event('PLAYER_STARTED_MOVING')
            update(); assert(math.floor(cell(3)/32)%2==0); assert(math.floor(cell(3)/64)%2==0)''')

    def test_nil_free_slots_on_confirmed_unequipped_bag_are_zero(self):
        self.lua.run('''C_Container.GetContainerNumFreeSlots=function(bag) if bag==0 then return 12 end end
            C_Container.GetContainerNumSlots=function(bag) return bag==0 and 16 or 0 end
            update(); assert(cell(9)==12); assert(math.floor(cell(4)/32)%2==1)''')

    def test_existing_bag_with_unknown_free_slots_remains_unavailable(self):
        self.lua.run('''C_Container.GetContainerNumFreeSlots=function(bag) if bag==0 then return 12 end end
            C_Container.GetContainerNumSlots=function(bag) return 16 end
            update(); assert(cell(9)==12); assert(math.floor(cell(4)/32)%2==0)''')

    def test_loot_counters_survive_window_blink(self):
        self.lua.run('''event('LOOT_OPENED'); event('BAG_UPDATE_DELAYED'); event('LOOT_CLOSED')
            update(); assert(cell(10)==1); assert(cell(11)==1); assert(cell(34)==1); assert(cell(3)<256)''')

    def test_pet_cast_does_not_record_player_skin(self):
        self.lua.run('''event('UNIT_SPELLCAST_START','pet','cast1',8613)
            event('UNIT_SPELLCAST_SUCCEEDED','pet','cast1',8613)
            update(); assert(cell(14)==0); assert(cell(21)==0)''')

    def test_modifier_and_emergency_bindings_unavailable(self):
        self.lua.run('''function GetBindingKey(action) return 'F8' end
            update(); assert(cell(25)==0); assert(cell(26)==0); assert(cell(28)==0)
            function GetBindingKey(action) return 'CTRL-F' end
            update(); assert(cell(25)==0)''')

    # ---- 0.7.0: linha de navegação e rendimento
    NAV = """
        function navcell(i)
            local function h(k)
                local value=textures[109+k].value
                return math.floor(math.floor(value/65536)/17+.5)*256
                    +math.floor((math.floor(value/256)%256)/17+.5)*16+math.floor((value%256)/17+.5)
            end
            return h(i*2)*4096+h(i*2+1)
        end
    """

    VENDOR = """
        money=1000; usedSlots={}; repaired=false; printed={}
        function print(m) table.insert(printed,m) end
        function GetMoney() return money end
        -- bolsa 0: cinza, couro, verde, faca de esfolar, armadura branca, comida branca, item marcado
        bag={{id=1001,q=0},{id=4232,q=1},{id=2002,q=2},{id=7005,q=1},{id=3003,q=1},{id=4540,q=1},{id=5005,q=1},{id=6256,q=1}}
        items={[1001]={price=12,class=15,sub=0},[4232]={price=40,class=7,sub=6},[2002]={price=500,class=4,sub=2},
            [7005]={price=20,class=2,sub=15},[3003]={price=30,class=4,sub=1},[4540]={price=1,class=0,sub=0},
            [5005]={price=7,class=15,sub=0},[6256]={price=5,class=2,sub=20}}
        C_Container.GetContainerNumSlots=function(b) if b==0 then return #bag end; return 0 end
        C_Container.GetContainerItemInfo=function(b,s) local it=bag[s]; if not it or it.sold then return nil end
            return {itemID=it.id, quality=it.q, hasNoValue=false, isLocked=false} end
        C_Container.UseContainerItem=function(b,s) local it=bag[s]; it.sold=true; table.insert(usedSlots,it.id)
            money=money+items[it.id].price end
        function GetItemInfo(id) local it=items[id]; if not it then return nil end
            return 'x','link',1,1,1,'t','s',1,'',1,it.price,it.class,it.sub end
        function CanMerchantRepair() return true end
        function GetRepairAllCost() return 250,true end
        function RepairAllItems() repaired=true; money=money-250 end
        function sold(id) for _,v in ipairs(usedSlots) do if v==id then return true end end; return false end
    """

    def test_vendor_sells_only_safe_items_repairs_and_reports(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            SanTTosFarmDB={known={}, sellList={[5005]=true}}
            update(); local shop=navcell(16); assert(math.floor(navcell(3)/128)%2==1); assert(shop%2==0)
            event('MERCHANT_SHOW')
            for i=1,12 do update() end
            assert(sold(1001), 'cinza'); assert(sold(3003), 'armadura branca'); assert(sold(5005), 'marcado')
            assert(not sold(4232), 'couro nunca'); assert(not sold(2002), 'verde nunca')
            assert(not sold(7005), 'faca de esfolar nunca'); assert(not sold(4540), 'comida nunca')
            assert(not sold(6256), 'vara de pesca nunca')
            assert(repaired)
            shop=navcell(16)
            assert(shop%2==1, 'janela aberta'); assert(math.floor(shop/4)%2==1, 'venda concluída')
            assert(math.floor(shop/16)%2==1, 'venda automática ligada'); assert(math.floor(shop/65536)==1, 'contador')
            assert(printed[#printed]:find('vendeu 3 itens'))
            event('MERCHANT_CLOSED'); update(); assert(navcell(16)%2==0)""")

    def test_wide_rule_sells_useless_whites_and_keeps_valuables(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            bag={{id=7001,q=1},{id=2589,q=1},{id=8001,q=1},{id=6948,q=1},{id=9001,q=1},{id=9002,q=1},{id=9003,q=1},{id=9004,q=2}}
            items={[7001]={price=4,class=7,sub=8},[2589]={price=13,class=7,sub=0},[8001]={price=9,class=7,sub=0},
                [6948]={price=0,class=15,sub=0},[9001]={price=6,class=15,sub=4},[9002]={price=8,class=7,sub=1},
                [9003]={price=3,class=7,sub=0},[9004]={price=900,class=4,sub=2}}
            SanTTosFarmDB={known={}, yield={[3415]={kills=1,skins=1,body={},skin={[8001]=1},names={}}}, keepList={[9003]=true}}
            event('MERCHANT_SHOW'); for i=1,12 do update() end
            assert(sold(7001), 'carne branca'); assert(sold(9002), 'partes')
            assert(not sold(2589), 'tecido fica'); assert(not sold(8001), 'saiu de esfola: couro')
            assert(not sold(6948), 'pedra de regresso'); assert(not sold(9001), 'diversos')
            assert(not sold(9003), 'lista nunca vender'); assert(not sold(9004), 'verde fica por padrão')""")

    def test_bank_deposits_leather_cloth_and_marked_items(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            bag={{id=4232,q=1},{id=2589,q=1},{id=1001,q=0},{id=4540,q=1},{id=5005,q=1}}
            SanTTosFarmDB={known={}, bankList={[5005]=true}}
            C_Container.GetContainerNumFreeSlots=function(b) if b==-1 then return 24 end; return 4 end
            SanTTosFarm_BankArm(); event('BANKFRAME_OPENED'); for i=1,12 do update() end
            assert(sold(4232), 'couro guardado'); assert(sold(2589), 'tecido guardado'); assert(sold(5005), 'marcado')
            assert(not sold(1001), 'cinza não vai ao banco'); assert(not sold(4540), 'comida fica na bolsa')
            local state=math.floor(navcell(12)/65536)
            assert(state%2==1, 'banco aberto'); assert(math.floor(state/4)%2==1, 'guardado')
            assert(math.floor(state/8)%2==0, 'não está cheio'); assert(math.floor(state/32)==1, 'contador')""")

    def test_bank_opened_by_hand_keeps_the_leather(self):
        """14/12: banco desligado no app, mas abrir o banco guardava o couro. Só guarda se o app armou."""
        self.lua.run(self.NAV+self.VENDOR+"""
            bag={{id=4232,q=1},{id=2589,q=1}}
            C_Container.GetContainerNumFreeSlots=function(b) if b==-1 then return 24 end; return 4 end
            event('BANKFRAME_OPENED'); for i=1,12 do update() end
            assert(not sold(4232) and not sold(2589), 'aberto à mão: nada guardado')
            event('BANKFRAME_CLOSED')
            SanTTosFarm_BankArm(); now=now+100; event('BANKFRAME_OPENED'); for i=1,12 do update() end
            assert(not sold(4232), 'armado há mais de 90 s não vale')""")

    def test_old_bank_macro_gains_the_arm_line(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            macros={STFBanco='/targetexact Banqueira'}
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function GetMacroBody(i) return macros.STFBanco end
            function EditMacro(i,n,icon,body) macros[n]=body end
            update(); assert(macros.STFBanco=='/targetexact Banqueira', 'antes de entrar no mundo não mexe')
            event('PLAYER_ENTERING_WORLD'); now=now+9; update()
            assert(macros.STFBanco=='/targetexact Banqueira\\n/run SanTTosFarm_BankArm()', macros.STFBanco)""")

    def test_bank_full_is_reported(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            bag={{id=4232,q=1}}
            C_Container.GetContainerNumFreeSlots=function(b) if b==-1 or b>=5 then return 0 end; return 4 end
            SanTTosFarm_BankArm(); event('BANKFRAME_OPENED'); for i=1,12 do update() end
            assert(not sold(4232)); local state=math.floor(navcell(12)/65536)
            assert(math.floor(state/4)%2==1); assert(math.floor(state/8)%2==1, 'banco cheio')""")

    def test_vendor_works_without_global_getiteminfo(self):
        """22/11: o urso abria o vendedor e não vendia nada — cliente sem GetItemInfo global."""
        self.lua.run(self.NAV+self.VENDOR+"""
            GetItemInfo=nil
            C_Item={GetItemInfoInstant=function(id) local it=items[id]; if not it then return nil end
                return id,'t','s','',1,it.class,it.sub end}
            event('MERCHANT_SHOW'); for i=1,12 do update() end
            assert(sold(1001), 'cinza vendido mesmo sem preço conhecido'); assert(sold(3003), 'armadura branca')
            assert(not sold(4232), 'couro nunca'); assert(not sold(4540), 'comida nunca')
            assert(math.floor(navcell(16)/32)%8==2, 'conta 2 vendidos no pacote')""")

    def test_diagnostic_command_counts_items(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            SlashCmdList.SANTTOSFARM('diagnostico')
            local all=table.concat(printed, '\\n')
            assert(all:find('8 itens nas bolsas, 2 seriam vendidos, 1 são couro'), all)
            assert(all:find('fica: item 2002 %(2002%) — qualidade 2'), all)
            assert(all:find('fica: item 7005 %(7005%) — ferramenta/pedra'), all)
            assert(all:find('fica: item 4540 %(4540%) — branco protegido %(classe 0/0%)'), all)""")

    def test_craft_ignores_stale_open_flag_when_window_is_hidden(self):
        """08/12: o aviso de janela aberta ficava ligado e o app achava a Couraria aberta."""
        self.lua.run(self.NAV+self.VENDOR+"""
            bag={{id=2934,q=1,n=7},{id=2318,q=1,n=2}}
            C_Container.GetContainerItemInfo=function(b,s) local it=bag[s]; if not it or it.sold then return nil end
                return {itemID=it.id, quality=it.q, hasNoValue=false, isLocked=false, stackCount=it.n} end
            macros={}; bindings={}; crafted={}; clock=100; closed=false
            function GetTime() return clock end
            function InCombatLockdown() return false end
            function GetSpellInfo(id) if id==2108 then return 'Couraria' end end
            function IsPlayerSpell(id) return id==2108 end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function CreateMacro(n,icon,body) macros[n]=body; return 1 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetBindingAction(k) return bindings[k] or '' end
            function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
            function SaveBindings() end
            local old=GetBindingKey
            function GetBindingKey(a) for k,v in pairs(bindings) do if v==a then return k end end; return old(a) end
            function GetNumTradeSkills() return 2 end
            function GetTradeSkillItemLink(i) return i==2 and '|Hitem:2318:0|h[Couro Leve]|h' or '|Hitem:5957:0|h' end
            function DoTradeSkill(i,n) table.insert(crafted,{i,n}) end
            function CloseTradeSkill() closed=true end
            SlashCmdList.SANTTOSFARM('couro')
            TradeSkillFrame={shown=false, IsShown=function(self) return self.shown end}
            event('TRADE_SKILL_SHOW'); update()
            assert(math.floor(navcell(15)/16)%2==0, 'quadro escondido: fechada mesmo com o evento')
            assert(macros.STFCouro=='/cast Couraria', 'macro volta a abrir a janela: '..macros.STFCouro)
            SanTTosFarm_Craft(); assert(#crafted==0, 'não tenta fabricar com a janela fechada')
            TradeSkillFrame.shown=true; update()
            assert(math.floor(navcell(15)/16)%2==1, 'quadro aberto'); assert(macros.STFCouro=='/cancelform\\n/run SanTTosFarm_Craft()', macros.STFCouro)
            SanTTosFarm_Craft(); assert(crafted[1][2]==2, 'fabrica 2')""")

    def test_craft_light_leather_with_macro_toggle(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            bag={{id=2934,q=1,n=7},{id=2318,q=1,n=2}}
            C_Container.GetContainerItemInfo=function(b,s) local it=bag[s]; if not it or it.sold then return nil end
                return {itemID=it.id, quality=it.q, hasNoValue=false, isLocked=false, stackCount=it.n} end
            macros={}; bindings={}; crafted={}; clock=100; closed=false
            function GetTime() return clock end
            function InCombatLockdown() return false end
            function GetSpellInfo(id) if id==2108 then return 'Couraria' end end
            function IsPlayerSpell(id) return id==2108 end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function CreateMacro(n,icon,body) macros[n]=body; return 1 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetBindingAction(k) return bindings[k] or '' end
            function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
            function SaveBindings() end
            local old=GetBindingKey
            function GetBindingKey(a) for k,v in pairs(bindings) do if v==a then return k end end; return old(a) end
            function GetNumTradeSkills() return 2 end
            function GetTradeSkillItemLink(i) return i==2 and '|Hitem:2318:0|h[Couro Leve]|h' or '|Hitem:5957:0|h' end
            function DoTradeSkill(i,n) table.insert(crafted,{i,n}) end
            function CloseTradeSkill() closed=true end
            SlashCmdList.SANTTOSFARM('couro')
            assert(macros.STFCouro=='/cast Couraria', macros.STFCouro)
            assert(bindings.F7=='MACRO STFCouro')
            update(); local v=navcell(15); assert(math.floor(v/256)%256==118, 'tecla F7 no pacote')
            assert(math.floor(v/16)%16==0, 'tem retalhos: nada a avisar')
            event('TRADE_SKILL_SHOW'); assert(macros.STFCouro=='/cancelform\\n/run SanTTosFarm_Craft()', macros.STFCouro)
            update(); assert(math.floor(navcell(15)/16)%2==1, 'janela aberta')
            SanTTosFarm_Craft(); assert(crafted[1][1]==2 and crafted[1][2]==2, 'receita certa, 2 vezes')
            bag[1].n=1; bag[2].n=4; clock=clock+2; event('UNIT_SPELLCAST_SUCCEEDED','player'); clock=clock+2
            update(); assert(closed, 'fecha a Couraria')
            v=navcell(15); assert(math.floor(v/64)%2==1, 'fabricado'); assert(math.floor(v/65536)==1, 'contador')
            assert(math.floor(v/128)%2==1, 'agora não sobra retalho')
            local all=table.concat(printed,'\\n'); assert(all:find('fabricou 2 Light Leather'), all)
            event('TRADE_SKILL_CLOSE'); assert(macros.STFCouro=='/cast Couraria')""")

    MAILSTUB = """
        macros={}; bindings={}; sent={}; attached={}; cursor=nil; closedMail=false
        function InCombatLockdown() return false end
        function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
        function CreateMacro(n,icon,body) macros[n]=body; return 1 end
        function EditMacro(i,n,icon,body) macros[n]=body end
        function GetBindingAction(k) return bindings[k] or '' end
        function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
        function SaveBindings() end
        local old=GetBindingKey
        function GetBindingKey(a) for k,v in pairs(bindings) do if v==a then return k end end; return old(a) end
        C_Container.PickupContainerItem=function(b,s) cursor=s end
        function ClickSendMailItemButton(i) attached[i]=bag[cursor].id; bag[cursor].sold=true end
        function SendMail(to,subject,body) table.insert(sent,{to=to,n=#attached}) end
        function CloseMail() closedMail=true end
    """

    def test_mail_sends_leather_and_cloth_to_alt(self):
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            bag={{id=4232,q=1},{id=2589,q=1},{id=1001,q=0},{id=2318,q=1}}
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            assert(macros.STFCorreio:find('/cleartarget')); assert(bindings.F7=='MACRO STFCorreio')
            update(); local v=navcell(14); assert(math.floor(v/256)%256==118, 'tecla no pacote')
            event('MAIL_SHOW'); assert(macros.STFCorreio=='/run SanTTosFarm_Mail()')
            update(); assert(math.floor(navcell(14)/16)%2==1, 'correio aberto')
            SanTTosFarm_Mail()
            assert(sent[1].to=='Santozza Gorn' and sent[1].n==3, 'couro, tecido e Light Leather')
            for _,id in ipairs(attached) do assert(id~=1001, 'cinza não vai') end
            event('MAIL_SEND_SUCCESS'); update()
            v=navcell(14); assert(math.floor(v/64)%2==1, 'enviado'); assert(math.floor(v/65536)==1)
            assert(closedMail)
            event('MAIL_CLOSED'); assert(macros.STFCorreio:find('/cleartarget'))""")

    def test_mail_retries_with_hyphen_when_space_name_fails(self):
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            bag={{id=4232,q=1}}
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            event('MAIL_SHOW'); SanTTosFarm_Mail(); assert(sent[1].to=='Santozza Gorn')
            event('MAIL_FAILED'); update()
            assert(math.floor(navcell(14)/128)%2==0, 'ainda não é erro'); assert(math.floor(navcell(14)/65536)==1)
            SanTTosFarm_Mail(); assert(sent[2].to=='Santozza-Gorn' and #sent==2)
            event('MAIL_SEND_SUCCESS'); update(); assert(math.floor(navcell(14)/64)%2==1, 'enviado')
            assert(printed[#printed]:find('Santozza%-Gorn'))""")

    def test_unanswered_send_is_released_and_resent_without_reattaching(self):
        """12/12: o 2º envio ficou sem resposta e travou o correio (parado 15 s, não voltou ao farm)."""
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            bag={{id=4232,q=1},{id=2318,q=1}}
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            event('MAIL_SHOW'); update(); SanTTosFarm_Mail(); assert(#sent==1)
            local n=#attached
            function GetSendMailItem(i) if i==1 then return 'Couro' end end   -- itens continuam anexados
            update(); assert(math.floor(navcell(14)/32)%2==1, 'enviando')
            local seq=math.floor(navcell(14)/65536)
            now=now+9; update()
            assert(math.floor(navcell(14)/32)%2==0, 'solta o envio'); assert(math.floor(navcell(14)/65536)==seq+1)
            SanTTosFarm_Mail(); assert(#sent==2 and #attached==n, 'reenvia sem anexar por cima')
            event('MAIL_SEND_SUCCESS'); update(); assert(math.floor(navcell(14)/64)%2==1, 'enviado')""")

    def test_mail_closes_box_between_batches_until_leather_runs_out(self):
        """13/12: sugestão do usuário: depois de cada envio, fechar a caixa, abrir de novo e enviar até esgotar."""
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            bag={}; for i=1,14 do bag[i]={id=4232,q=1} end
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            event('MAIL_SHOW'); update(); SanTTosFarm_Mail(); assert(sent[1].n==12, sent[1].n)
            local seq=math.floor(navcell(14)/65536)
            closedMail=false; event('MAIL_SEND_SUCCESS')
            assert(closedMail, 'fecha a caixa'); event('MAIL_CLOSED'); update()
            local v=navcell(14)
            assert(math.floor(v/65536)==seq+1 and math.floor(v/64)%2==0, 'lote confirmado, ainda não terminou')
            attached={}
            event('MAIL_SHOW'); update(); SanTTosFarm_Mail(); assert(sent[2].n==2, sent[2].n)
            event('MAIL_SEND_SUCCESS'); update(); assert(math.floor(navcell(14)/64)%2==1, 'terminou')""")

    def test_craft_macro_leaves_cat_form_then_casts_cat_form_back(self):
        """14/12: em forma animal a Couraria abre mas não fabrica. 16/12: volta para Felino, nunca urso."""
        self.lua.run(self.NAV+self.VENDOR+"""
            macros={STFCouro='/cast Couraria'}; form=3
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function GetMacroBody(i) return macros.STFCouro end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetShapeshiftForm() return form end
            function GetShapeshiftFormInfo(i) return 'icone', true, true, 768 end
            local names={[2108]='Couraria', [5487]='Forma de Urso', [768]='Forma de Felino'}
            function GetSpellInfo(id) return names[id] end
            function IsPlayerSpell(id) return names[id] ~= nil end
            function GetNumTradeSkills() return 1 end
            function GetTradeSkillItemLink() return 'item:2318' end
            crafted=0; function DoTradeSkill(i,n) crafted=n end
            bag={{id=2934,q=1},{id=2934,q=1},{id=2934,q=1}}
            update(); assert(math.floor(cell(27)/8388608)%2==1, 'informa forma animal')
            event('TRADE_SKILL_SHOW'); update()
            assert(macros.STFCouro=='/cancelform\\n/run SanTTosFarm_Craft()', macros.STFCouro)
            form=0; SanTTosFarm_Craft(); assert(crafted==1)
            update(); assert(math.floor(cell(27)/8388608)%2==0, 'forma humana')
            now=now+10; update(); event('TRADE_SKILL_CLOSE'); update()
            assert(macros.STFCouro=='/cast Forma de Felino', 'volta ao gato: '..macros.STFCouro)
            form=3; update()
            assert(macros.STFCouro=='/cast Couraria', 'em forma de novo: '..macros.STFCouro)""")

    def test_reports_mana_for_the_mana_potion(self):
        """27/12: poção de mana. A mana vai no campo do saque automático (bits 8 a 15, % + 1)."""
        self.lua.run("""
            mana, ptype = 300, 0
            function UnitPowerMax(u, t) return t==0 and 1000 or 100 end
            function UnitPower(u, t) if t==0 then return mana end; return 50 end
            function UnitPowerType() return ptype end
            update(); local v=cell(31)
            assert(math.floor(v/256)==31, 'mana 30% => 31: '..v)
            mana, ptype = 0, 3; update()
            assert(math.floor(cell(31)/256)==0, 'em forma sem mana informada: desconhecida')
            mana = 1000; update(); assert(math.floor(cell(31)/256)==101)""")

    def test_scan_macro_tries_several_names_and_learns_local_mobs(self):
        """27/12: um toque procura vários nomes; bicho esfolável visto no alvo entra na lista."""
        self.lua.run("""
            macros={}; bindings={}
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function CreateMacro(n,icon,body) macros[n]=body; return 1 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetMacroBody(i) return macros.STFCorpo end
            function GetBindingAction(k) return bindings[k] or '' end
            function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
            function SaveBindings() end
            function GetCurrentBindingSet() return 1 end
            SanTTosFarmDB={known={}, skinMobs={['Cave Yeti']=100}, yield={[2249]={name='Ferocious Yeti', skins=3}}}
            event('PLAYER_ENTERING_WORLD'); now=now+9
            guid='Creature-0-1-2-3-2249-00000000AA'; dead=false
            local real=UnitName; function UnitName(u) if u=='target' then return 'Ferocious Yeti' end; return real and real(u) end
            function UnitCanAttack() return true end
            update()
            assert(SanTTosFarmDB.skinMobs['Ferocious Yeti'], 'aprendeu o nome visto no alvo')
            local body=macros.STFCorpo
            assert(body:find('Ferocious Yeti\\n/cleartarget %[nodead%]') and body:find('Cave Yeti\\n/cleartarget %[nodead%]'), body)
            assert(body:find('^/cleartarget %[dead%]\\n/target %[@softinteract,dead%] softinteract\\n/targetexact %[noexists%] '), body)
            assert(body:sub(-25)=='/run SanTTosFarm_Corpse()', body)
            for i=1,12 do SanTTosFarmDB.skinMobs['Bicho Comprido Numero '..i]=200+i end
            now=now+1; update(); assert(#macros.STFCorpo<=255, #macros.STFCorpo)""")

    def test_interact_key_highlights_corpses_only_while_patrolling(self):
        """31/12: Tecla de interação ligada na patrulha para achar o corpo ao lado; desliga com alvo vivo."""
        self.lua.run("""
            macros={}; bindings={}; cvars={SoftTargetInteract='0'}
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function CreateMacro(n,icon,body) macros[n]=body; return 1 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetMacroBody(i) return macros.STFCorpo end
            function GetBindingAction(k) return bindings[k] or '' end
            function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
            function SaveBindings() end
            function GetCurrentBindingSet() return 1 end
            local old=GetBindingKey
            function GetBindingKey(a) for k,v in pairs(bindings) do if v==a then return k end end; return old(a) end
            function GetCVar(n) return cvars[n] end
            function SetCVar(n,v) cvars[n]=v end
            C_CVar=nil
            SanTTosFarmDB={known={}, skinMobs={['Cave Yeti']=100}}
            softDead=false; softExists=false
            function UnitExists(u) if u=='softinteract' then return softExists end; if u=='target' then return guid~=nil end; return true end
            local realDead=UnitIsDeadOrGhost
            function UnitIsDeadOrGhost(u) if u=='softinteract' then return softDead end; return realDead(u) end
            guid=nil; speed=7
            function GetUnitSpeed(u) return speed end
            event('PLAYER_ENTERING_WORLD'); now=now+9; update(); now=now+1; update()
            assert(cvars.SoftTargetInteract=='3', 'ligada na patrulha: '..tostring(cvars.SoftTargetInteract))
            speed=0; update(); assert(cvars.SoftTargetInteract=='0', 'parado desliga (esfolando, descansando)')
            speed=7; update(); assert(cvars.SoftTargetInteract=='3')
            softExists=true; softDead=true; update()
            assert(math.floor(cell(31)/65536)%2==1, 'corpo ao lado')
            guid='Creature-0-1-2-3-2248-00000000AA'; dead=false; update()
            assert(cvars.SoftTargetInteract=='0', 'alvo vivo desliga')
            dead=true; update()
            assert(cvars.SoftTargetInteract=='3', 'alvo morto não atrapalha')""")

    def test_vendor_with_talk_window_opens_the_shop(self):
        """31/12: Ott (Brill) abre a conversa antes da loja; o addon escolhe "I would like to buy from you"."""
        self.lua.run("""
            picked=nil
            SanTTosFarmDB={known={}, vendor={vendorName='Ott', bankName='Banqueiro'}}
            npcName='Ott'
            local real=UnitName; function UnitName(u) if u=='npc' then return npcName end; return real and real(u) end
            C_GossipInfo={GetOptions=function() return {
                {gossipOptionID=11, name='Tell me about the Forsaken.', icon=132053},
                {gossipOptionID=22, name='I would like to buy from you.', icon=132060}} end,
                SelectOption=function(id) picked=id end}
            event('GOSSIP_SHOW'); assert(picked==22, 'opção de comprar: '..tostring(picked))
            picked=nil; npcName='Outro NPC'; event('GOSSIP_SHOW'); assert(picked==nil, 'NPC qualquer: não mexe')
            npcName='Banqueiro'
            C_GossipInfo.GetOptions=function() return {{gossipOptionID=5, name='I would like to check my deposit box.', icon=0}} end
            event('GOSSIP_SHOW'); assert(picked==5, 'banco: '..tostring(picked))""")

    def test_player_health_goes_in_the_click_to_move_field(self):
        """27/12: vida do personagem (% + 1) nos bits 8-15 do campo do clique para mover."""
        self.lua.run("""
            function UnitHealth(u) if u=='player' then return 570 end end
            function UnitHealthMax(u) if u=='player' then return 1000 end end
            update(); local v=cell(30); assert(math.floor(v/256)%256==58, 'vida '..v)
            function UnitHealth(u) return nil end
            update(); assert(math.floor(cell(30)/256)%256==0)""")

    def test_scan_macro_looks_for_corpses_of_already_skinned_mobs(self):
        """27/12: esfolar corpos que outros jogadores mataram: o STFCorpo procura pelos nomes já esfolados."""
        self.lua.run("""
            macros={}; bindings={}
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function CreateMacro(n,icon,body) macros[n]=body; return 1 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetMacroBody(i) return macros.STFCorpo end
            function GetBindingAction(k) return bindings[k] or '' end
            function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
            function SaveBindings() end
            function GetCurrentBindingSet() return 1 end
            local old=GetBindingKey
            function GetBindingKey(a) for k,v in pairs(bindings) do if v==a then return k end end; return old(a) end
            event('PLAYER_ENTERING_WORLD'); now=now+9; update()
            assert(macros.STFCorpo==nil, 'sem nomes conhecidos: não cria')
            guid='Creature-0-1-2-3-3122-00000000AA'; dead=true
            local real=UnitName; function UnitName(u) if u=='target' then return 'Javali' end; return real and real(u) end
            castGUID='s1'; event('UNIT_SPELLCAST_START','player','s1',8613); event('UNIT_SPELLCAST_SUCCEEDED','player','s1',8613)
            now=now+1; update()
            assert(macros.STFCorpo=='/cleartarget [dead]\\n/target [@softinteract,dead] softinteract\\n/targetexact [noexists] Javali\\n/cleartarget [nodead]\\n/run SanTTosFarm_Corpse()', tostring(macros.STFCorpo))
            assert(SanTTosFarmDB.skinMobs.Javali)
            local v=cell(31); assert(math.floor(v/131072)%2==1, 'pronto para procurar '..v)""")

    def test_mail_command_tolerates_case_and_extra_spaces(self):
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            SlashCmdList.SANTTOSFARM('  Correio   Santozza   Gorn ')
            assert(SanTTosFarmDB.vendor.mailTo=='Santozza Gorn', tostring(SanTTosFarmDB.vendor.mailTo))
            assert(macros.STFCorreio:find('/cleartarget'))""")

    def test_service_key_falls_back_to_numpad_when_f_keys_are_taken(self):
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            for _,k in ipairs({'F6','F7','F9','F10','F11','F12'}) do bindings[k]='ALGO' end
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            assert(bindings.NUMPAD1=='MACRO STFCorreio')
            update(); assert(math.floor(navcell(14)/256)%256==97, 'VK do numpad 1')""")

    def test_mail_takes_leather_from_reagent_bag(self):
        """30/11: o couro estava na Woolen Reagent Bag (bolsa 5) e o correio enviou 0 itens."""
        self.lua.run("NUM_TOTAL_EQUIPPED_BAG_SLOTS=5\n"+self.NAV+self.VENDOR+self.MAILSTUB+"""
            bag={{id=1001,q=0}}; reagent={{id=4232,q=1},{id=2318,q=1}}
            C_Container.GetContainerNumSlots=function(b) if b==0 then return #bag elseif b==5 then return #reagent end; return 0 end
            C_Container.GetContainerItemInfo=function(b,s) local it=(b==5 and reagent or bag)[s]
                if not it or it.sold then return nil end
                return {itemID=it.id, quality=it.q, hasNoValue=false, isLocked=false} end
            C_Container.PickupContainerItem=function(b,s) cursor=(b==5 and reagent or bag)[s] end
            function ClickSendMailItemButton(i) attached[i]=cursor.id; cursor.sold=true end
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            event('MAIL_SHOW'); SanTTosFarm_Mail()
            assert(sent[1] and sent[1].n==2, 'couro da bolsa de reagentes vai no envio')""")

    def test_interact_key_only_on_at_the_mailbox(self):
        """01/12: com a Tecla de interação sempre ligada o F pegava o cadáver no meio da luta."""
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            cvars={SoftTargetInteract='3'}; clock=100
            function GetTime() return clock end
            function GetCVar(k) return cvars[k] end
            function SetCVar(k,v) cvars[k]=v end
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            assert(macros.STFCorreio:find('SanTTosFarm_MailPrep'), macros.STFCorreio)
            update(); clock=clock+16; update(); update()
            assert(cvars.SoftTargetInteract=='0', 'desliga fora do correio')
            cvars.SoftTargetInteract='3'; event('MAIL_SHOW'); clock=clock+30; update()
            assert(cvars.SoftTargetInteract=='3', 'fica ligada com o correio aberto')
            event('MAIL_CLOSED'); assert(cvars.SoftTargetInteract=='0', 'desliga ao fechar')""")

    def test_click_to_move_is_off_while_fishing_and_comes_back(self):
        """06/12: clique direito fora da boia com "Clique para mover" ligado fazia o personagem andar."""
        self.lua.run(self.NAV+"""
            cvars={autoInteract='1'}; clock=100
            function GetTime() return clock end
            function GetCVar(k) return cvars[k] end
            function SetCVar(k,v) cvars[k]=v end
            function InCombatLockdown() return false end
            event('UNIT_SPELLCAST_CHANNEL_START','player','cast-1',7620)
            assert(cvars.autoInteract=='0', 'desliga ao começar a pescar')
            event('UNIT_SPELLCAST_CHANNEL_STOP','player','cast-1',7620)
            clock=clock+10; update(); assert(cvars.autoInteract=='0', 'continua desligado entre um lançamento e outro')
            event('UNIT_SPELLCAST_CHANNEL_START','player','cast-2',7620)
            event('UNIT_SPELLCAST_CHANNEL_STOP','player','cast-2',7620)
            clock=clock+21; update(); assert(cvars.autoInteract=='1', 'religa 20 s depois da última pesca')
            cvars.autoInteract='0'
            event('UNIT_SPELLCAST_CHANNEL_START','player','cast-3',7620)
            clock=clock+30; event('UNIT_SPELLCAST_CHANNEL_STOP','player','cast-3',7620); clock=clock+25; update()
            assert(cvars.autoInteract=='0', 'quem já pescava sem Clique para mover continua sem')""")

    def test_mail_ignores_stale_open_flag_when_mailbox_is_closed(self):
        """10/12: o aviso de correio aberto ficava ligado; o app pulava a abertura e esperava 15 s."""
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            bag={{id=4232,q=1}}
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            MailFrame={shown=false, IsShown=function(self) return self.shown end}
            event('MAIL_SHOW'); update()
            assert(math.floor(navcell(14)/16)%2==0, 'quadro fechado: correio fechado mesmo com o evento')
            assert(macros.STFCorreio:find('/cleartarget'), 'macro volta a limpar o alvo')
            SanTTosFarm_Mail(); assert(#sent==0, 'não tenta enviar com a caixa fechada')
            MailFrame.shown=true; update()
            assert(math.floor(navcell(14)/16)%2==1, 'caixa aberta'); assert(macros.STFCorreio=='/run SanTTosFarm_Mail()')
            SanTTosFarm_Mail(); assert(sent[1] and sent[1].n==1, 'envia com a caixa aberta')""")

    def test_corpse_macro_targets_every_kill_by_name_and_reports_key_and_count(self):
        """10/12: com 3 mobs só 2 eram esfolados. O STFCorpo seleciona os demais pelo nome."""
        self.lua.run("""
            macros={}; bindings={F7='TOGGLEBAG'}
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function CreateMacro(n,icon,body) macros[n]=body; return 1 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetBindingAction(k) return bindings[k] or '' end
            function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
            function SaveBindings() end
            function GetCurrentBindingSet() return 1 end
            local old=GetBindingKey
            function GetBindingKey(a) for k,v in pairs(bindings) do if v==a then return k end end; return old(a) end
            local a,b,c='Creature-0-1-2-3-3273-00000000A1','Creature-0-1-2-3-3272-00000000B2','Creature-0-1-2-3-3272-00000000C3'
            -- 11/12: sem registro de combate. A lista vem de quem é visto atacando o Druida.
            local fighting=true; names={}; alive={}; attacks={}
            function UnitAffectingCombat(u) return u=='player' and fighting end
            function UnitIsDeadOrGhost(u) if u=='target' then return dead end; return false end
            function UnitName(u) return names[guid] end
            function UnitIsUnit(a,b) return a=='targettarget' and b=='player' and attacks[guid]==true end
            function UnitThreatSituation() return 0 end
            local function seen(g,name,attacking) guid=g; dead=false; names[g]=name; attacks[g]=attacking; update(); update(); update() end
            seen(a,'Rapinante',true); seen(b,'Pantera',true); seen(c,'Pantera',true)
            seen('Creature-0-1-2-3-9999-00000000D4','Alheio',false)   -- não atacou o Druida: fora da lista
            fighting=false; guid=nil
            now=now+1; update()
            update()
            assert(macros.STFCorpo=='/targetexact Rapinante\\n/cleartarget [nodead]\\n/run SanTTosFarm_Corpse()', macros.STFCorpo)
            assert(bindings.F6=='MACRO STFCorpo', 'tecla livre')
            local v=cell(27); assert(v%256==71 and math.floor(v/256)%256==117 and math.floor(v/65536)%16==3, v)
            guid='Creature-0-1-2-3-9999-00000000D4'; dead=true   -- o nome trouxe um corpo que não é nosso
            SanTTosFarm_Corpse(); update()
            assert(macros.STFCorpo=='/targetexact Pantera\\n/cleartarget [nodead]\\n/run SanTTosFarm_Corpse()', macros.STFCorpo)
            guid=b; SanTTosFarm_Corpse(); update()
            assert(macros.STFCorpo:find('Pantera'), 'corpo pendente: mantém o nome')
            C_TooltipInfo={GetUnit=function() return {lines={{leftText='Pantera'}}} end}
            event('LOOT_OPENED'); update()                        -- saqueado e sem esfola: sai
            assert(math.floor(cell(27)/65536)%16==2, cell(27))
            guid=a; castGUID='x'
            event('UNIT_SPELLCAST_START','player','x',8613)
            event('UNIT_SPELLCAST_SUCCEEDED','player','x',8613); update()   -- esfolado: sai
            assert(math.floor(cell(27)/65536)%16==1, cell(27))
            now=now+200; update(); assert(math.floor(cell(27)/65536)%16==0, 'expira')""")

    def test_blocked_action_names_function_and_last_addon_action(self):
        """10/12: aviso "bloqueado de uma ação da Blizzard" sem dizer qual. Agora o chat diz."""
        self.lua.run("""
            printed={}; function print(m) table.insert(printed, m) end
            macros={STFCorreio='x'}
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            update()
            event('ADDON_ACTION_FORBIDDEN','SanTTosFarmTelemetry','EditMacro()')
            event('ADDON_ACTION_FORBIDDEN','SanTTosFarmTelemetry','EditMacro()')
            event('ADDON_ACTION_FORBIDDEN','OutroAddon','CastSpellByName()')
            local shown=0; for _,m in ipairs(printed) do if m:find('barrou a função EditMacro') then shown=shown+1; last=m end end
            assert(shown==1, 'uma vez por função: '..shown)
            assert(last:find('Ignore'), last)
            assert(SanTTosFarmDB.blocked[1].fn=='EditMacro()' and #SanTTosFarmDB.blocked==2)
            SlashCmdList.SANTTOSFARM('diagnostico')
            local found=false; for _,m in ipairs(printed) do if m:find('bloqueio 1: EditMacro') then found=true end end
            assert(found)""")

    def test_macros_wait_after_entering_world_and_skip_unchanged_text(self):
        """10/12: aviso UNKNOWN() logo ao entrar. Macro só é mexido 8 s depois e se o texto mudar."""
        self.lua.run("""
            function GetMoney() return 1000 end
            macros={STFCorreio='/console SoftTargetInteract 3\\n/cleartarget'}; edits=0
            function InCombatLockdown() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function GetMacroBody(i) return macros.STFCorreio end
            function EditMacro(i,n,icon,body) macros[n]=body; edits=edits+1 end
            MailFrame={shown=true, IsShown=function(self) return self.shown end}
            event('PLAYER_ENTERING_WORLD')
            for i=1,20 do update() end
            assert(edits==0, 'nada nos primeiros segundos: '..edits)
            now=now+8; update()
            assert(edits==1 and macros.STFCorreio=='/run SanTTosFarm_Mail()', 'depois edita: '..edits)
            MailFrame.shown=false; update(); assert(edits==2)
            for i=1,5 do update() end; assert(edits==2, 'sem edição repetida')""")

    def test_mail_prep_arms_interact_key_and_reports_highlighted_mailbox(self):
        """11/12: o /console do macro deixava a Tecla de interação em 0. Agora o addon liga e informa o destaque."""
        self.lua.run("""
            cvars={}
            function SetCVar(k,v) cvars[k]=v end
            function GetCVar(k) return cvars[k] or '0' end
            function InCombatLockdown() return false end
            soft=nil; local oldName=UnitName
            function UnitName(u) if u=='softinteract' then return soft end; return oldName and oldName(u) end
            update(); local v=cell(27)
            assert(math.floor(v/4194304)%2==1 and math.floor(v/1048576)%2==0, 'informa: nada destacado '..v)
            SanTTosFarm_MailPrep(); assert(cvars.SoftTargetInteract=='3')
            soft='Caixa de Correio'; update(); v=cell(27)
            assert(math.floor(v/1048576)%2==1 and math.floor(v/2097152)%2==1, 'caixa destacada '..v)
            soft='Fogueira'; update(); v=cell(27)
            assert(math.floor(v/1048576)%2==1 and math.floor(v/2097152)%2==0, 'outro objeto '..v)""")

    def test_mail_without_name_reports_error(self):
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            bag={{id=4232,q=1}}
            event('MAIL_SHOW'); SanTTosFarm_Mail(); update()
            assert(math.floor(navcell(14)/128)%2==1, 'erro sem nome')""")

    def test_vendor_blocked_by_game_is_reported(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            event('MERCHANT_SHOW'); event('ADDON_ACTION_BLOCKED','SanTTosFarmTelemetry','UseContainerItem')
            update(); assert(math.floor(navcell(16)/8)%2==1)""")

    def test_vendor_macro_setup_binds_free_key_and_reports_it(self):
        self.lua.run(self.NAV+self.VENDOR+"""
            macros={}; bindings={F7='TOGGLEBAG'}
            function InCombatLockdown() return false end
            function UnitName() return 'Barg' end
            function UnitCanAttack() return false end
            function GetMacroIndexByName(n) return macros[n] and 1 or 0 end
            function CreateMacro(n,icon,body) macros[n]=body; return 1 end
            function EditMacro(i,n,icon,body) macros[n]=body end
            function GetBindingAction(k) return bindings[k] or '' end
            function SetBindingMacro(k,n) bindings[k]='MACRO '..n end
            function SaveBindings() end
            local old=GetBindingKey
            function GetBindingKey(a) for k,v in pairs(bindings) do if v==a then return k end end; return old(a) end
            SlashCmdList.SANTTOSFARM('vendedor')
            assert(macros.STFVendedor=='/targetexact Barg')
            assert(bindings.F6=='MACRO STFVendedor', 'F7 ocupada: usa F6')
            update(); assert(math.floor(navcell(16)/256)%256==117)""")

    def test_nav_row_tells_what_is_under_the_mouse(self):
        # 0.7.16 (pesca): boia de pesca pelo nome no tooltip; jogador/NPC pela unidade "mouseover".
        self.lua.run(self.NAV+"""
            local shown, name, mouseUnit = false, nil, false
            GameTooltip={IsShown=function() return shown end}
            GameTooltipTextLeft1={GetText=function() return name end}
            local oldExists=UnitExists
            function UnitExists(u) if u=='mouseover' then return mouseUnit end; return oldExists(u) end
            update(); local caps, flags = navcell(3), navcell(4)
            assert(math.floor(caps/16)%2==1); assert(math.floor(flags/4)%4==0)
            shown, name = true, 'Fishing Bobber'; update()
            assert(math.floor(navcell(4)/4)%2==1); assert(math.floor(navcell(4)/8)%2==0)
            mouseUnit = true; update()
            assert(math.floor(navcell(4)/8)%2==1); assert(math.floor(navcell(4)/4)%2==0)
            mouseUnit, name = false, 'Mailbox'; update()
            assert(math.floor(navcell(4)/4)%4==0)""")

    def test_nav_row_without_apis_reports_no_capabilities(self):
        self.lua.run(self.NAV+"""update(); assert(navcell(0)==0x534E56); assert(navcell(1)==1)
            assert(navcell(3)==0 or navcell(3)==8)""")

    def test_nav_row_encodes_position_facing_and_movement_keys(self):
        self.lua.run(self.NAV+"""
            function UnitPosition() return -1234.5, 2500.25, 10, 0 end
            function GetPlayerFacing() return 1.5 end
            C_Map={GetBestMapForUnit=function() return 1411 end,
                   GetPlayerMapPosition=function() return {GetXY=function() return .25,.75 end} end}
            function CheckInteractDistance(u,i) return i==4 end
            function UnitIsGhost() return false end
            function UnitClassification() return 'elite' end
            local keys={MOVEFORWARD='W',TURNLEFT='A',TURNRIGHT='D',JUMP='SPACE'}
            local base=GetBindingKey
            function GetBindingKey(a) return keys[a] or base(a) end
            update()
            local caps=navcell(3)
            assert(caps%2==1 and math.floor(caps/2)%2==1 and math.floor(caps/4)%2==1)
            assert(navcell(5)==math.floor(2500.25*10+.5)+8388608)
            assert(navcell(6)==math.floor(-1234.5*10+.5)+8388608)
            assert(navcell(7)==1500000); assert(navcell(8)==1411)
            assert(navcell(9)==250000); assert(navcell(10)==750000)
            assert(navcell(11)==87+256*65+65536*68); assert(navcell(12)%256==32)
            assert(math.floor(navcell(3)/16)%2==0)  -- distância não é mais lida (bloqueada pelo WoW)
            assert(navcell(14)==1)""")

    def test_skin_loot_yield_is_recorded_per_npc_type(self):
        self.lua.run("""
            function GetNumLootItems() return 2 end
            function GetLootSlotLink(i) return ({'|cff9d9d9d|Hitem:2934::|h[Ruined Leather Scraps]|h|r','|Hitem:2318::|h[Light Leather]|h'})[i] end
            function GetLootSlotInfo(i) return nil, ({'Ruined Leather Scraps','Light Leather'})[i], i end
            event('UNIT_SPELLCAST_START','player','cast-1',8613)
            event('UNIT_SPELLCAST_SUCCEEDED','player','cast-1',8613)
            event('LOOT_OPENED')
            local y=SanTTosFarmDB.yield[3124]
            assert(y.skins==1); assert(y.skin[2318]==2); assert(y.skin[2934]==1)
            assert(y.names[2318]=='Light Leather')
            event('LOOT_CLOSED'); now=now+10; event('LOOT_OPENED')
            assert(y.kills==1); assert(y.body[2318]==2)""")

    def test_daily_ledger_counts_skins_loot_coin_sales_and_mail(self):
        self.lua.run(self.NAV+self.VENDOR+self.MAILSTUB+"""
            function date(f) return '2026-12-03' end
            function GetNumLootItems() return 1 end
            function GetLootSlotLink(i) return '|Hitem:2318::|h[Light Leather]|h' end
            function GetLootSlotInfo(i) return nil, 'Light Leather', 3 end
            event('PLAYER_ENTERING_WORLD')
            event('UNIT_SPELLCAST_START','player','cast-1',8613); event('UNIT_SPELLCAST_SUCCEEDED','player','cast-1',8613)
            event('LOOT_OPENED'); event('LOOT_CLOSED'); now=now+10
            money=money+57; event('PLAYER_MONEY')
            local d=SanTTosFarmDB.ledger['2026-12-03']
            assert(d.skins==1 and d.skin[2318]==3, 'couro da esfola'); assert(d.names[2318]=='Light Leather')
            assert(d.coin==57, 'moedas do saque: '..tostring(d.coin))
            event('MERCHANT_SHOW'); for i=1,12 do update() end
            assert(d.sold==42, 'vendido: '..tostring(d.sold)); assert(d.repair==250)
            assert(d.coin==57, 'venda não conta como moeda de saque')
            event('MERCHANT_CLOSED')
            bag={{id=4232,q=1}}
            SlashCmdList.SANTTOSFARM('correio Santozza Gorn')
            event('MAIL_SHOW'); SanTTosFarm_Mail(); event('MAIL_SEND_SUCCESS')
            assert(d.mails==1 and d.mailed[4232]==1 and d.postage==30)""")


if __name__=='__main__': unittest.main()


class NoBlockedCallsTests(unittest.TestCase):
    def test_addon_never_calls_functions_the_game_blocks(self):
        source = ADDON.read_text(encoding='utf-8')
        code = '\n'.join(line.split('--')[0] for line in source.splitlines())
        for name in ('CheckInteractDistance', 'IsItemInRange', 'TargetUnit', 'CastSpell', 'UseAction'):
            self.assertNotIn(name, code)
