-- SanTTos Leilão: acha itens do leilão que valem mais desencantados do que custam.
-- O preço de cada material vem do Auctionator. O addon só procura, confere e
-- prepara: cada compra e cada desencanto é um clique seu (o jogo exige isso).
local L = {}
SanTTosLeilao = L

local floor, min = math.floor, math.min
-- modo 'essencia': compra item verde mais barato que a essência que ele dá (Lesser/Greater Magic Essence etc.)
-- modo 'valor': compra pelo valor médio de tudo que sai no desencanto, com margem e lucro mínimo
local PADRAO = {modo = 'essencia', margem = 25, lucro = 2000, gasto = 0}  -- margem %, lucro mínimo (cobre), gasto máx. (ouro, 0 = sem limite)
local CORTE_LEILAO = 0.05   -- o leilão fica com 5% de cada venda
local ENCANTAMENTO = 333    -- linha de perícia
local DESENCANTAR = 13262   -- feitiço Desencantar
local LINHAS = 8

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

-- Essência que um item verde dá ao desencantar (itemID) e a perícia mínima.
function L.essencia(classe, qualidade, nivel)
    if (classe ~= 2 and classe ~= 4) or qualidade ~= 2 or type(nivel) ~= 'number' or nivel < 5 then return nil end
    local f = faixa(VERDE, nivel)
    return M[f[4]], f[10]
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
function L.preco(itemID)
    local api = Auctionator and Auctionator.API and Auctionator.API.v1
    if not (api and api.GetAuctionPriceByItemID) then return nil end
    local ok, v = pcall(api.GetAuctionPriceByItemID, 'SanTTos Leilao', itemID)
    if ok and type(v) == 'number' and v > 0 then return v end
end

local function temAuctionator()
    return Auctionator and Auctionator.API and Auctionator.API.v1 and Auctionator.API.v1.GetAuctionPriceByItemID
end

local function infoItem(itemID)
    local nome, qualidade, classe, _
    local getInfo = (C_Item and C_Item.GetItemInfo) or GetItemInfo
    if getInfo then nome, _, qualidade = getInfo(itemID) end
    local instant = (C_Item and C_Item.GetItemInfoInstant) or GetItemInfoInstant
    if instant then classe = select(6, instant(itemID)) end
    if not qualidade and C_Item and C_Item.GetItemQualityByID then qualidade = C_Item.GetItemQualityByID(itemID) end
    return nome, qualidade, classe
end

-- Lê o tooltip do item, como o farm lê "Esfolável" no mob: true = o jogo diz que desencanta,
-- false = o jogo diz que não desencanta, nil = o tooltip não diz (não dá para confirmar).
local function semCor(t) return (t:gsub('|c%x%x%x%x%x%x%x%x', ''):gsub('|r', ''):match('^%s*(.-)%s*$')) end
local function padrao(fmt)
    if type(fmt) ~= 'string' then return nil end
    fmt = fmt:gsub('([%(%)%.%-%+%[%]%^%$%?%*])', '%%%1'):gsub('%%%%s', '.+'):gsub('%%%%d', '%%d+')
    return '^' .. fmt .. '$'
