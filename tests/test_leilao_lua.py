"""Addon SanTTos Leilão: roda o Lua real com o leilão e o Auctionator de mentira."""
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
        if k == 'CreateTexture' or k == 'CreateFontString' then return function() return objeto() end end
        return function() end
    end})
end
frames = {}
function CreateFrame() local f = objeto(); table.insert(frames, f); return f end
UIParent = objeto(); SlashCmdList = {}; NUM_BAG_SLOTS = 4
function print() end
function InCombatLockdown() return false end
function GetMoney() return 1000000 end
C_Spell = {GetSpellName = function(id) return ({[13262] = 'Desencantar', [7411] = 'Encantamento'})[id] end}
function GetProfessions() return 1 end
function GetProfessionInfo() return 'Encantamento', nil, 150, 300, nil, nil, 333 end
-- itemID -> {nome, qualidade, classe}
itens = {[100] = {'Botas Verdes', 2, 4}, [200] = {'Espada Verde', 2, 2}, [300] = {'Capa Azul', 3, 4},
         [400] = {'Peixe', 1, 0}, [500] = {'Elmo Alto', 2, 4},
         [600] = {'Luvas Baixas', 2, 4}, [700] = {'Adaga Baixa', 2, 2}}
C_Item = {GetItemInfo = function(id) local i = itens[id]; if i then return i[1], nil, i[2] end end,
          GetItemInfoInstant = function(id) local i = itens[id]; return id, nil, nil, nil, nil, i and i[3] end}
precos = {[11176] = 10000, [11175] = 30000, [11178] = 50000, [11177] = 40000, [16204] = 20000, [16203] = 60000,
          [14344] = 90000, [10938] = 3000, [10939] = 8000}
Auctionator = {API = {v1 = {GetAuctionPriceByItemID = function(caller, id) assert(caller); return precos[id] end}}}
Enum = {AuctionHouseFilter = {UncommonQuality = 3, RareQuality = 4, EpicQuality = 5},
        ItemClass = {Armor = 4, Weapon = 2}, AuctionHouseSortOrder = {Price = 0}}
