"""Addon SanTTos Leilão: roda o Lua real com leilão, correio, macros e Auctionator de mentira."""
import ctypes
from pathlib import Path
import unittest

from tests.test_addon_lua import LuaRuntime

ADDON = Path(__file__).resolve().parents[1]/'addon'/'SanTTosLeilao'

STUB = r'''
local function objeto()
    local o = {scripts = {}, attrs = {}, shown = false}
    return setmetatable(o, {__index = function(t, k)
        if k == 'SetScript' then return function(self, n, f) self.scripts[n] = f end end
        if k == 'SetAttribute' then return function(self, n, v) self.attrs[n] = v end end
        if k == 'SetText' then return function(self, v) self.text = v end end
        if k == 'Show' then return function(self) self.shown = true end end
        if k == 'Hide' then return function(self) self.shown = false end end
        if k == 'SetColorTexture' then return function(self, r, g, b) self.cor = {r, g, b} end end
        if k == 'CreateTexture' or k == 'CreateFontString' then return function() return objeto() end end
        return function() end
    end})
end
frames = {}
function CreateFrame() local f = objeto(); table.insert(frames, f); return f end
UIParent = objeto(); SlashCmdList = {}; NUM_BAG_SLOTS = 4
function print(...) ultimoPrint = table.concat({...}, ' ') end
relogio = 100
function GetTime() return relogio end
combate = false
function InCombatLockdown() return combate end
function GetMoney() return 1000000 end
C_Spell = {GetSpellName = function(id) return ({[13262] = 'Desencantar', [7411] = 'Encantamento'})[id] end}
function GetProfessions() return 1 end
function GetProfessionInfo() return 'Encantamento', nil, 150, 300, nil, nil, 333 end
-- itemID -> {nome, qualidade, classe, subclasse, encaixe}
itens = {[100] = {'Botas Verdes', 2, 4, 2, 'INVTYPE_FEET'}, [200] = {'Espada Verde', 2, 2, 7, 'INVTYPE_WEAPON'},
         [300] = {'Capa Azul', 3, 4, 1, 'INVTYPE_CLOAK'}, [400] = {'Peixe', 1, 0, 0, ''},
         [500] = {'Elmo Alto', 2, 4, 4, 'INVTYPE_HEAD'}, [600] = {'Luvas Baixas', 2, 4, 2, 'INVTYPE_HAND'},
         [700] = {'Adaga Baixa', 2, 2, 15, 'INVTYPE_WEAPON'}, [800] = {'Machado Baixo', 2, 2, 0, 'INVTYPE_WEAPON'},
         [900] = {'Varinha Verde', 2, 2, 19, 'INVTYPE_RANGEDRIGHT'}, [901] = {'Camisa Verde', 2, 4, 0, 'INVTYPE_BODY'},
         [902] = {'Anel Verde', 2, 4, 0, 'INVTYPE_FINGER'}, [903] = {'Vara de Pescar', 2, 2, 20, 'INVTYPE_2HWEAPON'}}
C_Item = {GetItemInfo = function(id) local i = itens[id]; if i then return i[1], nil, i[2] end end,
          GetItemInfoInstant = function(id) local i = itens[id] or {}; return id, nil, nil, i[5], nil, i[3], i[4] end}
precos = {[11176] = 10000, [11175] = 30000, [11178] = 50000, [11177] = 40000, [16204] = 20000, [16203] = 60000,
          [14344] = 90000, [10938] = 3000, [10939] = 8000, [10940] = 1000}
Auctionator = {API = {v1 = {GetAuctionPriceByItemID = function(caller, id) assert(caller); return precos[id] end}}}
Enum = {AuctionHouseFilter = {UncommonQuality = 3, RareQuality = 4, EpicQuality = 5},
        ItemClass = {Armor = 4, Weapon = 2}, AuctionHouseSortOrder = {Price = 0}}
browse = {}; busca = {}; lances = {}; ahFechado = 0
C_AuctionHouse = {
    SendBrowseQuery = function(q) ultimaBusca = q end,
    GetBrowseResults = function() return browse end,
    HasFullBrowseResults = function() return true end,
    RequestMoreBrowseResults = function() end,
    SendSearchQuery = function(k) buscou = k end,
    GetNumItemSearchResults = function() return #busca end,
    GetItemSearchResultInfo = function(k, i) return busca[i] end,
    PlaceBid = function(id, valor) table.insert(lances, {id, valor}) end,
    CloseAuctionHouse = function() ahFechado = ahFechado + 1 end,
    GetNumCommoditySearchResults = function(id) return #(mercadorias[id] or {}) end,
    GetCommoditySearchResultInfo = function(id, i) return {unitPrice = mercadorias[id][i]} end,
}
mercadorias = {}
-- responde a conferência do preço dos materiais (sem resultado = fica o do Auctionator)
function conferir() for _ = 1, 3 do if ultimaBusca then return end; evento('COMMODITY_SEARCH_RESULTS_UPDATED', buscou.itemID) end end
dicas = {}
local function linhas(t) local r = {}; for _, x in ipairs(t or {}) do r[#r + 1] = {leftText = x} end; return {lines = r} end
C_TooltipInfo = {GetItemByID = function(id) return linhas(dicas[id]) end,
                 GetHyperlink = function(link) return linhas(dicas[link]) end}
bolsa = {}; livresNaBolsa = 10
C_Container = {GetContainerNumSlots = function(b) return b == 0 and 16 or 0 end,
               GetContainerItemID = function(b, s) if b == 0 then return bolsa[s] end end,
               GetContainerNumFreeSlots = function(b) return b == 0 and livresNaBolsa or 0, 0 end}
-- macros e atalhos
macros, atalhos = {}, {F7 = 'ALGO_DO_JOGADOR'}
function GetMacroIndexByName(n) for i, m in ipairs(macros) do if m.nome == n then return i end end return 0 end
function CreateMacro(n, icone, corpo) table.insert(macros, {nome = n, corpo = corpo}); return #macros end
function EditMacro(i, n, icone, corpo) macros[i].corpo = corpo end
function GetMacroBody(i) return macros[i] and macros[i].corpo end
function GetBindingKey(acao) for k, a in pairs(atalhos) do if a == acao then return k end end end
function GetBindingAction(k) return atalhos[k] or '' end
function SetBindingMacro(k, n) atalhos[k] = 'MACRO ' .. n end
function SaveBindings() end
function GetCurrentBindingSet() return 1 end
function corpo(n) local i = GetMacroIndexByName(n); return i > 0 and macros[i].corpo or nil end
alvo = 'Leiloeiro Bom'
function UnitName() return alvo end
function UnitCanAttack() return false end
cvars = {}
C_CVar = {SetCVar = function(k, v) cvars[k] = v end}
-- correio: lista de cartas {cod, itens = {itemID...}}
cartas = {}; correioFechado = 0
function GetInboxNumItems() return #cartas end
function GetInboxHeaderInfo(i) local c = cartas[i]; return nil, nil, 'Casa de Leilões', 'Leilão ganho', 0, c.cod or 0, 30, #c.itens > 0 end
function GetInboxItem(i, a) local id = cartas[i].itens[a]; if id then return 'item', id end end
function TakeInboxItem(i, a) local id = table.remove(cartas[i].itens, a); table.insert(bolsa, id) end
function CloseMail() correioFechado = correioFechado + 1 end
function evento(nome, ...) frames[#frames].scripts.OnEvent(frames[#frames], nome, ...) end
function bits(nome) return L.BITS[nome] end
function tem(nome) local v = L.valoresDaLinha(); return math.floor(v[4] / bits(nome)) % 2 == 1 end
'''


class LeilaoTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.run(STUB)
        self.lua.run((ADDON/'Leilao.lua').read_text(encoding='utf-8'))
        self.lua.run("evento('ADDON_LOADED', 'SanTTosLeilao'); L = SanTTosLeilao")

    def tearDown(self):
        self.lua.close()

    def global_text(self, name):
        self.lua.lib.lua_getglobal.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self.lua.lib.lua_getglobal(self.lua.state, name.encode())
        return self.lua.lib.lua_tolstring(self.lua.state, -1, None).decode()

    def test_manifest_matches_forever_and_loads_after_the_farm_addon(self):
        toc = (ADDON/'SanTTosLeilao.toc').read_text(encoding='utf-8').splitlines()
        self.assertIn('## Interface: 16001', toc)
        self.assertIn('## SavedVariables: SanTTosLeilaoDB', toc)
        self.assertIn('## OptionalDeps: Auctionator, SanTTosFarmTelemetry', toc)
        for line in toc:
            if line.strip() and not line.startswith('#'):
                self.assertTrue((ADDON/line.strip()).is_file())

    def test_disenchant_value_and_ceiling(self):
        self.lua.run('''
            local function p(id) return precos[id] end
            local v, pericia = L.valor(4, 2, 48, p)
            assert(v == math.floor(.75*1.5*10000 + .20*1.5*30000 + .05*50000), v)
            assert(pericia == 150)
            assert(L.valor(2, 2, 48, p) == math.floor(.20*1.5*10000 + .75*1.5*30000 + .05*50000))
            assert(L.valor(4, 3, 43, p) == 40000)
            assert(L.valor(0, 2, 48, p) == nil)
            assert(L.teto(100000, {margem = 25, lucro = 2000}) == math.floor(100000*.95*.75))
            assert(L.dinheiro(12345) == '1g 23s 45c'); assert(L.dinheiro(0) == '0c'); assert(L.dinheiro(500) == '5s')
        ''')

    def test_essence_is_for_weapons_and_dust_is_for_armor(self):
        self.lua.run('''
            local M = L.MATERIAIS
            local id, qtd = L.alvo('essencia', 2, 2, 12); assert(id == M.lmagic and qtd == 1)
            id = L.alvo('essencia', 2, 2, 18); assert(id == M.gmagic)
            assert(L.alvo('essencia', 2, 2, 22) == nil)     -- acima de 20 já não é Magic Essence
            assert(L.alvo('essencia', 4, 2, 12) == nil)     -- roupa no modo essência: não
            id, qtd = L.alvo('po', 4, 2, 22); assert(id == M.strange and qtd == 5)
            assert(L.alvo('po', 2, 2, 12) == nil)           -- arma no modo pó: não
            assert(L.alvo('po', 4, 3, 12) == nil)           -- azul não dá pó
        ''')

    def test_essence_mode_searches_weapons_cheaper_than_the_essence(self):
        self.lua.run('''
            assert(L.cfg.modo == 'essencia')
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            assert(#ultimaBusca.filters == 1 and #ultimaBusca.itemClassFilters == 1)
            assert(ultimaBusca.itemClassFilters[1].classID == 2)
            browse = {
                {itemKey = {itemID = 700, itemLevel = 12}, minPrice = 2500},    -- Lesser Magic custa 30s: compra
                {itemKey = {itemID = 800, itemLevel = 18}, minPrice = 7000},    -- Greater Magic custa 80s: compra
                {itemKey = {itemID = 800, itemLevel = 18}, minPrice = 9000},    -- mais caro que a Greater
                {itemKey = {itemID = 600, itemLevel = 12}, minPrice = 1},       -- roupa fica de fora
            }
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Machado Baixo') and L.linhas[1].text:find('ReadyCheck%-Ready'), L.linhas[1].text)
            assert(L.linhas[2].text:find('Adaga Baixa'), L.linhas[2].text)
            assert(L.linhas[3].text == '')
        ''')

    def test_dust_mode_searches_armor_cheaper_than_the_dust_it_gives(self):
        self.lua.run('''
            SanTTosLeilao_Modo('po')
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            assert(ultimaBusca.itemClassFilters[1].classID == 4)
            browse = {
                {itemKey = {itemID = 600, itemLevel = 12}, minPrice = 1400},    -- 1,5 Strange Dust = 15s: compra
                {itemKey = {itemID = 600, itemLevel = 12}, minPrice = 1600},    -- passou de 15s
                {itemKey = {itemID = 700, itemLevel = 12}, minPrice = 1},       -- arma fica de fora
            }
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Luvas Baixas'), L.linhas[1].text)
            assert(L.linhas[2].text == '')
        ''')

    def test_wands_fishing_poles_and_shirts_are_never_bought(self):
        self.lua.run('''
            assert(L.tipoDesencanta(2, 15, 'INVTYPE_WEAPON') and L.tipoDesencanta(2, 2, 'INVTYPE_RANGED'))
            assert(not L.tipoDesencanta(2, 19, 'INVTYPE_RANGEDRIGHT'))       -- varinha
            assert(not L.tipoDesencanta(2, 20, 'INVTYPE_2HWEAPON'))          -- vara de pescar
            assert(not L.tipoDesencanta(2, 14, 'INVTYPE_WEAPON'))            -- diversos
            assert(L.tipoDesencanta(4, 0, 'INVTYPE_FINGER') and L.tipoDesencanta(4, 6, 'INVTYPE_SHIELD'))
            assert(not L.tipoDesencanta(4, 0, 'INVTYPE_BODY') and not L.tipoDesencanta(4, 0, 'INVTYPE_TABARD'))
            assert(not L.tipoDesencanta(4, 0, 'INVTYPE_TRINKET') and not L.tipoDesencanta(0, 0, ''))
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            browse = {{itemKey = {itemID = 900, itemLevel = 12}, minPrice = 1},
                      {itemKey = {itemID = 903, itemLevel = 12}, minPrice = 1},
                      {itemKey = {itemID = 700, itemLevel = 12}, minPrice = 2000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Adaga Baixa') and L.linhas[2].text == '', L.linhas[1].text)
            SanTTosLeilao_Modo('po'); L.procurar()
            browse = {{itemKey = {itemID = 901, itemLevel = 12}, minPrice = 1},
                      {itemKey = {itemID = 902, itemLevel = 12}, minPrice = 1000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Anel Verde') and L.linhas[2].text == '', L.linhas[1].text)
        ''')

    def test_two_failed_casts_on_the_same_item_mark_it_as_not_disenchantable(self):
        self.lua.run('''
            SanTTosLeilaoDB.paraDesencantar[800] = 1
            bolsa = {[1] = 800}
            evento('PLAYER_LOGIN'); relogio = relogio + 10
            SlashCmdList.SANTTOSLEILAO('leiloeiro')
            evento('UNIT_SPELLCAST_FAILED', 'player', 'x', 13262)
            assert(not SanTTosLeilaoDB.naoDesencanta[800])
            evento('UNIT_SPELLCAST_FAILED', 'player', 'x', 13262)
            assert(SanTTosLeilaoDB.naoDesencanta[800] and SanTTosLeilaoDB.paraDesencantar[800] == nil)
            assert(corpo('STFLeilao'):find('SanTTosLeilao_Passo'))       -- não fica tentando de novo
        ''')

    def test_game_refusal_is_learned_and_never_bought_again(self):
        self.lua.run('''
            SPELL_FAILED_CANT_BE_DISENCHANTED = 'Item cannot be disenchanted'
            SanTTosLeilaoDB.paraDesencantar[700] = 1
            bolsa = {[2] = 700}
            evento('PLAYER_LOGIN'); relogio = relogio + 10
            alvo = 'Leiloeiro Bom'; SlashCmdList.SANTTOSLEILAO('leiloeiro')
            assert(corpo('STFLeilao') == '/cast Desencantar\\n/use 0 2', corpo('STFLeilao'))
            evento('UI_ERROR_MESSAGE', 51, 'Item cannot be disenchanted')
            assert(SanTTosLeilaoDB.naoDesencanta[700] and SanTTosLeilaoDB.paraDesencantar[700] == nil)
            assert(corpo('STFLeilao'):find('SanTTosLeilao_Passo'))
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            browse = {{itemKey = {itemID = 700, itemLevel = 12}, minPrice = 100}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text == '')
            -- o tooltip dizendo que não desencanta também tira da lista
            dicas[800] = {'Machado', 'Cannot be disenchanted'}
            L.procurar(); browse = {{itemKey = {itemID = 800, itemLevel = 12}, minPrice = 100}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text == '')
        ''')

    def test_macros_get_free_keys_and_choose_the_mode(self):
        self.lua.run('''
            evento('PLAYER_LOGIN'); relogio = relogio + 10
            SlashCmdList.SANTTOSLEILAO('leiloeiro')
            assert(SanTTosLeilaoDB.leiloeiro == 'Leiloeiro Bom')
            assert(corpo('STFLeilaoEss') == "/run SanTTosLeilao_Modo('essencia')\\n/targetexact Leiloeiro Bom")
            assert(corpo('STFLeilaoPo') == "/run SanTTosLeilao_Modo('po')\\n/targetexact Leiloeiro Bom")
            assert(atalhos.F7 == 'ALGO_DO_JOGADOR')                  -- não rouba tecla ocupada
            assert(atalhos.F6 == 'MACRO STFLeilao' and atalhos.F9 == 'MACRO STFLeilaoEss' and atalhos.F10 == 'MACRO STFLeilaoPo')
            local v = L.valoresDaLinha()
            assert(v[5] == 117 and v[6] == 120 and v[7] == 121, v[5] .. ' ' .. v[6] .. ' ' .. v[7])
            assert(tem('MACROS') and not tem('SEM_LEILOEIRO'))
            SanTTosLeilao_Modo('po'); assert(L.cfg.modo == 'po' and SanTTosLeilaoDB.cfg.modo == 'po')
        ''')

    def test_one_key_buys_a_whole_round_then_closes_the_auction_house(self):
        self.lua.run('''
            evento('AUCTION_HOUSE_SHOW')
            SanTTosLeilao_Passo(); conferir()                          -- confere o preço e procura
            assert(ultimaBusca and tem('PROCURANDO') and tem('AH'))
            browse = {{itemKey = {itemID = 700, itemLevel = 12}, minPrice = 2000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            SanTTosLeilao_Passo()                                      -- confere
            assert(buscou.itemID == 700 and tem('CONFERINDO'))
            busca = {{auctionID = 1, buyoutAmount = 2000, quantity = 1}, {auctionID = 2, buyoutAmount = 2500, quantity = 1}}
            evento('ITEM_SEARCH_RESULTS_UPDATED', {itemID = 700, itemLevel = 12})
            assert(tem('ARMADO'))
            SanTTosLeilao_Passo(); SanTTosLeilao_Passo()               -- compra os dois
            assert(#lances == 2 and lances[2][1] == 2)
            assert(tem('RODADA_FIM'))
            local v = L.valoresDaLinha(); assert(v[10] == 2 and v[16] == 2, v[16])   -- 2 comprados, 2 no correio
            SanTTosLeilao_Passo()                                      -- rodada acabou: fecha o leilão
            assert(ahFechado == 1)
        ''')

    def test_mailbox_takes_only_what_was_bought_then_disenchants(self):
        self.lua.run('''
            evento('PLAYER_LOGIN'); relogio = relogio + 10
            SlashCmdList.SANTTOSLEILAO('leiloeiro')
            SanTTosLeilaoDB.paraDesencantar[700] = 2
            cartas = {{itens = {999}}, {itens = {700}}, {itens = {700}, cod = 500}, {itens = {700}}}
            SanTTosLeilao_Passo()                                      -- longe de tudo: liga a Tecla de interação
            assert(cvars.SoftTargetInteract == '3')
            evento('MAIL_SHOW')
            assert(corpo('STFLeilao'):find('SanTTosLeilao_Passo'))
            SanTTosLeilao_Passo(); SanTTosLeilao_Passo()
            assert(#bolsa == 2 and #cartas[1].itens == 1 and #cartas[3].itens == 1)   -- não pega a dele nem a com cobrança
            SanTTosLeilao_Passo()
            assert(correioFechado == 1 and tem('CORREIO_FIM'))
            evento('MAIL_CLOSED')
            assert(cvars.SoftTargetInteract == '0')
            assert(corpo('STFLeilao') == '/cast Desencantar\\n/use 0 1', corpo('STFLeilao'))
            assert(L.valoresDaLinha()[15] == 1 and L.valoresDaLinha()[8] == 2)
            evento('UNIT_SPELLCAST_SUCCEEDED', 'player', 'x', 13262)
            table.remove(bolsa, 1); evento('BAG_UPDATE_DELAYED')
            assert(corpo('STFLeilao') == '/cast Desencantar\\n/use 0 1')
            evento('UNIT_SPELLCAST_SUCCEEDED', 'player', 'x', 13262)
            table.remove(bolsa, 1); evento('BAG_UPDATE_DELAYED')
            assert(corpo('STFLeilao'):find('SanTTosLeilao_Passo') and L.valoresDaLinha()[8] == 0)
        ''')

    def test_full_bags_stop_taking_and_close_the_mailbox(self):
        self.lua.run('''
            SanTTosLeilaoDB.paraDesencantar[700] = 1
            cartas = {{itens = {700}}}
            livresNaBolsa = 0
            evento('MAIL_SHOW'); SanTTosLeilao_Passo()
            assert(#bolsa == 0 and correioFechado == 1 and tem('CHEIO'))
        ''')

    def test_spending_limit_ends_the_round(self):
        self.lua.run('''
            SlashCmdList.SANTTOSLEILAO('gasto 0.1')                    -- 10 prata
            evento('AUCTION_HOUSE_SHOW'); SanTTosLeilao_Passo(); conferir()
            browse = {{itemKey = {itemID = 800, itemLevel = 18}, minPrice = 7000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            SanTTosLeilao_Passo()
            busca = {{auctionID = 7, buyoutAmount = 12000, quantity = 1}}
            busca[1].buyoutAmount = 7000
            evento('ITEM_SEARCH_RESULTS_UPDATED', {itemID = 800, itemLevel = 18})
            SanTTosLeilao_Passo()
            assert(#lances == 0 and tem('LIMITE') and tem('RODADA_FIM'))
        ''')

    def test_each_round_checks_the_current_material_price_first(self):
        self.lua.run('''
            local M = L.MATERIAIS
            mercadorias[M.lmagic] = {2500, 2000}                     -- agora a Lesser custa 20s (Auctionator: 30s)
            evento('AUCTION_HOUSE_SHOW'); SanTTosLeilao_Passo()
            assert(buscou.itemID == M.lmagic and ultimaBusca == nil and tem('PROCURANDO'))
            evento('COMMODITY_SEARCH_RESULTS_UPDATED', M.lmagic)
            assert(buscou.itemID == M.gmagic)
            relogio = relogio + 5; L.verificarConferencia()           -- a Greater não respondeu: segue
            assert(ultimaBusca and L.preco(M.lmagic) == 2000 and L.preco(M.gmagic) == 8000)
            browse = {{itemKey = {itemID = 700, itemLevel = 12}, minPrice = 2200},    -- abaixo de 30s, acima de 20s
                      {itemKey = {itemID = 800, itemLevel = 12}, minPrice = 1500}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Machado Baixo') and L.linhas[2].text == '', L.linhas[1].text)
            relogio = relogio + 1801                                  -- preço velho: volta ao Auctionator
            assert(L.preco(M.lmagic) == 3000)
        ''')

    def test_without_auctionator_it_explains_and_does_not_search(self):
        self.lua.run('''
            Auctionator = nil; ultimaBusca = nil
            evento('AUCTION_HOUSE_SHOW'); SanTTosLeilao_Passo(); conferir()
            assert(ultimaBusca == nil and tem('SEM_AUCTIONATOR'))
        ''')

    def test_strip_line_is_read_by_the_app(self):
        from PIL import Image, ImageDraw
        from prototype.leilao import decode_leilao, AH, ARMADO
        self.lua.run('''
            evento('AUCTION_HOUSE_SHOW'); SanTTosLeilao_Passo(); conferir()
            browse = {{itemKey = {itemID = 700, itemLevel = 12}, minPrice = 2000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED'); SanTTosLeilao_Passo()
            busca = {{auctionID = 1, buyoutAmount = 2000, quantity = 1}}
            evento('ITEM_SEARCH_RESULTS_UPDATED', {itemID = 700, itemLevel = 12})
            L.pintarLinha()
            cores = ''
            for _, c in ipairs(L.celulas) do
                cores = cores .. math.floor(c.cor[1]*15+.5) .. ':' .. math.floor(c.cor[2]*15+.5) .. ':' .. math.floor(c.cor[3]*15+.5) .. ','
            end
        ''')
        cells = [tuple(int(x)*17 for x in c.split(':')) for c in self.global_text('cores').split(',') if c]
        image = Image.new('RGB', (216, 30))
        draw = ImageDraw.Draw(image)
        for i in range(16):        # paleta da linha 1 da faixa principal
            draw.rectangle(((i+4)*6, 0, (i+4)*6+5, 5), fill=(i*17,)*3)
        for col, color in enumerate(cells):
            draw.rectangle((col*6, 24, col*6+5, 29), fill=color)
        lp = decode_leilao(image, (0, 0, 216, 18))
        self.assertTrue(lp.has(AH) and lp.has(ARMADO))
        self.assertEqual((lp.ofertas, lp.mode), (1, 'essencia'))


if __name__ == '__main__':
    unittest.main()
