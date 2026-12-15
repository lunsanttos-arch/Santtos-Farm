-- SanTTos Leilão: compra no leilão itens verdes que valem mais desencantados do que custam,
-- pega no correio e desencanta. Preços do Auctionator.
-- Modos: 'essencia' = armas (dão Magic Essence), 'po' = roupas (dão Strange Dust),
--        'valor' = qualquer item, pelo valor médio de tudo que sai no desencanto.
-- Manual: janela ao lado do leilão. Automático: o app SanTTos Farm anda e aperta o atalho do
-- macro STFLeilao; cada aperto faz um passo (procurar, conferir, comprar, pegar do correio,
-- desencantar). O jogo exige uma tecla por compra e por desencanto: é o atalho que faz isso.
local L = {}
SanTTosLeilao = L

local floor, min = math.floor, math.min
local PADRAO = {modo = 'essencia', margem = 25, lucro = 2000, gasto = 0}  -- margem %, lucro mínimo (cobre), gasto máx. (ouro, 0 = sem limite)
local CORTE_LEILAO = 0.05   -- o leilão fica com 5% de cada venda
local ENCANTAMENTO = 333    -- linha de perícia
local DESENCANTAR = 13262   -- feitiço Desencantar
local LINHAS = 8
local MODOS = {essencia = 1, po = 2, valor = 3}
local NOME_MODO = {essencia = 'Magic Essence (armas)', po = 'Strange Dust (roupas)', valor = 'valor do desencanto'}

-- Materiais de desencanto (itemID).
local M = {
    strange = 10940, soul = 11083, vision = 11137, dream = 11176, illusion = 16204,
    lmagic = 10938, gmagic = 10939, lastral = 10998, gastral = 11082, lmystic = 11134, gmystic = 11135,
    lnether = 11174, gnether = 11175, leternal = 16202, geternal = 16203,
    sglim = 10978, lglim = 11084, sglow = 11138, lglow = 11139, srad = 11177, lrad = 11178,
    sbril = 14343, lbril = 14344, nexus = 20725,
}
L.MATERIAIS = M

-- Tabelas do desencanto clássico (médias). Se o Forever mudar alguma coisa, é aqui que se ajusta.
-- Verde: {nível máx. do item, pó, qtd. média, essência, qtd. média, chance pó, chance essência,
--         fragmento, chance fragmento, perícia mínima}. Arma troca as chances de pó e essência.
local VERDE = {
    {15, 'strange', 1.5, 'lmagic', 1.5, .80, .20, nil, 0, 1},
    {20, 'strange', 2.5, 'gmagic', 1.5, .75, .20, 'sglim', .05, 1},
    {25, 'strange', 5.0, 'lastral', 1.5, .75, .15, 'sglim', .10, 25},
    {30, 'soul', 1.5, 'gastral', 1.5, .75, .20, 'lglim', .05, 50},
    {35, 'soul', 3.5, 'lmystic', 1.5, .75, .20, 'sglow', .05, 75},
    {40, 'vision', 1.5, 'gmystic', 1.5, .75, .20, 'lglow', .05, 100},
    {45, 'vision', 3.5, 'lnether', 1.5, .75, .20, 'srad', .05, 125},
    {50, 'dream', 1.5, 'gnether', 1.5, .75, .20, 'lrad', .05, 150},
    {55, 'dream', 3.5, 'leternal', 1.5, .75, .20, 'sbril', .05, 175},
    {60, 'illusion', 1.5, 'geternal', 1.5, .75, .20, 'lbril', .05, 200},
    {999, 'illusion', 3.5, 'geternal', 2.5, .75, .20, 'lbril', .05, 225},
}
-- Azul: {nível máx., fragmento, perícia}. Épico: {nível máx., material, qtd. média, perícia}.
local AZUL = {{20, 'sglim', 1}, {25, 'sglim', 25}, {30, 'lglim', 50}, {35, 'sglow', 75}, {40, 'lglow', 100},
              {45, 'srad', 125}, {50, 'lrad', 150}, {55, 'sbril', 175}, {999, 'lbril', 200}}
local EPICO = {{45, 'srad', 3, 125}, {50, 'lrad', 3, 150}, {55, 'sbril', 3, 175}, {60, 'nexus', 1, 200},
               {999, 'nexus', 1.5, 225}}

local function faixa(tabela, nivel)
    for _, linha in ipairs(tabela) do
        if nivel <= linha[1] then return linha end
    end
end

-- Valor médio (em cobre, antes do corte do leilão) do que sai ao desencantar o item,
-- e a perícia mínima. nil + motivo quando não dá para calcular com segurança.
function L.valor(classe, qualidade, nivel, preco)
    if classe ~= 2 and classe ~= 4 then return nil, 'não é arma nem armadura' end
    if type(nivel) ~= 'number' or nivel < 5 then return nil, 'nível baixo' end
    local partes, pericia
    if qualidade == 2 then
        local f = faixa(VERDE, nivel)
        local chancePo, chanceEss = f[6], f[7]
        if classe == 2 then chancePo, chanceEss = chanceEss, chancePo end
        partes = {{f[2], f[3], chancePo}, {f[4], f[5], chanceEss}}
        if f[8] then partes[3] = {f[8], 1, f[9]} end
        pericia = f[10]
    elseif qualidade == 3 then
        local f = faixa(AZUL, nivel)
        partes = {{f[2], 1, f[2] == 'lbril' and .995 or 1}}
        if f[2] == 'lbril' then partes[2] = {'nexus', 1, .005} end
        pericia = f[3]
    elseif qualidade == 4 then
        if nivel < 40 then return nil, 'épico de nível baixo' end
        local f = faixa(EPICO, nivel)
        partes, pericia = {{f[2], f[3], 1}}, f[4]
    else
        return nil, 'qualidade'
    end
    local total = 0
    for _, p in ipairs(partes) do
        local v = preco(M[p[1]])
        if v then
            total = total + v * p[2] * p[3]
        elseif p[3] >= .15 then
            return nil, 'sem preço'   -- material principal sem preço no Auctionator: não arrisca
        end
    end
    return floor(total), pericia
end

-- O que um item verde dá no modo escolhido: material (itemID), quantidade usada no preço de
-- referência e perícia mínima. Arma -> Lesser Magic Essence (até nível 15) ou Greater (16 a 20),
-- vale 1 essência. Roupa -> Strange Dust (até nível 25), vale a quantidade média que sai.
function L.alvo(modo, classe, qualidade, nivel)
    if qualidade ~= 2 or type(nivel) ~= 'number' or nivel < 5 then return nil end
    local f = faixa(VERDE, nivel)
    if modo == 'essencia' and classe == 2 and nivel <= 20 then return M[f[4]], 1, f[10] end
    if modo == 'po' and classe == 4 and nivel <= 25 then return M.strange, f[3], f[10] end