browse = {}; busca = {}; lances = {}
C_AuctionHouse = {
    SendBrowseQuery = function(q) ultimaBusca = q end,
    GetBrowseResults = function() return browse end,
    HasFullBrowseResults = function() return true end,
    RequestMoreBrowseResults = function() end,
    SendSearchQuery = function(k) buscou = k end,
    GetNumItemSearchResults = function() return #busca end,
    GetItemSearchResultInfo = function(k, i) return busca[i] end,
    PlaceBid = function(id, valor) table.insert(lances, {id, valor}) end,
}
ITEM_DISENCHANT_NOT_DISENCHANTABLE = 'Cannot be disenchanted'
ITEM_DISENCHANT_ANY_SKILL = 'Disenchantable'
ITEM_DISENCHANT_MIN_SKILL = 'Disenchanting requires %s (%d)'
-- tooltip por itemID ou por link: lista de textos
dicas = {}
local function linhas(t) local r = {}; for _, x in ipairs(t or {}) do r[#r + 1] = {leftText = x} end; return {lines = r} end
C_TooltipInfo = {GetItemByID = function(id) return linhas(dicas[id]) end,
                 GetHyperlink = function(link) return linhas(dicas[link]) end}
bolsa = {}
C_Container = {GetContainerNumSlots = function(b) return b == 0 and 16 or 0 end,
               GetContainerItemID = function(b, s) return bolsa[s] end}
function evento(nome, ...) frames[#frames].scripts.OnEvent(frames[#frames], nome, ...) end
'''


class LeilaoTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.run(STUB)
        self.lua.run((ADDON/'Leilao.lua').read_text(encoding='utf-8'))
        self.lua.run("evento('ADDON_LOADED', 'SanTTosLeilao'); L = SanTTosLeilao")

    def tearDown(self):
        self.lua.close()

    def test_manifest_matches_forever_and_loads_its_lua(self):
        toc = (ADDON/'SanTTosLeilao.toc').read_text(encoding='utf-8').splitlines()
        self.assertIn('## Interface: 16001', toc)
        self.assertIn('## SavedVariables: SanTTosLeilaoDB', toc)
        for line in toc:
            if line.strip() and not line.startswith('#'):
                self.assertTrue((ADDON/line.strip()).is_file())

    def test_disenchant_value_uses_auctionator_prices(self):
        self.lua.run('''
            local function p(id) return precos[id] end
            -- verde armadura nível 48: 75% de 1,5 Dream Dust + 20% de 1,5 Greater Nether + 5% Large Radiant
            local v, pericia = L.valor(4, 2, 48, p)
            assert(v == math.floor(.75*1.5*10000 + .20*1.5*30000 + .05*50000), v)
            assert(pericia == 150)
            -- arma troca as chances de pó e essência
            local arma = L.valor(2, 2, 48, p)
            assert(arma == math.floor(.20*1.5*10000 + .75*1.5*30000 + .05*50000), arma)
            -- azul nível 43: um Small Radiant Shard
            assert(L.valor(4, 3, 43, p) == 40000)
            -- sem preço do material principal: não calcula
            assert(L.valor(4, 2, 12, p) == nil)
            -- não é arma nem armadura
            assert(L.valor(0, 2, 48, p) == nil)
            assert(L.dinheiro(12345) == '1g 23s 45c'); assert(L.dinheiro(0) == '0c'); assert(L.dinheiro(500) == '5s')
        ''')

    def test_ceiling_takes_auction_cut_margin_and_min_profit(self):
        self.lua.run('''
            assert(L.teto(100000, {margem = 25, lucro = 2000}) == math.floor(100000*.95*.75))
            assert(L.teto(4000, {margem = 0, lucro = 2000}) == math.floor(4000*.95 - 2000))
        ''')

    def test_search_lists_only_items_worth_disenchanting_best_first(self):
        self.lua.run('''
            SlashCmdList.SANTTOSLEILAO('modo valor')
            evento('AUCTION_HOUSE_SHOW')
            L.procurar()
            assert(#ultimaBusca.filters == 3 and #ultimaBusca.itemClassFilters == 2)
            browse = {
                {itemKey = {itemID = 100, itemLevel = 48}, minPrice = 5000},     -- vale ~20,5k: compra
                {itemKey = {itemID = 100, itemLevel = 48}, minPrice = 900000},   -- caro demais
                {itemKey = {itemID = 300, itemLevel = 43}, minPrice = 10000},    -- vale 40k: compra, lucro maior
                {itemKey = {itemID = 400, itemLevel = 48}, minPrice = 1},        -- não desencanta
                {itemKey = {itemID = 500, itemLevel = 58}, minPrice = 100},      -- precisa de 200 de perícia (tem 150)
            }
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Capa Azul'), L.linhas[1].text)
            assert(L.linhas[2].text:find('Botas Verdes'), L.linhas[2].text)
            assert(L.linhas[3].text == '')
        ''')

    def test_two_clicks_buy_cheapest_safe_auction_and_queue_disenchant(self):
        self.lua.run('''
            SlashCmdList.SANTTOSLEILAO('modo valor')
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            browse = {{itemKey = {itemID = 300, itemLevel = 43}, minPrice = 10000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            L.comprar()                                   -- 1º clique: confere
            assert(buscou.itemID == 300 and #lances == 0)
            busca = {{auctionID = 7, buyoutAmount = 12000, quantity = 1},
                     {auctionID = 8, buyoutAmount = 99999, quantity = 1},        -- acima do teto
                     {auctionID = 9, buyoutAmount = 10000, quantity = 1, containsOwnerItem = true}}
            evento('ITEM_SEARCH_RESULTS_UPDATED', {itemID = 300, itemLevel = 43})
            assert(L.botaoComprar.text:find('Comprar por 1g 20s'), L.botaoComprar.text)
            L.comprar()                                   -- 2º clique: compra
            assert(#lances == 1 and lances[1][1] == 7 and lances[1][2] == 12000)
            assert(SanTTosLeilaoDB.paraDesencantar[300] == 1)
            -- só o item comprado vira botão de desencantar
            bolsa = {[3] = 999, [5] = 300}
            evento('BAG_UPDATE_DELAYED')
            assert(L.botaoDE.shown and L.botaoDE.text == 'Desencantar (1)')
            assert(L.botaoDE.attrs.macrotext == '/cast Desencantar\\n/use 0 5', L.botaoDE.attrs.macrotext)
            evento('UNIT_SPELLCAST_SUCCEEDED', 'player', 'x', 13262)
            bolsa = {[3] = 999}
            evento('BAG_UPDATE_DELAYED')
            assert(not L.botaoDE.shown and SanTTosLeilaoDB.paraDesencantar[300] == nil)
        ''')

    def test_spending_limit_blocks_purchase(self):
        self.lua.run('''
            SlashCmdList.SANTTOSLEILAO('gasto 1')   -- 1 ouro
            SlashCmdList.SANTTOSLEILAO('modo valor')
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            browse = {{itemKey = {itemID = 300, itemLevel = 43}, minPrice = 10000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            L.comprar()
            busca = {{auctionID = 7, buyoutAmount = 12000, quantity = 1}}
            evento('ITEM_SEARCH_RESULTS_UPDATED', {itemID = 300, itemLevel = 43})
            L.comprar()
            assert(#lances == 0)
        ''')

    def test_default_buys_greens_cheaper_than_the_essence_they_give(self):
        self.lua.run('''
            assert(L.cfg.modo == 'essencia')
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            assert(#ultimaBusca.filters == 1 and ultimaBusca.filters[1] == 3)   -- só verdes
            browse = {
                {itemKey = {itemID = 600, itemLevel = 12}, minPrice = 2500},    -- Lesser Magic custa 30s: compra
                {itemKey = {itemID = 600, itemLevel = 12}, minPrice = 3000},    -- mesmo preço: não compra
                {itemKey = {itemID = 700, itemLevel = 18}, minPrice = 7000},    -- Greater Magic custa 80s: compra
                {itemKey = {itemID = 700, itemLevel = 18}, minPrice = 9000},    -- mais caro que a Greater
                {itemKey = {itemID = 300, itemLevel = 43}, minPrice = 1},       -- azul fica de fora
            }
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Adaga Baixa'), L.linhas[1].text)
            assert(L.linhas[2].text:find('Luvas Baixas'), L.linhas[2].text)
            assert(L.linhas[3].text == '')
            L.comprar()
            busca = {{auctionID = 1, buyoutAmount = 7000, quantity = 1}, {auctionID = 2, buyoutAmount = 8000, quantity = 1}}
            evento('ITEM_SEARCH_RESULTS_UPDATED', {itemID = 700, itemLevel = 18})
            L.comprar()
            assert(#lances == 1 and lances[1][1] == 1)
            assert(L.botaoComprar.text == 'Comprar', L.botaoComprar.text)   -- o de 80s não entra
        ''')

    def test_essence_mode_waits_for_essence_prices(self):
        self.lua.run('''
            precos[10938] = nil; precos[10939] = nil; ultimaBusca = nil
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            assert(ultimaBusca == nil)
        ''')

    def test_reads_disenchant_line_from_item_tooltip(self):
        self.lua.run('''
            dicas[1] = {'Botas', 'Disenchanting requires Enchanting (25)'}
            dicas[2] = {'Anel', '|cffff2020Cannot be disenchanted|r'}
            dicas[3] = {'Capa', 'Disenchantable'}
            dicas[4] = {'Elmo', 'Durability 40 / 40'}
            assert(L.desencantavel(1) == true and L.desencantavel(2) == false)
            assert(L.desencantavel(3) == true and L.desencantavel(4) == nil and L.desencantavel(nil) == nil)
        ''')

    def test_list_shows_signal_and_drops_items_the_game_says_wont_disenchant(self):
        self.lua.run('''
            dicas[600] = {'Luvas Baixas', 'Disenchanting requires Enchanting (1)'}
            dicas[700] = {'Adaga Baixa', 'Cannot be disenchanted'}
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            browse = {{itemKey = {itemID = 600, itemLevel = 12}, minPrice = 2500},
                      {itemKey = {itemID = 700, itemLevel = 18}, minPrice = 100},
                      {itemKey = {itemID = 100, itemLevel = 12}, minPrice = 2800}}   -- tooltip não diz nada
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            assert(L.linhas[1].text:find('Luvas Baixas') and L.linhas[1].text:find('ReadyCheck%-Ready'), L.linhas[1].text)
            assert(L.linhas[2].text:find('Botas Verdes') and L.linhas[2].text:find('ReadyCheck%-Waiting'), L.linhas[2].text)
            assert(L.linhas[3].text == '')
        ''')

    def test_confirm_step_skips_an_auction_that_wont_disenchant(self):
        self.lua.run('''
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            browse = {{itemKey = {itemID = 600, itemLevel = 12}, minPrice = 2000}}
            evento('AUCTION_HOUSE_BROWSE_RESULTS_UPDATED')
            L.comprar()
            dicas['link-ruim'] = {'Luvas Baixas', 'Cannot be disenchanted'}
            dicas['link-bom'] = {'Luvas Baixas', 'Disenchanting requires Enchanting (1)'}
            busca = {{auctionID = 1, buyoutAmount = 2000, quantity = 1, itemLink = 'link-ruim'},
                     {auctionID = 2, buyoutAmount = 2500, quantity = 1, itemLink = 'link-bom'}}
            evento('ITEM_SEARCH_RESULTS_UPDATED', {itemID = 600, itemLevel = 12})
            assert(L.botaoComprar.text:find('ReadyCheck%-Ready') and L.botaoComprar.text:find('Comprar por 25s'), L.botaoComprar.text)
            L.comprar()
            assert(#lances == 1 and lances[1][1] == 2)
        ''')

    def test_without_auctionator_it_explains_and_does_not_search(self):
        self.lua.run('''
            Auctionator = nil; ultimaBusca = nil
            evento('AUCTION_HOUSE_SHOW'); L.procurar()
            assert(ultimaBusca == nil)
        ''')


if __name__ == '__main__':
    unittest.main()