end
local tooltipOculto
local function linhasDoTooltip(item)
    local linhas = {}
    if C_TooltipInfo then
        local ok, dados
        if type(item) == 'string' and C_TooltipInfo.GetHyperlink then
            ok, dados = pcall(C_TooltipInfo.GetHyperlink, item)
        elseif C_TooltipInfo.GetItemByID then
            ok, dados = pcall(C_TooltipInfo.GetItemByID, item)
        end
        if ok and type(dados) == 'table' and type(dados.lines) == 'table' then
            for _, l in ipairs(dados.lines) do
                for _, k in ipairs({'leftText', 'rightText'}) do
                    if type(l[k]) == 'string' then linhas[#linhas + 1] = semCor(l[k]) end
                end
            end
            return linhas
        end
    end
    if GameTooltip and CreateFrame then   -- cliente sem C_TooltipInfo: tooltip escondido
        tooltipOculto = tooltipOculto or CreateFrame('GameTooltip', 'SanTTosLeilaoTooltip', UIParent, 'GameTooltipTemplate')
        tooltipOculto:SetOwner(UIParent, 'ANCHOR_NONE')
        local link = type(item) == 'string' and item or ('item:' .. item)
        pcall(tooltipOculto.SetHyperlink, tooltipOculto, link)
        for i = 1, (tooltipOculto.NumLines and tooltipOculto:NumLines() or 0) do
            local fs = _G['SanTTosLeilaoTooltipTextLeft' .. i]
            local t = fs and fs.GetText and fs:GetText()
            if type(t) == 'string' then linhas[#linhas + 1] = semCor(t) end
        end
        tooltipOculto:Hide()
    end
    return linhas
end

function L.desencantavel(item)
    if not item then return nil end
    local nao = {ITEM_DISENCHANT_NOT_DISENCHANTABLE, 'Cannot be disenchanted', 'Não pode ser desencantado'}
    local sim = {ITEM_DISENCHANT_ANY_SKILL, 'Disenchantable', 'Desencantável'}
    local requer = {padrao(ITEM_DISENCHANT_MIN_SKILL), '^Disenchanting requires', '^Desencantar requer', '^Desencantamento requer'}
    for _, linha in ipairs(linhasDoTooltip(item)) do
        local minuscula = linha:lower()
        for _, t in ipairs(nao) do if type(t) == 'string' and minuscula == t:lower() then return false end end
        for _, t in ipairs(sim) do if type(t) == 'string' and minuscula == t:lower() then return true end end
        for _, pat in ipairs(requer) do if pat and linha:find(pat) then return true end end
    end
    return nil
end

local SINAL = {[true] = '|TInterface\\RaidFrame\\ReadyCheck-Ready:14|t',
               [false] = '|TInterface\\RaidFrame\\ReadyCheck-NotReady:14|t',
               desconhecido = '|TInterface\\RaidFrame\\ReadyCheck-Waiting:14|t'}
local function sinal(de) if de == nil then return SINAL.desconhecido end return SINAL[de] end
L.sinal = sinal

local function spellName(id)
    if C_Spell and C_Spell.GetSpellName then return C_Spell.GetSpellName(id) end
    if GetSpellInfo then return (GetSpellInfo(id)) end
end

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

-- ------------------------------------------------------------------ estado
local cfg = {}
local db
local ofertas, compra = {}, nil
local gasto = 0
local procurando = false

local function mesmaChave(a, b)
    return a and b and a.itemID == b.itemID and (a.itemLevel or 0) == (b.itemLevel or 0)
        and (a.itemSuffix or 0) == (b.itemSuffix or 0)
end

local function porPreco()
    local ordem = Enum and Enum.AuctionHouseSortOrder and Enum.AuctionHouseSortOrder.Price or 0
    return {{sortOrder = ordem, reverseSort = false}}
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
            local nome, qualidade, classe = infoItem(chave.itemID)
            local de = L.desencantavel(chave.itemID)
            if de == false then classe = nil end   -- o jogo diz que não desencanta: fica de fora
            local podeDesencantar = function(precisa) return not pericia or pericia == 0 or (precisa or 1) <= pericia end
            if cfg.modo == 'essencia' then
                local essencia, precisa = L.essencia(classe, qualidade, chave.itemLevel)
                local referencia = essencia and L.preco(essencia)
                if referencia and r.minPrice < referencia and podeDesencantar(precisa) then
                    lista[#lista + 1] = {chave = chave, nome = nome, qualidade = qualidade, preco = r.minPrice, de = de,
                                         teto = referencia - 1, lucro = referencia - r.minPrice}
                end
            end
            local valor, precisa = nil, nil
            if cfg.modo ~= 'essencia' then valor, precisa = L.valor(classe, qualidade, chave.itemLevel, L.preco) end
            if valor and podeDesencantar(precisa) then
                local teto = L.teto(valor, cfg)
                if r.minPrice <= teto then
                    lista[#lista + 1] = {chave = chave, nome = nome, qualidade = qualidade, preco = r.minPrice, de = de,
                                         teto = teto, lucro = floor(valor * (1 - CORTE_LEILAO)) - r.minPrice}
                end
            end
        end
    end
    table.sort(lista, function(a, b) return a.lucro > b.lucro end)
    ofertas = lista
    local fim = not C_AuctionHouse.HasFullBrowseResults or C_AuctionHouse.HasFullBrowseResults()
    local aviso = pericia == 0 and '  (este personagem não tem Encantamento)' or ''
    if fim then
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

function L.procurar()
    if not (C_AuctionHouse and C_AuctionHouse.SendBrowseQuery) then
        avisar('Este WoW não tem a casa de leilão nova. O addon não funciona aqui.')
        return
    end
    if not temAuctionator() then
        avisar('Auctionator não encontrado. Instale e ligue o Auctionator.')
        return
    end
    if cfg.modo == 'essencia' then
        if not (L.preco(M.lmagic) or L.preco(M.gmagic)) then
            avisar('O Auctionator ainda não tem preço da Lesser/Greater Magic Essence. Faça um scan completo nele primeiro.')
            return
        end
    elseif not (L.preco(M.strange) or L.preco(M.illusion) or L.preco(M.soul) or L.preco(M.dream)) then
        avisar('O Auctionator ainda não tem preço dos pós. Faça um scan completo nele primeiro.')
        return
    end
    local filtros = {}
    local enum = Enum and Enum.AuctionHouseFilter or {}
    local qualidades = cfg.modo == 'essencia' and {'UncommonQuality'} or {'UncommonQuality', 'RareQuality', 'EpicQuality'}
    for _, nome in ipairs(qualidades) do
        if enum[nome] then filtros[#filtros + 1] = enum[nome] end
    end
    local classes = Enum and Enum.ItemClass or {}
    C_AuctionHouse.SendBrowseQuery({searchString = '', sorts = porPreco(), filters = filtros, minLevel = 0, maxLevel = 0,
        itemClassFilters = {{classID = classes.Armor or 4}, {classID = classes.Weapon or 2}}})
    ofertas, compra, procurando = {}, nil, true
    avisar('Procurando…')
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
        if GetMoney and GetMoney() < preco then avisar('Ouro insuficiente.') return end
        if cfg.gasto > 0 and gasto + preco > cfg.gasto * 10000 then
            avisar('Chegou no limite de gasto (' .. cfg.gasto .. 'g). Mude com /leilao gasto.')
            return
        end
        C_AuctionHouse.PlaceBid(leilao.auctionID, preco)
        gasto = gasto + preco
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
    compra = {oferta = oferta, fila = {}}
    C_AuctionHouse.SendSearchQuery(oferta.chave, porPreco(), true)
    avisar('Conferindo ' .. (oferta.nome or 'o item') .. '…')
    desenhar()
end

-- Deixa o leilão pronto para o clique de compra e mostra o sinal de desencanto.
function L.prepararLeilao(leilao)
    compra.leilao, compra.de = leilao, leilao.de
    local nome = compra.oferta.nome or 'Item'
    if leilao.de then
        avisar(sinal(true) .. ' ' .. nome .. ' desencanta (confirmado no tooltip). ' .. #compra.fila .. ' à venda.')
    else
        avisar(sinal(nil) .. ' ' .. nome .. ': o jogo não mostrou se desencanta. Confira antes de comprar.')
    end
    desenhar()
end

function L.resultadosDoItem(chave)
    if not compra or compra.leilao or not mesmaChave(chave, compra.oferta.chave) then return end
    local fila, recusados = {}, 0
    for i = 1, C_AuctionHouse.GetNumItemSearchResults(chave) or 0 do
        local r = C_AuctionHouse.GetItemSearchResultInfo(chave, i)
        if r and r.buyoutAmount and r.buyoutAmount <= compra.oferta.teto and (r.quantity or 1) == 1
                and not r.containsOwnerItem then
            r.de = L.desencantavel(r.itemLink)
            if r.de == nil then r.de = compra.oferta.de end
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

botaoProcurar:SetScript('OnClick', function() L.procurar() end)
botaoComprar:SetScript('OnClick', function() L.comprar() end)

-- ------------------------------------------------------------------ desencantar (botão seguro: um clique por item)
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
local alvoDE, pendente = nil, false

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

function L.atualizarDesencanto()
    if InCombatLockdown and InCombatLockdown() then pendente = true return end
    pendente = false
    local primeiro, total = L.proximoParaDesencantar()
    if primeiro then
        alvoDE = primeiro[3]
        botaoDE:SetAttribute('macrotext', '/cast ' .. (spellName(DESENCANTAR) or 'Disenchant') .. '\n/use '
            .. primeiro[1] .. ' ' .. primeiro[2])
        botaoDE:SetText('Desencantar (' .. total .. ')')
        botaoDE:Show()
    else
        alvoDE = nil
        botaoDE:Hide()
    end
end

-- ------------------------------------------------------------------ eventos
local eventos = CreateFrame('Frame')
L.eventos = eventos
for _, nome in ipairs({'ADDON_LOADED', 'PLAYER_LOGIN', 'AUCTION_HOUSE_SHOW', 'AUCTION_HOUSE_CLOSED',
                       'AUCTION_HOUSE_BROWSE_RESULTS_UPDATED', 'AUCTION_HOUSE_BROWSE_RESULTS_ADDED',
                       'ITEM_SEARCH_RESULTS_UPDATED', 'BAG_UPDATE_DELAYED', 'PLAYER_REGEN_ENABLED',
                       'UNIT_SPELLCAST_SUCCEEDED'}) do
    pcall(eventos.RegisterEvent, eventos, nome)
end

local function carregar()
    SanTTosLeilaoDB = SanTTosLeilaoDB or {}
    db = SanTTosLeilaoDB
    db.paraDesencantar = db.paraDesencantar or {}
    db.cfg = db.cfg or {}
    for k, v in pairs(PADRAO) do cfg[k] = db.cfg[k] or v end
end
carregar()

eventos:SetScript('OnEvent', function(_, evento, a, b, c)
    if evento == 'ADDON_LOADED' and a == 'SanTTosLeilao' then
        carregar()
    elseif evento == 'PLAYER_LOGIN' or evento == 'BAG_UPDATE_DELAYED' then
        L.atualizarDesencanto()
    elseif evento == 'PLAYER_REGEN_ENABLED' then
        if pendente then L.atualizarDesencanto() end
    elseif evento == 'UNIT_SPELLCAST_SUCCEEDED' then
        if a == 'player' and c == DESENCANTAR and alvoDE then
            local n = (db.paraDesencantar[alvoDE] or 1) - 1
            db.paraDesencantar[alvoDE] = n > 0 and n or nil
            alvoDE = nil
        end
    elseif evento == 'AUCTION_HOUSE_SHOW' then
        janela:ClearAllPoints()
        if AuctionHouseFrame then
            janela:SetPoint('TOPLEFT', AuctionHouseFrame, 'TOPRIGHT', 6, 0)
        else
            janela:SetPoint('CENTER')
        end
        ofertas, compra = {}, nil
        avisar(temAuctionator() and 'Clique em Procurar.' or 'Auctionator não encontrado. Instale e ligue o Auctionator.')
        desenhar()
        janela:Show()
    elseif evento == 'AUCTION_HOUSE_CLOSED' then
        janela:Hide()
        procurando, compra = false, nil
    elseif evento == 'AUCTION_HOUSE_BROWSE_RESULTS_UPDATED' or evento == 'AUCTION_HOUSE_BROWSE_RESULTS_ADDED' then
        if procurando then analisar() end
    elseif evento == 'ITEM_SEARCH_RESULTS_UPDATED' then
        L.resultadosDoItem(a)
    end
end)

-- ------------------------------------------------------------------ /leilao
local function salvar() for k in pairs(PADRAO) do db.cfg[k] = cfg[k] end end

SLASH_SANTTOSLEILAO1 = '/leilao'
SlashCmdList.SANTTOSLEILAO = function(texto)
    local comando, numero = (texto or ''):lower():match('^%s*(%S*)%s*(%S*)')
    numero = tonumber(numero)
    if comando == 'modo' and (numero == nil) and texto:lower():find('valor') then
        cfg.modo = 'valor'
    elseif comando == 'modo' and texto:lower():find('ess') then
        cfg.modo = 'essencia'
    elseif comando == 'margem' and numero then
        cfg.margem = numero
    elseif comando == 'lucro' and numero then
        cfg.lucro = floor(numero * 100)      -- digitado em prata
    elseif comando == 'gasto' and numero then
        cfg.gasto = numero                   -- ouro por sessão, 0 = sem limite
    elseif comando == 'zerar' then
        db.paraDesencantar = {}
        L.atualizarDesencanto()
    elseif comando ~= '' then
        print('SanTTos Leilão: /leilao modo essencia · /leilao modo valor · /leilao margem 25 · /leilao lucro 20 (prata) · '
            .. '/leilao gasto 100 (ouro, 0 = sem limite) · /leilao zerar')
        return
    end
    salvar()
    local regra = cfg.modo == 'essencia' and 'mais barato que a essência que o item dá'
        or ('valor do desencanto, margem ' .. cfg.margem .. '%, lucro mínimo ' .. L.dinheiro(cfg.lucro))
    print(('SanTTos Leilão: compra %s · gasto máx. %s · gasto nesta sessão %s'):format(
        regra, cfg.gasto > 0 and (cfg.gasto .. 'g') or 'sem limite', L.dinheiro(gasto)))
end
L.cfg = cfg