end

-- Quanto dá para pagar no máximo: tira o corte do leilão, a margem e o lucro mínimo.
function L.teto(valor, cfg)
    local liquido = valor * (1 - CORTE_LEILAO)
    return floor(min(liquido * (1 - cfg.margem / 100), liquido - cfg.lucro))
end

function L.dinheiro(cobre)
    cobre = floor(cobre or 0)
    local g, s, c = floor(cobre / 10000), floor(cobre / 100) % 100, cobre % 100
    local partes = {}
    if g > 0 then partes[#partes + 1] = g .. 'g' end
    if s > 0 then partes[#partes + 1] = s .. 's' end
    if c > 0 or #partes == 0 then partes[#partes + 1] = c .. 'c' end
    return table.concat(partes, ' ')
end

-- ------------------------------------------------------------------ leitura do jogo
local function agora() return GetTime and GetTime() or 0 end

-- Preço do material: o conferido agora no leilão (menor preço por unidade, vale 30 min);
-- sem ele, o do Auctionator.
local precoAgora = {}
L.precoAgora = precoAgora
function L.preco(itemID)
    local p = precoAgora[itemID]
    if p and agora() - p[2] < 1800 then return p[1] end
    local api = Auctionator and Auctionator.API and Auctionator.API.v1
    if not (api and api.GetAuctionPriceByItemID) then return nil end
    local ok, v = pcall(api.GetAuctionPriceByItemID, 'SanTTos Leilao', itemID)
    if ok and type(v) == 'number' and v > 0 then return v end
end

local function temAuctionator()
    return Auctionator and Auctionator.API and Auctionator.API.v1 and Auctionator.API.v1.GetAuctionPriceByItemID
end

local function infoItem(itemID)
    local nome, qualidade, classe, subclasse, encaixe, _
    local getInfo = (C_Item and C_Item.GetItemInfo) or GetItemInfo
    if getInfo then nome, _, qualidade = getInfo(itemID) end
    local instant = (C_Item and C_Item.GetItemInfoInstant) or GetItemInfoInstant
    if instant then
        local r = {instant(itemID)}
        encaixe, classe, subclasse = r[4], r[6], r[7]
    end
    if not qualidade and C_Item and C_Item.GetItemQualityByID then qualidade = C_Item.GetItemQualityByID(itemID) end
    return nome, qualidade, classe, subclasse, encaixe
end
L.infoItem = infoItem

-- O que desencanta (só esses tipos são comprados).
-- Armas: machado, maça, espada (1 e 2 mãos), arco, arma de fogo, besta, arma de haste, cajado,
-- arma de punho e adaga. Varinha, vara de pescar, arremesso e "diversos" ficam de fora.
local ARMAS_DE = {[0] = true, [1] = true, [2] = true, [3] = true, [4] = true, [5] = true, [6] = true, [7] = true,
                  [8] = true, [10] = true, [13] = true, [15] = true, [18] = true}
-- Roupas: tecido, couro, malha, placa e escudo. Em "diversos", só anel, colar, capa e item de mão
-- secundária (camisa, tabardo e berloque ficam de fora).
local ROUPAS_DE = {[1] = true, [2] = true, [3] = true, [4] = true, [6] = true}
local DIVERSOS_DE = {INVTYPE_FINGER = true, INVTYPE_NECK = true, INVTYPE_CLOAK = true, INVTYPE_HOLDABLE = true}
local NUNCA = {INVTYPE_BODY = true, INVTYPE_TABARD = true, INVTYPE_TRINKET = true}
function L.tipoDesencanta(classe, subclasse, encaixe)
    if NUNCA[encaixe or ''] then return false end
    if classe == 2 then return ARMAS_DE[subclasse] == true end
    if classe == 4 then
        if ROUPAS_DE[subclasse] then return true end
        return subclasse == 0 and DIVERSOS_DE[encaixe or ''] == true
    end
    return false
end

local function spellName(id)
    if C_Spell and C_Spell.GetSpellName then return C_Spell.GetSpellName(id) end
    if GetSpellInfo then return (GetSpellInfo(id)) end
end

-- O tooltip pode dizer que o item não desencanta (alguns clientes mostram; o Forever não mostra
-- o "Desencantável"). Só serve para recusar.
local function semCor(t) return (t:gsub('|c%x%x%x%x%x%x%x%x', ''):gsub('|r', ''):match('^%s*(.-)%s*$')) end
-- Textos para comparar: o do jogo (pode não existir neste cliente) e os conhecidos em inglês e português.
local function textos(...)
    local lista = {}
    for i = 1, select('#', ...) do
        local t = select(i, ...)
        if type(t) == 'string' then lista[#lista + 1] = t:lower() end
    end
    return lista
end
local function tooltipRecusa(item)
    if not (C_TooltipInfo and item) then return false end
    local ok, dados
    if type(item) == 'string' and C_TooltipInfo.GetHyperlink then
        ok, dados = pcall(C_TooltipInfo.GetHyperlink, item)
    elseif type(item) == 'number' and C_TooltipInfo.GetItemByID then
        ok, dados = pcall(C_TooltipInfo.GetItemByID, item)
    end
    if not (ok and type(dados) == 'table' and type(dados.lines) == 'table') then return false end
    local nao = textos(ITEM_DISENCHANT_NOT_DISENCHANTABLE, 'Cannot be disenchanted', 'Não pode ser desencantado')
    for _, l in ipairs(dados.lines) do
        if type(l.leftText) == 'string' then
            local t = semCor(l.leftText):lower()
            for _, n in ipairs(nao) do if t == n then return true end end
        end
    end
    return false
end

-- ------------------------------------------------------------------ estado
local cfg = {}
local db = {paraDesencantar = {}, naoDesencanta = {}, cfg = {}}
local ofertas, compra = {}, nil
local gasto, comprados, seq = 0, 0, 0
local procurando, procurouEm = false, 0
local rodada = {}            -- uma abertura do leilão: procurou? acabou?
local erro = nil             -- 'sem_auctionator', 'sem_preco', 'limite', 'sem_ouro', 'sem_api'
local correio = {fim = false, cheio = false}
local softLigado = false

-- Desencanta? true = verde, azul ou roxo de um tipo que desencanta e que nunca falhou;
-- false = tipo que não desencanta (varinha, vara de pescar, camisa...), o jogo já recusou esse
-- item (aprendido) ou o tooltip diz que não.
function L.desencantavel(itemID, classe, qualidade, link, subclasse, encaixe)
    if not itemID then return false end
    if db.naoDesencanta[itemID] then return false end
    if not (qualidade and qualidade >= 2 and qualidade <= 4) then return false end
    if not L.tipoDesencanta(classe, subclasse, encaixe) then return false end
    if tooltipRecusa(link or itemID) then return false end
    return true
end

local SINAL = {[true] = '|TInterface\\RaidFrame\\ReadyCheck-Ready:14|t',
               [false] = '|TInterface\\RaidFrame\\ReadyCheck-NotReady:14|t',
               desconhecido = '|TInterface\\RaidFrame\\ReadyCheck-Waiting:14|t'}
local function sinal(de) if de == nil then return SINAL.desconhecido end return SINAL[de] end
L.sinal = sinal

-- Perícia em Encantamento; nil quando não dá para saber.
function L.pericia()
    if GetProfessions and GetProfessionInfo then
        local lista = {GetProfessions()}
        for k = 1, 6 do
            local indice = lista[k]
            if indice then
                local _, _, nivel, _, _, _, linha = GetProfessionInfo(indice)
                if linha == ENCANTAMENTO then return nivel end
            end
        end
    end
    local nome = spellName(7411)
    if nome and GetNumSkillLines and GetSkillLineInfo then
        for i = 1, GetNumSkillLines() do
            local n, _, _, nivel = GetSkillLineInfo(i)
            if n == nome then return nivel end
        end
        return 0
    end
end

local function mesmaChave(a, b)
    return a and b and a.itemID == b.itemID and (a.itemLevel or 0) == (b.itemLevel or 0)
        and (a.itemSuffix or 0) == (b.itemSuffix or 0)
end

local function porPreco()
    local ordem = Enum and Enum.AuctionHouseSortOrder and Enum.AuctionHouseSortOrder.Price or 0
    return {{sortOrder = ordem, reverseSort = false}}
end

local function leilaoAberto()
    local f = AuctionHouseFrame
    if type(f) == 'table' and f.IsShown then return f:IsShown() and true or false end
    return L.ahAberto or false
end

local function correioAberto()
    local f = MailFrame
    if type(f) == 'table' and f.IsShown then return f:IsShown() and true or false end
    return L.mailAberto or false
end

-- ------------------------------------------------------------------ janela
local janela = CreateFrame('Frame', 'SanTTosLeilaoJanela', UIParent)
janela:SetSize(330, 300)
janela:SetPoint('CENTER')
janela:SetFrameStrata('HIGH')
janela:Hide()
local fundo = janela:CreateTexture(nil, 'BACKGROUND')
fundo:SetAllPoints()
fundo:SetColorTexture(0.05, 0.06, 0.09, 0.92)

local titulo = janela:CreateFontString(nil, 'OVERLAY', 'GameFontNormalLarge')
titulo:SetPoint('TOPLEFT', 12, -10)
titulo:SetText('SanTTos Leilão')
local situacao = janela:CreateFontString(nil, 'OVERLAY', 'GameFontHighlightSmall')
situacao:SetPoint('TOPLEFT', 12, -34)
situacao:SetWidth(306)
situacao:SetJustifyH('LEFT')

local linhas = {}
for i = 1, LINHAS do
    local t = janela:CreateFontString(nil, 'OVERLAY', 'GameFontHighlightSmall')
    t:SetPoint('TOPLEFT', 12, -56 - (i - 1) * 22)
    t:SetWidth(306)
    t:SetJustifyH('LEFT')
    linhas[i] = t
end

local botaoProcurar = CreateFrame('Button', nil, janela, 'UIPanelButtonTemplate')
botaoProcurar:SetSize(100, 26)
botaoProcurar:SetPoint('BOTTOMLEFT', 12, 10)
botaoProcurar:SetText('Procurar')
local botaoComprar = CreateFrame('Button', nil, janela, 'UIPanelButtonTemplate')
botaoComprar:SetSize(194, 26)
botaoComprar:SetPoint('BOTTOMRIGHT', -12, 10)
botaoComprar:SetText('Comprar')
L.janela, L.botaoProcurar, L.botaoComprar, L.linhas = janela, botaoProcurar, botaoComprar, linhas

local function avisar(texto) situacao:SetText(texto) end
L.avisar = avisar

local function corQualidade(q)
    local c = ITEM_QUALITY_COLORS and ITEM_QUALITY_COLORS[q]
    return c and c.hex or '|cffffffff'
end

local function desenhar()
    for i = 1, LINHAS do
        local o = ofertas[i]
        if o then
            linhas[i]:SetText(sinal(o.de) .. ' ' .. corQualidade(o.qualidade) .. (o.nome or ('item ' .. o.chave.itemID)) .. '|r  '
                .. L.dinheiro(o.preco) .. '  |cff34d399+' .. L.dinheiro(o.lucro) .. '|r')
        else
            linhas[i]:SetText('')
        end
    end
    if compra and compra.leilao then
        botaoComprar:SetText(sinal(compra.de) .. ' Comprar por ' .. L.dinheiro(compra.leilao.buyoutAmount))
    elseif compra then
        botaoComprar:SetText('Conferindo…')
    else
        botaoComprar:SetText(#ofertas > 0 and 'Comprar' or 'Nada para comprar')
    end
end
L.desenhar = desenhar

local function analisar()
    local resultados = C_AuctionHouse.GetBrowseResults() or {}
    local pericia = L.pericia()
    local lista = {}
    for _, r in ipairs(resultados) do
        local chave = r.itemKey
        if chave and r.minPrice and r.minPrice > 0 then
            local nome, qualidade, classe, subclasse, encaixe = infoItem(chave.itemID)
            local de = L.desencantavel(chave.itemID, classe, qualidade, nil, subclasse, encaixe)
            local podeDesencantar = function(precisa) return not pericia or pericia == 0 or (precisa or 1) <= pericia end
            if de then
                local referencia, teto, precisa
                if cfg.modo == 'valor' then
                    local valor
                    valor, precisa = L.valor(classe, qualidade, chave.itemLevel, L.preco)
                    if valor then referencia, teto = floor(valor * (1 - CORTE_LEILAO)), L.teto(valor, cfg) end
                else
                    local material, quantidade
                    material, quantidade, precisa = L.alvo(cfg.modo, classe, qualidade, chave.itemLevel)
                    local p = material and L.preco(material)
                    if p then referencia = floor(p * quantidade); teto = referencia - 1 end
                end
                if teto and r.minPrice <= teto and podeDesencantar(precisa) then
                    lista[#lista + 1] = {chave = chave, nome = nome, qualidade = qualidade, preco = r.minPrice, de = de,
                                         teto = teto, lucro = referencia - r.minPrice}
                end
            end
        end
    end
    table.sort(lista, function(a, b) return a.lucro > b.lucro end)
    ofertas = lista
    local fim = not C_AuctionHouse.HasFullBrowseResults or C_AuctionHouse.HasFullBrowseResults()
    local aviso = pericia == 0 and '  (este personagem não tem Encantamento)' or ''
    if fim or agora() - procurouEm > 40 then
        procurando = false
        avisar((#lista > 0 and (#lista .. ' item(ns) que compensam. Clique em Comprar.')
                or 'Nada barato agora. Tente de novo mais tarde.') .. aviso)
    else
        avisar('Procurando… ' .. #resultados .. ' itens vistos' .. aviso)
        C_AuctionHouse.RequestMoreBrowseResults()
    end
    desenhar()
end
L.analisar = analisar

-- ------------------------------------------------------------------ preço de agora dos materiais
local conferencia = nil      -- {lista = {itemIDs}, i = n, id = atual, desde = t}
local CURTO = {[M.lmagic] = 'Lesser Magic', [M.gmagic] = 'Greater Magic', [M.strange] = 'Strange Dust'}

local function materiaisDoModo()
    if cfg.modo == 'essencia' then return {M.lmagic, M.gmagic} end
    if cfg.modo == 'po' then return {M.strange} end
    return {}
end

local function textoPrecos()
    local partes = {}
    for _, id in ipairs(materiaisDoModo()) do
        local p = L.preco(id)
        if p then partes[#partes + 1] = CURTO[id] .. ' ' .. L.dinheiro(p) end
    end
    return #partes > 0 and (' (' .. table.concat(partes, ' · ') .. ')') or ''
end

local function chaveDe(id)
    if C_AuctionHouse.MakeItemKey then return C_AuctionHouse.MakeItemKey(id) end
    return {itemID = id, itemLevel = 0, itemSuffix = 0, battlePetSpeciesID = 0}
end

local function conferirProximo()
    local c = conferencia
    if not c then return end
    c.i = c.i + 1
    local id = c.lista[c.i]
    if not id then
        conferencia = nil
        L.procurar()
        return
    end
    c.id, c.desde = id, agora()
    C_AuctionHouse.SendSearchQuery(chaveDe(id), porPreco(), false)
end

-- Começo da rodada: confere no leilão o preço de agora da essência ou do pó, depois procura os itens.
function L.iniciarRodada()
    rodada.procurou = true
    local lista = materiaisDoModo()
    if not (C_AuctionHouse and C_AuctionHouse.SendSearchQuery) or #lista == 0 then L.procurar() return end
    conferencia = {lista = lista, i = 0}
    ofertas, compra, procurando, procurouEm = {}, nil, true, agora()
    avisar('Conferindo o preço de agora de ' .. NOME_MODO[cfg.modo] .. '…')
    conferirProximo()
end

function L.precoDoMaterial(id, valor)
    if conferencia and conferencia.id == id then
        if valor and valor > 0 then precoAgora[id] = {valor, agora()} end
        conferirProximo()
    end
end

-- A busca do material não respondeu em 4 s: segue com o Auctionator.
function L.verificarConferencia()
    if conferencia and agora() - (conferencia.desde or 0) > 4 then conferirProximo() end
end

function L.conferindoMaterial(id)
    return conferencia ~= nil and conferencia.id == id
end

function L.procurar()
    erro = nil
    if not (C_AuctionHouse and C_AuctionHouse.SendBrowseQuery) then
        erro = 'sem_api'
        avisar('Este WoW não tem a casa de leilão nova. O addon não funciona aqui.')
        return
    end
    if not temAuctionator() then
        erro = 'sem_auctionator'
        avisar('Auctionator não encontrado. Instale e ligue o Auctionator.')
        return
    end
    local precisa = cfg.modo == 'essencia' and {M.lmagic, M.gmagic} or cfg.modo == 'po' and {M.strange}
        or {M.strange, M.illusion, M.soul, M.dream}
    local algum = false
    for _, id in ipairs(precisa) do if L.preco(id) then algum = true end end
    if not algum then
        erro = 'sem_preco'
        avisar('O Auctionator ainda não tem preço de ' .. NOME_MODO[cfg.modo] .. '. Faça um scan completo nele primeiro.')
        return
    end
    local filtros = {}
    local enum = Enum and Enum.AuctionHouseFilter or {}
    local qualidades = cfg.modo == 'valor' and {'UncommonQuality', 'RareQuality', 'EpicQuality'} or {'UncommonQuality'}
    for _, nome in ipairs(qualidades) do
        if enum[nome] then filtros[#filtros + 1] = enum[nome] end
    end
    local classes = Enum and Enum.ItemClass or {}
    local arma, roupa = {classID = classes.Weapon or 2}, {classID = classes.Armor or 4}
    local quais = cfg.modo == 'essencia' and {arma} or cfg.modo == 'po' and {roupa} or {roupa, arma}
    C_AuctionHouse.SendBrowseQuery({searchString = '', sorts = porPreco(), filters = filtros, minLevel = 0, maxLevel = 0,
        itemClassFilters = quais})
    ofertas, compra, procurando, procurouEm = {}, nil, true, agora()
    avisar('Procurando ' .. NOME_MODO[cfg.modo] .. textoPrecos() .. '…')
    desenhar()
end

local function proximaOferta()
    compra = nil
    table.remove(ofertas, 1)
    desenhar()
    if #ofertas == 0 then avisar('Acabaram as ofertas. Clique em Procurar de novo.') end
end

local function guardarParaDesencantar(itemID)
    db.paraDesencantar[itemID] = (db.paraDesencantar[itemID] or 0) + 1
end

-- Um clique = um passo: conferir a oferta do topo, depois comprar o leilão mais barato dela.
function L.comprar()
    if compra and compra.leilao then
        local leilao = compra.leilao
        local preco = leilao.buyoutAmount
        if GetMoney and GetMoney() < preco then
            erro, ofertas, compra = 'sem_ouro', {}, nil
            avisar('Ouro insuficiente.')
            desenhar()
            return
        end
        if cfg.gasto > 0 and gasto + preco > cfg.gasto * 10000 then
            erro, ofertas, compra = 'limite', {}, nil
            avisar('Chegou no limite de gasto (' .. cfg.gasto .. 'g). Mude com /leilao gasto.')
            desenhar()
            return
        end
        C_AuctionHouse.PlaceBid(leilao.auctionID, preco)
        gasto, comprados = gasto + preco, comprados + 1
        guardarParaDesencantar(compra.oferta.chave.itemID)
        avisar('Comprado por ' .. L.dinheiro(preco) .. '. Gasto nesta sessão: ' .. L.dinheiro(gasto) .. '. O item vai para o correio.')
        table.remove(compra.fila, 1)
        if compra.fila[1] then
            L.prepararLeilao(compra.fila[1])
        else
            proximaOferta()
        end
        return
    end
    if compra then return end   -- ainda conferindo
    local oferta = ofertas[1]
    if not oferta then avisar('Nada para comprar. Clique em Procurar.') return end
    compra = {oferta = oferta, fila = {}, desde = agora()}
    C_AuctionHouse.SendSearchQuery(oferta.chave, porPreco(), true)
    avisar('Conferindo ' .. (oferta.nome or 'o item') .. '…')
    desenhar()
end

-- Deixa o leilão pronto para o clique de compra e mostra o sinal de desencanto.
function L.prepararLeilao(leilao)
    compra.leilao, compra.de = leilao, leilao.de
    avisar(sinal(leilao.de) .. ' ' .. (compra.oferta.nome or 'Item') .. ' desencanta. ' .. #compra.fila .. ' à venda abaixo de '
        .. L.dinheiro(compra.oferta.teto) .. '.')
    desenhar()
end

function L.resultadosDoItem(chave)
    if not compra or compra.leilao or not mesmaChave(chave, compra.oferta.chave) then return end
    local fila, recusados = {}, 0
    for i = 1, C_AuctionHouse.GetNumItemSearchResults(chave) or 0 do
        local r = C_AuctionHouse.GetItemSearchResultInfo(chave, i)
        if r and r.buyoutAmount and r.buyoutAmount <= compra.oferta.teto and (r.quantity or 1) == 1
                and not r.containsOwnerItem then
            r.de = tooltipRecusa(r.itemLink) and false or compra.oferta.de
            if r.de == false then recusados = recusados + 1 else fila[#fila + 1] = r end
        end
    end
    table.sort(fila, function(a, b) return a.buyoutAmount < b.buyoutAmount end)
    if fila[1] then
        compra.fila = fila
        L.prepararLeilao(fila[1])
    else
        proximaOferta()
        if ofertas[1] then
            avisar(recusados > 0 and 'Esse não desencanta. Pulei. Clique em Comprar para o próximo.'
                   or 'Esse já foi vendido. Clique em Comprar para o próximo.')
        end
    end
end

botaoProcurar:SetScript('OnClick', function() L.iniciarRodada() end)
botaoComprar:SetScript('OnClick', function() L.comprar() end)

-- ------------------------------------------------------------------ correio
local function livres()
    local total = 0
    local f = (C_Container and C_Container.GetContainerNumFreeSlots) or GetContainerNumFreeSlots
    if not f then return 99 end
    for bolsa = 0, NUM_BAG_SLOTS or 4 do total = total + (select(1, f(bolsa)) or 0) end
    return total
end
L.livres = livres

-- Um aperto = pega um item comprado pelo addon. Nada mais para pegar: fecha o correio.
function L.resgatar()
    if livres() < 1 then
        correio.cheio = true
        if CloseMail then CloseMail() end
        return
    end
    for i = 1, (GetInboxNumItems and GetInboxNumItems() or 0) do
        local _, _, _, _, _, cod, _, temItem = GetInboxHeaderInfo(i)
        if temItem and (cod or 0) == 0 then
            for a = 1, ATTACHMENTS_MAX_RECEIVE or 12 do
                local _, itemID = GetInboxItem(i, a)
                if itemID and (db.paraDesencantar[itemID] or 0) > 0 then
                    TakeInboxItem(i, a)
                    return
                end
            end
        end
    end
    correio.fim = true
    if CloseMail then CloseMail() end
end

-- ------------------------------------------------------------------ desencantar (botão seguro + macro)
local botaoDE = CreateFrame('Button', 'SanTTosLeilaoDesencantar', UIParent, 'SecureActionButtonTemplate, UIPanelButtonTemplate')
botaoDE:SetSize(180, 30)
botaoDE:SetPoint('CENTER', 0, -180)
botaoDE:SetMovable(true)
botaoDE:RegisterForClicks('AnyUp', 'AnyDown')
botaoDE:RegisterForDrag('LeftButton')
botaoDE:SetScript('OnDragStart', function(self) if IsShiftKeyDown and IsShiftKeyDown() then self:StartMoving() end end)
botaoDE:SetScript('OnDragStop', function(self) self:StopMovingOrSizing() end)
botaoDE:SetAttribute('type', 'macro')
botaoDE:Hide()
L.botaoDE = botaoDE
local alvoDE, pendente, corpoDE = nil, false, nil

local function itemNoSlot(bolsa, slot)
    if C_Container and C_Container.GetContainerItemID then return C_Container.GetContainerItemID(bolsa, slot) end
    if GetContainerItemID then return GetContainerItemID(bolsa, slot) end
end

local function slotsDaBolsa(bolsa)
    if C_Container and C_Container.GetContainerNumSlots then return C_Container.GetContainerNumSlots(bolsa) or 0 end
    return GetContainerNumSlots and GetContainerNumSlots(bolsa) or 0
end

-- Só desencanta o que o addon comprou (nunca um item seu que já estava na bolsa).
function L.proximoParaDesencantar()
    local restante, primeiro, total = {}, nil, 0
    for id, n in pairs(db.paraDesencantar) do restante[id] = n end
    for bolsa = 0, NUM_BAG_SLOTS or 4 do
        for slot = 1, slotsDaBolsa(bolsa) do
            local id = itemNoSlot(bolsa, slot)
            if id and (restante[id] or 0) > 0 then
                restante[id] = restante[id] - 1
                total = total + 1
                primeiro = primeiro or {bolsa, slot, id}
            end
        end
    end
    return primeiro, total
end

-- ------------------------------------------------------------------ macros do automático
local MACRO_PASSO, MACRO_ESS, MACRO_PO = 'STFLeilao', 'STFLeilaoEss', 'STFLeilaoPo'
local CORPO_PASSO = '/run SanTTosLeilao_Passo()\n/cleartarget'
local TECLAS = {'F7', 'F6', 'F9', 'F10', 'F11', 'F12', 'NUMPAD1', 'NUMPAD2', 'NUMPAD3', 'NUMPAD4', 'NUMPAD5',
                'NUMPAD6', 'NUMPAD7', 'NUMPAD8', 'NUMPAD9', 'NUMPAD0'}
local macrosProntosEm = 0
local function emCombate() return InCombatLockdown and InCombatLockdown() end

local function teclaVK(macro)
    local key = GetBindingKey and GetBindingKey('MACRO ' .. macro)
    if type(key) ~= 'string' then return 0 end
    if #key == 1 and key:match('^[A-Z0-9]$') then return key:byte() end
    local f = tonumber(key:match('^F(%d+)$'))
    if f and f >= 1 and f <= 12 and f ~= 8 then return 111 + f end
    local pad = tonumber(key:match('^NUMPAD(%d)$'))
    if pad then return 96 + pad end
    return 0
end
L.teclaVK = teclaVK

local function definirMacro(nome, icone, corpo)
    if emCombate() or not (GetMacroIndexByName and CreateMacro) then return false end
    local indice = GetMacroIndexByName(nome) or 0
    if indice > 0 then
        local atual = GetMacroBody and GetMacroBody(indice)
        if atual ~= corpo then EditMacro(indice, nome, icone, corpo) end
    else
        indice = CreateMacro(nome, icone, corpo, nil) or 0
        if indice == 0 then
            print('SanTTos Leilão: não consegui criar o macro ' .. nome .. ' (limite de macros gerais cheio?).')
            return false
        end
    end
    if not GetBindingKey('MACRO ' .. nome) then
        for _, tecla in ipairs(TECLAS) do
            local acao = GetBindingAction(tecla)
            if not acao or acao == '' then
                SetBindingMacro(tecla, nome)
                SaveBindings(GetCurrentBindingSet and GetCurrentBindingSet() or 1)
                break
            end
        end
    end
    return true
end

-- Corpo do STFLeilao: com o leilão ou o correio aberto, um passo; fechado e com item comprado
-- na bolsa, desencanta o próximo.
function L.sincronizarMacro()
    if emCombate() or agora() < macrosProntosEm then pendente = true return end
    pendente = false
    local primeiro, total = L.proximoParaDesencantar()
    local corpo = CORPO_PASSO
    if primeiro and not leilaoAberto() and not correioAberto() then
        alvoDE = primeiro[3]
        corpo = '/cast ' .. (spellName(DESENCANTAR) or 'Disenchant') .. '\n/use ' .. primeiro[1] .. ' ' .. primeiro[2]
    elseif not primeiro then
        alvoDE = nil
    else
        alvoDE = primeiro[3]
    end
    corpoDE = corpo ~= CORPO_PASSO and corpo or nil
    if GetMacroIndexByName and (GetMacroIndexByName(MACRO_PASSO) or 0) > 0 then
        definirMacro(MACRO_PASSO, 'INV_Enchant_Disenchant', corpo)
    end
    if primeiro then
        botaoDE:SetAttribute('macrotext', '/cast ' .. (spellName(DESENCANTAR) or 'Disenchant') .. '\n/use '
            .. primeiro[1] .. ' ' .. primeiro[2])
        botaoDE:SetText('Desencantar (' .. total .. ')')
        botaoDE:Show()
    else
        botaoDE:Hide()
    end
end
L.atualizarDesencanto = L.sincronizarMacro

function L.criarMacros()
    if emCombate() then print('SanTTos Leilão: saia do combate primeiro.') return end
    local nome = db.leiloeiro
    if not nome then print('SanTTos Leilão: selecione o leiloeiro e digite /leilao leiloeiro.') return end
    local ok = definirMacro(MACRO_PASSO, 'INV_Enchant_Disenchant', CORPO_PASSO)
        and definirMacro(MACRO_ESS, 'INV_Enchant_EssenceMagicSmall', "/run SanTTosLeilao_Modo('essencia')\n/targetexact " .. nome)
        and definirMacro(MACRO_PO, 'INV_Enchant_DustStrange', "/run SanTTosLeilao_Modo('po')\n/targetexact " .. nome)
    if ok then
        L.sincronizarMacro()
        print('SanTTos Leilão: leiloeiro "' .. nome .. '" salvo. Macros STFLeilao, STFLeilaoEss e STFLeilaoPo prontos.')
    end
end

function SanTTosLeilao_Modo(modo)
    if MODOS[modo] and cfg.modo ~= modo then
        cfg.modo = modo
        db.cfg.modo = modo
        rodada, ofertas, compra = {}, {}, nil
    end
end

-- O app aperta o atalho do STFLeilao. Cada aperto faz uma coisa só.
function SanTTosLeilao_Passo()
    seq = (seq + 1) % 65536
    if leilaoAberto() then
        if compra and compra.leilao then
            L.comprar()
        elseif compra then
            if agora() - (compra.desde or 0) > 6 then proximaOferta() end   -- a conferência não respondeu
        elseif procurando then
            if agora() - procurouEm > 40 then procurando = false end
        elseif #ofertas > 0 then
            L.comprar()
        elseif not rodada.procurou then
            L.iniciarRodada()
        else
            rodada.fim = true
            if C_AuctionHouse and C_AuctionHouse.CloseAuctionHouse then C_AuctionHouse.CloseAuctionHouse() end
        end
    elseif correioAberto() then
        L.resgatar()
    elseif not emCombate() then
        -- Na frente da caixa de correio: a Tecla de interação precisa do destaque ligado.
        local set = (C_CVar and C_CVar.SetCVar) or SetCVar
        if set then set('SoftTargetInteract', '3'); softLigado = true end
    end
end

-- Itens comprados que ainda não chegaram na bolsa (estão no correio).
function L.compradosAReceber()
    local total = 0
    for _, n in pairs(db.paraDesencantar) do total = total + n end
    return total
end

function L.rodadaAcabou()
    return rodada.procurou and not procurando and not compra and #ofertas == 0 and true or false
end

-- ------------------------------------------------------------------ linha 5 da faixa (para o app)
-- Mesma paleta e escala da faixa do SanTTos Farm Telemetry, logo abaixo da linha 4.
local LINHA_MAGIC = 0x534C4C
L.BITS = {AH = 1, MAIL = 2, PROCURANDO = 4, CONFERINDO = 8, ARMADO = 16, RODADA_FIM = 32, CORREIO_FIM = 64,
          CHEIO = 128, SEM_AUCTIONATOR = 256, SEM_PRECO = 512, LIMITE = 1024, CONJURANDO = 2048, MACROS = 4096,
          SEM_LEILOEIRO = 8192, COMBATE = 16384, SEM_OURO = 32768}
local B = L.BITS

local function xor24(a, b)
    local r, p = 0, 1
    while a > 0 or b > 0 do
        if a % 2 ~= b % 2 then r = r + p end
        a, b, p = floor(a / 2), floor(b / 2), p * 2
    end
    return r
end
function L.crc(valores)
    local crc = 0xB704CE
    for _, v in ipairs(valores) do
        for shift = 2, 0, -1 do
            crc = xor24(crc, (floor(v / 256 ^ shift) % 256) * 65536)
            for _ = 1, 8 do
                local topo = crc >= 8388608
                crc = (crc * 2) % 16777216
                if topo then crc = xor24(crc, 0x864CFB) end
            end
        end
    end
    return crc
end

local batida = 0
function L.valoresDaLinha()
    local estado = 0
    local function liga(bit, cond) if cond then estado = estado + bit end end
    local _, pendentes = L.proximoParaDesencantar()
    local casting = UnitCastingInfo and UnitCastingInfo('player')
    liga(B.AH, leilaoAberto())
    liga(B.MAIL, correioAberto())
    liga(B.PROCURANDO, procurando)
    liga(B.CONFERINDO, compra ~= nil and compra.leilao == nil)
    liga(B.ARMADO, compra ~= nil and compra.leilao ~= nil)
    liga(B.RODADA_FIM, L.rodadaAcabou())
    liga(B.CORREIO_FIM, correio.fim)
    liga(B.CHEIO, correio.cheio)
    liga(B.SEM_AUCTIONATOR, erro == 'sem_auctionator' or erro == 'sem_api')
    liga(B.SEM_PRECO, erro == 'sem_preco')
    liga(B.LIMITE, erro == 'limite')
    liga(B.CONJURANDO, casting ~= nil)
    liga(B.MACROS, GetMacroIndexByName and (GetMacroIndexByName(MACRO_PASSO) or 0) > 0)
    liga(B.SEM_LEILOEIRO, not db.leiloeiro)
    liga(B.COMBATE, emCombate())
    liga(B.SEM_OURO, erro == 'sem_ouro')
    batida = (batida + 1) % 16777216
    local valores = {LINHA_MAGIC, 1, batida, estado, teclaVK(MACRO_PASSO), teclaVK(MACRO_ESS), teclaVK(MACRO_PO),
                     min(pendentes, 16777215), min(#ofertas, 16777215), comprados % 16777216, seq,
                     min(livres(), 255), MODOS[cfg.modo] or 0, min(floor(gasto / 100), 16777215),
                     corpoDE and 1 or 0, min(math.max(L.compradosAReceber() - pendentes, 0), 16777215), 0}
    valores[18] = L.crc(valores)
    return valores
end

local base = _G.SanTTosFarmTelemetryFrame
local faixa5 = CreateFrame('Frame', 'SanTTosLeilaoFaixa', base or UIParent)
faixa5:SetPoint('TOPLEFT', base or UIParent, 'TOPLEFT', 0, -24)
faixa5:SetSize(216, 6)
faixa5:SetFrameStrata('TOOLTIP')
if faixa5.SetFrameLevel then faixa5:SetFrameLevel(10000) end
if not base and UIParent.GetEffectiveScale then
    local f = UIParent:GetEffectiveScale()
    if f and f > 0 then faixa5:SetScale(1 / f) end
end
local celulas = {}
for i = 1, 36 do
    local c = faixa5:CreateTexture(nil, 'OVERLAY')
    c:SetPoint('TOPLEFT', faixa5, 'TOPLEFT', (i - 1) * 6, 0)
    c:SetSize(6, 6)
    celulas[i] = c
end
L.celulas = celulas
local function pintar(celula, v)
    celula:SetColorTexture(floor(v / 256) % 16 / 15, floor(v / 16) % 16 / 15, v % 16 / 15, 1)
end
function L.pintarLinha()
    local valores = L.valoresDaLinha()
    for i, v in ipairs(valores) do
        pintar(celulas[2 * i - 1], floor(v / 4096))
        pintar(celulas[2 * i], v % 4096)
    end
end
local acumulado = 0
faixa5:SetScript('OnUpdate', function(_, dt)
    acumulado = acumulado + (dt or 0)
    if acumulado >= 0.1 then
        acumulado = 0
        L.pintarLinha()
        L.verificarConferencia()
        if pendente then L.sincronizarMacro() end
    end
end)

-- ------------------------------------------------------------------ eventos
local eventos = CreateFrame('Frame')
L.eventos = eventos
for _, nome in ipairs({'ADDON_LOADED', 'PLAYER_LOGIN', 'PLAYER_ENTERING_WORLD', 'AUCTION_HOUSE_SHOW', 'AUCTION_HOUSE_CLOSED',
                       'AUCTION_HOUSE_BROWSE_RESULTS_UPDATED', 'AUCTION_HOUSE_BROWSE_RESULTS_ADDED',
                       'ITEM_SEARCH_RESULTS_UPDATED', 'COMMODITY_SEARCH_RESULTS_UPDATED', 'BAG_UPDATE_DELAYED',
                       'PLAYER_REGEN_ENABLED',
                       'UNIT_SPELLCAST_SUCCEEDED', 'UNIT_SPELLCAST_FAILED', 'UI_ERROR_MESSAGE', 'MAIL_SHOW',
                       'MAIL_CLOSED'}) do
    pcall(eventos.RegisterEvent, eventos, nome)
end

local function carregar()
    SanTTosLeilaoDB = SanTTosLeilaoDB or {}
    db = SanTTosLeilaoDB
    db.paraDesencantar = db.paraDesencantar or {}
    db.naoDesencanta = db.naoDesencanta or {}
    db.cfg = db.cfg or {}
    for k, v in pairs(PADRAO) do cfg[k] = db.cfg[k] or v end
end
carregar()

local falhas = {}
function L.recusar(itemID)
    db.naoDesencanta[itemID] = true
    db.paraDesencantar[itemID] = nil
    falhas[itemID] = nil
    print('SanTTos Leilão: esse item não desencanta. Não compro mais ele.')
    if alvoDE == itemID then alvoDE = nil end
    L.sincronizarMacro()
end

local function recusaDesencanto(mensagem)
    if type(mensagem) ~= 'string' then return false end
    local m = mensagem:lower()
    for _, t in ipairs(textos(SPELL_FAILED_CANT_BE_DISENCHANTED, 'Item cannot be disenchanted',
                              'Cannot be disenchanted', 'Não pode ser desencantado')) do
        if m == t then return true end
    end
    return false
end

eventos:SetScript('OnEvent', function(_, evento, a, b, c)
    if evento == 'ADDON_LOADED' and a == 'SanTTosLeilao' then
        carregar()
    elseif evento == 'PLAYER_LOGIN' or evento == 'PLAYER_ENTERING_WORLD' then
        macrosProntosEm = agora() + 8      -- deixa o WoW montar a interface antes de mexer em macro
        pendente = true
    elseif evento == 'BAG_UPDATE_DELAYED' then
        L.sincronizarMacro()
    elseif evento == 'PLAYER_REGEN_ENABLED' then
        if pendente then L.sincronizarMacro() end
    elseif evento == 'UNIT_SPELLCAST_SUCCEEDED' then
        if a == 'player' and c == DESENCANTAR and alvoDE then
            local n = (db.paraDesencantar[alvoDE] or 1) - 1
            db.paraDesencantar[alvoDE] = n > 0 and n or nil
            alvoDE = nil
        end
    elseif evento == 'UNIT_SPELLCAST_FAILED' then
        -- Desencanto falhou duas vezes no mesmo item (parado, fora de combate): não desencanta.
        if a == 'player' and c == DESENCANTAR and alvoDE then
            falhas[alvoDE] = (falhas[alvoDE] or 0) + 1
            if falhas[alvoDE] >= 2 then L.recusar(alvoDE) end
        end
    elseif evento == 'UI_ERROR_MESSAGE' then
        -- O jogo recusou o desencanto: esse item nunca mais é comprado.
        local mensagem = type(b) == 'string' and b or a
        if alvoDE and recusaDesencanto(mensagem) then L.recusar(alvoDE) end
    elseif evento == 'AUCTION_HOUSE_SHOW' then
        L.ahAberto = true
        janela:ClearAllPoints()
        if AuctionHouseFrame then
            janela:SetPoint('TOPLEFT', AuctionHouseFrame, 'TOPRIGHT', 6, 0)
        else
            janela:SetPoint('CENTER')
        end
        ofertas, compra, rodada, erro = {}, nil, {}, nil
        avisar(temAuctionator() and ('Modo: ' .. NOME_MODO[cfg.modo] .. '. Clique em Procurar.')
            or 'Auctionator não encontrado. Instale e ligue o Auctionator.')
        desenhar()
        janela:Show()
        L.sincronizarMacro()
    elseif evento == 'AUCTION_HOUSE_CLOSED' then
        L.ahAberto = false
        janela:Hide()
        procurando, compra, conferencia = false, nil, nil
        L.sincronizarMacro()
    elseif evento == 'MAIL_SHOW' then
        L.mailAberto = true
        correio.fim, correio.cheio = false, false
        L.sincronizarMacro()
    elseif evento == 'MAIL_CLOSED' then
        L.mailAberto = false
        if softLigado and not emCombate() then
            local set = (C_CVar and C_CVar.SetCVar) or SetCVar
            if set then set('SoftTargetInteract', '0') end
            softLigado = false
        end
        L.sincronizarMacro()
    elseif evento == 'AUCTION_HOUSE_BROWSE_RESULTS_UPDATED' or evento == 'AUCTION_HOUSE_BROWSE_RESULTS_ADDED' then
        if procurando then analisar() end
    elseif evento == 'COMMODITY_SEARCH_RESULTS_UPDATED' then
        if L.conferindoMaterial(a) then
            local menor
            for i = 1, (C_AuctionHouse.GetNumCommoditySearchResults and C_AuctionHouse.GetNumCommoditySearchResults(a) or 0) do
                local r = C_AuctionHouse.GetCommoditySearchResultInfo(a, i)
                if r and r.unitPrice and (not menor or r.unitPrice < menor) then menor = r.unitPrice end
            end
            L.precoDoMaterial(a, menor)
        end
    elseif evento == 'ITEM_SEARCH_RESULTS_UPDATED' then
        if type(a) == 'table' and L.conferindoMaterial(a.itemID) then
            -- Material vendido como item comum (não "mercadoria"): menor preço por unidade.
            local menor
            for i = 1, C_AuctionHouse.GetNumItemSearchResults(a) or 0 do
                local r = C_AuctionHouse.GetItemSearchResultInfo(a, i)
                if r and r.buyoutAmount and (r.quantity or 0) > 0 then
                    local unidade = math.floor(r.buyoutAmount / r.quantity)
                    if not menor or unidade < menor then menor = unidade end
                end
            end
            L.precoDoMaterial(a.itemID, menor)
        else
            L.resultadosDoItem(a)
        end
    end
end)

-- ------------------------------------------------------------------ /leilao
local function salvar() for k in pairs(PADRAO) do db.cfg[k] = cfg[k] end end

SLASH_SANTTOSLEILAO1 = '/leilao'
SlashCmdList.SANTTOSLEILAO = function(texto)
    texto = (texto or ''):lower()
    local comando, resto = texto:match('^%s*(%S*)%s*(.-)%s*$')
    local numero = tonumber(resto)
    if comando == 'leiloeiro' then
        local nome = UnitName and UnitName('target')
        if not nome or (UnitCanAttack and UnitCanAttack('player', 'target')) then
            print('SanTTos Leilão: selecione o leiloeiro (NPC) e repita /leilao leiloeiro.')
            return
        end
        db.leiloeiro = nome
        L.criarMacros()
        return
    elseif comando == 'modo' and (resto:find('ess') or resto:find('arma')) then
        SanTTosLeilao_Modo('essencia')
    elseif comando == 'modo' and (resto:find('po') or resto:find('pó') or resto:find('dust') or resto:find('roupa')) then
        SanTTosLeilao_Modo('po')
    elseif comando == 'modo' and resto:find('valor') then
        SanTTosLeilao_Modo('valor')
    elseif comando == 'margem' and numero then
        cfg.margem = numero
    elseif comando == 'lucro' and numero then
        cfg.lucro = floor(numero * 100)      -- digitado em prata
    elseif comando == 'gasto' and numero then
        cfg.gasto = numero                   -- ouro por sessão, 0 = sem limite
    elseif comando == 'zerar' then
        db.paraDesencantar = {}
        L.sincronizarMacro()
    elseif comando == 'esquecer' then
        db.naoDesencanta = {}
    elseif comando ~= '' then
        print('SanTTos Leilão: /leilao leiloeiro (com ele selecionado) · /leilao modo essencia · /leilao modo po · '
            .. '/leilao modo valor · /leilao gasto 100 (ouro, 0 = sem limite) · /leilao zerar')
        return
    end
    salvar()
    local regra = cfg.modo == 'valor' and ('valor do desencanto, margem ' .. cfg.margem .. '%, lucro mínimo ' .. L.dinheiro(cfg.lucro))
        or (NOME_MODO[cfg.modo] .. ', mais barato que o que ele dá')
    print(('SanTTos Leilão: compra %s · gasto máx. %s · gasto nesta sessão %s'):format(
        regra, cfg.gasto > 0 and (cfg.gasto .. 'g') or 'sem limite', L.dinheiro(gasto)))
end
L.cfg = cfg
