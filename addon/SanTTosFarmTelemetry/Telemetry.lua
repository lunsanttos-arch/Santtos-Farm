-- Apenas leitura de APIs/eventos acessiveis. Nunca compara nem exporta secrets.
local MAX = 16777215
local function plain(value, expected)
    if issecretvalue then
        local ok, secret = pcall(issecretvalue, value)
        if not ok or secret then return nil end
    end
    if type(value) ~= expected then return nil end
    return value
end
local function call(fn, ...)
    if type(fn) ~= 'function' then return nil end
    local ok,a,b,c,d,e,f,g,h = pcall(fn, ...)
    if not ok then return nil end
    return a,b,c,d,e,f,g,h
end
-- 0.7.21: última ação sensível tentada, para explicar um bloqueio do WoW.
local lastAct, lastActAt = nil, 0
local actHistory = {}
local function act(label, fn, ...)
    lastAct, lastActAt = label, (GetTime and GetTime() or 0)
    table.insert(actHistory, 1, {label, lastActAt})
    if #actHistory > 6 then table.remove(actHistory) end
    return call(fn, ...)
end
local function number(value)
    value = plain(value, 'number')
    if not value or value ~= value or value < 0 or value > MAX then return nil end
    return math.floor(value)
end
local function boolean(value)
    if plain(value, 'boolean') == nil then return nil end
    return value
end
local function text(value) return plain(value, 'string') end
-- 0.7.22: logo depois de entrar no mundo o WoW ainda monta a própria interface; mexer em
-- macro nesse momento pode "sujar" o código da Blizzard (aviso UNKNOWN() proibida). Os macros
-- só são mexidos 8 s depois de entrar no mundo, e só quando o texto realmente muda.
local macrosReadyAt = 0
local function macrosReady() return (GetTime and GetTime() or 0) >= macrosReadyAt end
local function editMacro(index, name, icon, body)
    local current = text(call(GetMacroBody, index))
    if current and current:gsub('%s+$', '') == body:gsub('%s+$', '') then return end
    return act('EditMacro '..tostring(name), EditMacro, index, name, icon, body)
end
local function nextCount(value) return (value + 1) % 65536 end
local function hash(value)
    local total = 0
    for i = 1, #value do total = (total * 31 + value:byte(i)) % MAX end
    return total
end
local function identity(unit)
    local guid = text(call(UnitGUID, unit))
    if not guid then return 0, 0, nil end
    local id = guid:match('^Creature%-%d+%-%d+%-%d+%-%d+%-(%d+)%-')
    return tonumber(id) or 0, hash(guid), guid
end
local function spellName(id)
    if C_Spell and C_Spell.GetSpellName then return text(call(C_Spell.GetSpellName, id)) end
    return text(call(GetSpellInfo, id))
end
local skinIDs = {[8613]=true, [8617]=true, [8618]=true, [10768]=true}
local function isSkin(id)
    if skinIDs[id] then return true end
    local name, known = spellName(id), spellName(8613)
    return name ~= nil and known ~= nil and name == known
end
local function skinSkill()
    if type(GetProfessions) == 'function' and type(GetProfessionInfo) == 'function' then
        local profs = {call(GetProfessions)}
        for _, index in pairs(profs) do
            local name, icon, rank, maxrank, spells, offset, skill = call(GetProfessionInfo, index)
            skill, rank = number(skill), number(rank)
            if skill == 393 and rank then return rank end
        end
    end
    local count = number(call(GetNumSkillLines)) or 0
    local knownName = spellName(8613)
    for index=1,count do
        local name, header, expanded, rank = call(GetSkillLineInfo, index)
        name, rank = text(name), number(rank)
        if name and rank and knownName and name == knownName then return rank end
    end
    return 0
end
local function keyVK(binding)
    local key = text(call(GetBindingKey, binding))
    if not key then return 0 end
    if #key == 1 and key:match('^[A-Z0-9]$') then return key:byte() end
    local special = {TAB=9, SPACE=32, UP=38, DOWN=40, LEFT=37, RIGHT=39}
    if special[key] then return special[key] end
    local f = tonumber(key:match('^F(%d+)$'))
    if f and f >= 1 and f <= 12 and f ~= 8 then return 111+f end
    local pad = tonumber(key:match('^NUMPAD(%d)$'))
    if pad then return 96+pad end
    return 0
end
local function cvar(name)
    local value = text(call(GetCVar, name))
    return value == '1' and 1 or 0
end
-- 27/12: mana do Druida em % + 1 (0 = desconhecida), para a poção de mana. Em forma animal o
-- cliente pode não informar a mana: aí vai 0 e o app não usa a poção.
local function manaValue()
    local maxMana = number(call(UnitPowerMax, 'player', 0)) or 0
    if maxMana <= 0 then return 0 end
    local mana = number(call(UnitPower, 'player', 0))
    if not mana then return 0 end
    if mana == 0 and (number(call(UnitPowerType, 'player')) or 0) ~= 0 then return 0 end
    return math.floor(math.min(100, math.max(0, mana*100/maxMana))+.5)+1
end
-- Consulta apenas texto publico do tooltip do alvo morto. Valores secretos
-- tornam o resultado desconhecido; nao ha leitura de memoria ou contorno.
local function corpseSkinState()
    if not C_TooltipInfo or type(C_TooltipInfo.GetUnit) ~= 'function' then return nil end
    local data=plain(call(C_TooltipInfo.GetUnit,'target',false),'table')
    if not data then return nil end
    local lines=plain(data.lines,'table')
    if not lines then return nil end
    local readable,unknown=0,false
    local localized=text(_G.UNIT_SKINNABLE) or text(_G.SKINNABLE)
    for _, raw in ipairs(lines) do
        local line=plain(raw,'table')
        if not line then unknown=true
        else
            for _, key in ipairs({'leftText','rightText'}) do
                local value=line[key]
                local clean=text(value)
                if not clean then
                    if type(value)~='nil' then unknown=true end
                else
                        clean=clean:gsub('|c%x%x%x%x%x%x%x%x',''):gsub('|r',''):match('^%s*(.-)%s*$')
                        readable=readable+1
                        if (localized and clean==localized) or clean:lower()=='esfolável' or clean:lower()=='skinnable' then return true end
                end
            end
        end
    end
    if readable>0 and not unknown then return false end
    return nil
end
local frame = CreateFrame('Frame', 'SanTTosFarmTelemetryFrame', UIParent)
frame:SetPoint('TOPLEFT', UIParent, 'TOPLEFT', 0, 0)
frame:SetSize(216, 24)
call(frame.SetAlpha,frame,1)
call(frame.SetIgnoreParentAlpha,frame,true)
call(frame.SetFrameLevel,frame,10000)
frame:SetFrameStrata('TOOLTIP')
frame:EnableMouse(false)
local function scale()
    local factor = UIParent:GetEffectiveScale()
    if factor and factor > 0 then frame:SetScale(1/factor) end
end
scale()
-- Protocolo 2: 16 niveis por canal, paleta de referencia e CRC24.
-- Linha 1 = marcadores/paleta; linhas 2 e 3 = 72 celulas de dados.
local cells = {}
local function texture(column, row)
    local cell = frame:CreateTexture(nil, 'OVERLAY')
    cell:SetPoint('TOPLEFT', frame, 'TOPLEFT', column*6, -row*6)
    cell:SetSize(6, 6)
    return cell
end
local pilot=0xD59A
for column=0,35 do
    local value
    if column < 4 then value=(column%2 == 0) and 1 or 0
    elseif column < 20 then value=(column-4)/15
    else value=math.floor(pilot/2^(35-column))%2 end
    texture(column,0):SetColorTexture(value,value,value,1)
end
for i=1,72 do cells[i]=texture((i-1)%36,1+math.floor((i-1)/36)) end
-- Linha 4 (0.7.0): navegacao e rendimento, com assinatura e CRC proprios.
-- Addons antigos nao a desenham; o app continua funcionando sem rota.
local navCells = {}
for i=1,36 do navCells[i]=texture(i-1,3) end
local function xor24(a,b)
    local result, power=0,1
    while a > 0 or b > 0 do
        if a%2 ~= b%2 then result=result+power end
        a=math.floor(a/2); b=math.floor(b/2); power=power*2
    end
    return result
end
local function checksum(values)
    local crc=0xB704CE
    for _, value in ipairs(values) do
        for shift=2,0,-1 do
            local byte=math.floor(value/256^shift)%256
            crc=xor24(crc,byte*65536)
            for bit=1,8 do
                local top=crc >= 8388608
                crc=(crc*2)%16777216
                if top then crc=xor24(crc,0x864CFB) end
            end
        end
    end
    return crc
end
local function paint(cell,value)
    cell:SetColorTexture(math.floor(value/256)%16/15,math.floor(value/16)%16/15,value%16/15,1)
end
local state = {heartbeat=0, loot=0, lootOpenSeq=0, bag=0, cast=0, lastSpell=0,
    skin=0, skinNpc=0, skinToken=0, skinRank=0, casting=0, lootOpen=false,
    error=0, errorKind=0, pendingNpc=0, pendingToken=0, pendingLevel=0, pendingCast=nil}
-- Estados observados em eventos publicos. Ausencia de evento nao significa
-- parado/fora de combate. Nao sao recuperados valores de APIs secretas.
local observedCombat, observedMoving = nil, nil
-- Rendimento aprendido no jogo: o que cada tipo de NPC entregou na esfola e no saque.
local yieldState = {seq=0, skinNpc=0, skinAt=-100}
local session = (math.floor((call(GetTime) or 0)*1000)+1) % MAX
local function database()
    if type(SanTTosFarmDB) ~= 'table' then SanTTosFarmDB = {} end
    if type(SanTTosFarmDB.known) ~= 'table' then SanTTosFarmDB.known = {} end
    return SanTTosFarmDB
end
local function pickSkinCorpse()
    if boolean(call(UnitIsDeadOrGhost, 'target')) then
        local id, token = identity('target')
        -- Só aprende com o cadáver selecionado. Outro cadáver sob o cursor é ambíguo.
        if boolean(call(UnitIsDeadOrGhost, 'mouseover')) then
            local mouseID, mouseToken = identity('mouseover')
            if mouseID ~= id or mouseToken ~= token then return 0,0,0 end
        end
        if id > 0 then return id, token, number(call(UnitLevel,'target')) or 0 end
    end
    return 0, 0, 0
end
local function errorKind(message)
    local function equal(name) return type(_G[name]) == 'string' and message == _G[name] end
    if equal('ERR_OUT_OF_RANGE') or equal('SPELL_FAILED_OUT_OF_RANGE') or equal('ERR_LOOT_TOO_FAR')
        or equal('ERR_USE_TOO_FAR') or equal('ERR_TOO_FAR_TO_INTERACT') then return 1 end
    if equal('SPELL_FAILED_UNIT_NOT_INFRONT') or equal('ERR_BADATTACKFACING') then return 2 end
    if equal('ERR_INV_FULL') or equal('ERR_INVENTORY_FULL') then return 3 end
    if equal('SPELL_FAILED_TARGET_NOT_LOOTED') or equal('ERR_LOOT_DIDNT_KILL') then return 4 end
    if equal('SPELL_FAILED_TARGET_UNSKINNABLE') then return 5 end
    if equal('SPELL_FAILED_MIN_SKILL') or equal('SPELL_FAILED_REQUIRES_SPELL_FOCUS') then return 6 end
    return 7
end
local function yieldEntry(npc)
    local db=database()
    if type(db.yield) ~= 'table' then db.yield={} end
    local entry=db.yield[npc]
    if type(entry) ~= 'table' then entry={kills=0, skins=0, body={}, skin={}, names={}}; db.yield[npc]=entry end
    return entry
end
-- Le os itens da janela de saque (APIs publicas de loot) e soma por tipo de NPC.
-- ------------------------------------------------------------------ caderno diário (0.7.15)
-- SanTTosFarmDB.ledger["2026-12-03"] = abates, esfolas, itens da esfola e do saque, moedas
-- saqueadas, vendas no vendedor, conserto, envios pelo correio. O app monta a rentabilidade.
local function ledgerDay()
    local db = database()
    if type(db.ledger) ~= 'table' then db.ledger = {} end
    local day = (type(date) == 'function' and date('%Y-%m-%d')) or 'hoje'
    local d = db.ledger[day]
    if type(d) ~= 'table' then
        d = {kills=0, skins=0, loot={}, skin={}, names={}, coin=0, sold=0, repair=0, mailed={}, mails=0,
             postage=0, crafted=0}
        db.ledger[day] = d
        -- guarda só os últimos 60 dias
        local days = {}
        for key in pairs(db.ledger) do days[#days+1] = key end
        table.sort(days)
        for i = 1, #days - 60 do db.ledger[days[i]] = nil end
    end
    return d
end
local ledgerMoney = nil
local function ledgerMoneyEvent(merchantOpen)
    local money = number(call(GetMoney))
    if not money then return end
    if ledgerMoney and money > ledgerMoney and not merchantOpen then
        local d = ledgerDay()
        d.coin = d.coin + (money - ledgerMoney)      -- moedas do saque (e recompensas fora do vendedor)
    end
    ledgerMoney = money
end
local function recordYield()
    local now=call(GetTime) or 0
    local fromSkin=yieldState.skinNpc > 0 and now-yieldState.skinAt < 4
    local npc=fromSkin and yieldState.skinNpc or 0
    if not fromSkin and boolean(call(UnitIsDeadOrGhost,'target')) then npc=identity('target') end
    if npc <= 0 then return end
    local entry=yieldEntry(npc)
    local unitName=text(call(UnitName,'target'))
    if unitName then entry.name=unitName end
    local bucket=fromSkin and entry.skin or entry.body
    if fromSkin then entry.skins=entry.skins+1; yieldState.skinNpc=0 else entry.kills=entry.kills+1 end
    local day=ledgerDay()
    if fromSkin then day.skins=day.skins+1 else day.kills=day.kills+1 end
    local dayBucket=fromSkin and day.skin or day.loot
    local count=number(call(GetNumLootItems)) or 0
    for slot=1,count do
        local link=text(call(GetLootSlotLink,slot))
        local _, name, quantity=call(GetLootSlotInfo,slot)
        local item=link and tonumber(link:match('item:(%d+)'))
        quantity=number(quantity) or 1
        if item then
            bucket[item]=(bucket[item] or 0)+quantity
            dayBucket[item]=(dayBucket[item] or 0)+quantity
            if text(name) then day.names[item]=text(name) end
            if fromSkin and type(SanTTosFarmDB.skinItems) == 'table' then SanTTosFarmDB.skinItems[item]=true end
            name=text(name); if name then entry.names[item]=name end
        end
    end
    yieldState.seq=nextCount(yieldState.seq)
end
local function auraEating()
    local names={Food=true, Drink=true, Comida=true, Bebida=true, ['Comida e Bebida']=true, ['Food & Drink']=true}
    if C_UnitAuras and type(C_UnitAuras.GetAuraDataByIndex)=='function' then
        for i=1,40 do
            local aura=plain(call(C_UnitAuras.GetAuraDataByIndex,'player',i,'HELPFUL'),'table')
            if not aura then return false end
            local name=text(aura.name)
            if name and names[name] then return true end
        end
        return false
    end
    if type(UnitBuff)=='function' then
        for i=1,40 do
            local name=text(call(UnitBuff,'player',i))
            if not name then return false end
            if names[name] then return true end
        end
        return false
    end
    return nil
end
local function signed(value)
    value=plain(value,'number')
    if not value or value ~= value then return nil end
    local encoded=math.floor(value*10+.5)+8388608
    if encoded < 0 or encoded > MAX then return nil end
    return encoded
end
-- ------------------------------------------------------------------ vendedor e banco (0.7.9)
-- Venda "ampla": cinzas + brancos que não servem. Nunca vende couro/peles (nem nada que já
-- saiu de uma esfola), tecido, consumíveis, itens de missão, bolsas, ferramentas, verdes.
-- Banco: guarda couro, peles, tecido e o que o jogador marcar com /stf guardar.
local NEVER_SELL = {[6948]=true, [7005]=true, [12709]=true, [19901]=true, [2901]=true, [5956]=true,
    [6256]=true, [6365]=true, [6366]=true, [6367]=true, [12225]=true, [19022]=true, [19970]=true}
local LEATHER_IDS = {[2934]=true, [2318]=true, [783]=true, [2319]=true, [4232]=true, [4234]=true,
    [4235]=true, [4304]=true, [8169]=true, [8170]=true, [8171]=true, [15417]=true, [15412]=true,
    [15414]=true, [15408]=true, [15415]=true, [15416]=true, [15410]=true, [7286]=true, [7287]=true,
    [7392]=true, [5082]=true, [6470]=true, [6471]=true, [5784]=true, [5785]=true, [8154]=true,
    [8165]=true, [8167]=true, [8168]=true, [4461]=true, [4231]=true, [4233]=true, [4236]=true}
local CLOTH_IDS = {[2589]=true, [2592]=true, [4306]=true, [4338]=true, [14047]=true, [14256]=true}
-- Classes que nunca saem por regra (só pela lista /stf vender): consumível, bolsa, gema,
-- reagente, munição, receita, aljava, missão, chave, diversos.
local KEEP_CLASS = {[0]=true, [1]=true, [3]=true, [5]=true, [6]=true, [9]=true, [11]=true, [12]=true,
    [13]=true, [15]=true}
-- Bens de troca protegidos: joalheria, tecido, couro, metal/pedra, erva, elemental, encantamento.
local KEEP_TRADE = {[4]=true, [5]=true, [6]=true, [7]=true, [9]=true, [10]=true, [12]=true}
-- Bolsas 0-4 mais a bolsa de reagentes (índice 5 nos clientes novos, onde o couro cai sozinho).
local function lastBag()
    return tonumber(NUM_TOTAL_EQUIPPED_BAG_SLOTS)
        or ((tonumber(NUM_BAG_SLOTS) or 4) + (tonumber(NUM_REAGENTBAG_SLOTS) or 0))
end
local SERVICE_KEYS = {'F7','F6','F9','F10','F11','F12','NUMPAD1','NUMPAD2','NUMPAD3','NUMPAD4','NUMPAD5',
    'NUMPAD6','NUMPAD7','NUMPAD8','NUMPAD9','NUMPAD0'}
local MACROS = {vendor='STFVendedor', bank='STFBanco'}
local vendor = {open=false, selling=false, sold=false, blocked=false, seq=0, timer=0, idle=0, count=0, money=0}
local bank = {open=false, working=false, done=false, full=false, blocked=false, seq=0, timer=0, idle=0, count=0}
-- call() devolve no máximo 8 valores; GetItemInfo e a API antiga de bolsas devolvem mais.
local function callAll(fn, ...)
    if type(fn) ~= 'function' then return nil end
    local function pass(ok, ...)
        if not ok then return nil end
        return ...
    end
    return pass(pcall(fn, ...))
end
local function vendorDB()
    local db = database()
    if type(db.vendor) ~= 'table' then db.vendor = {} end
    for _, list in ipairs({'sellList', 'keepList', 'bankList', 'skinItems'}) do
        if type(db[list]) ~= 'table' then db[list] = {} end
    end
    if db.vendor.whites == nil then db.vendor.whites = true end
    if db.vendor.auto == nil then db.vendor.auto = true end
    if db.vendor.repair == nil then db.vendor.repair = true end
    if db.vendor.wide == nil then db.vendor.wide = true end
    if db.vendor.greens == nil then db.vendor.greens = false end
    if not db.vendor.skinScan and type(db.yield) == 'table' then
        -- Tudo o que já saiu de uma esfola (histórico de rendimento) conta como couro.
        for _, entry in pairs(db.yield) do
            if type(entry) == 'table' and type(entry.skin) == 'table' then
                for item in pairs(entry.skin) do db.skinItems[item] = true end
            end
        end
        db.vendor.skinScan = true
    end
    return db
end
-- Clientes novos tiraram o GetItemInfo global (agora C_Item.GetItemInfo). A classe vem do
-- GetItemInfoInstant (não depende de cache); o preço pode faltar (nil = desconhecido).
local function itemInfo(itemID)
    local instant = (C_Item and C_Item.GetItemInfoInstant) or GetItemInfoInstant
    local _, _, _, _, _, classID, subclassID = callAll(instant, itemID)
    local full = (C_Item and C_Item.GetItemInfo) or GetItemInfo
    local _, _, _, _, _, _, _, _, _, _, price, classID2, subclassID2 = callAll(full, itemID)
    return number(price), number(classID) or number(classID2), number(subclassID) or number(subclassID2)
end
local function isLeather(itemID, classID, subclassID)
    return LEATHER_IDS[itemID] or vendorDB().skinItems[itemID] or (classID == 7 and subclassID == 6) or false
end
local function isCloth(itemID, classID, subclassID)
    return CLOTH_IDS[itemID] or (classID == 7 and subclassID == 5) or false
end
local function shouldBank(itemID)
    if not itemID then return false end
    local db = vendorDB()
    if db.bankList[itemID] then return true end
    local _, classID, subclassID = itemInfo(itemID)
    return isLeather(itemID, classID, subclassID) or isCloth(itemID, classID, subclassID)
end
-- Devolve (vende?, motivo). O motivo aparece no /stf diagnostico.
local function sellDecision(itemID, quality, noValue)
    if not itemID then return false, 'vazio' end
    if noValue then return false, 'sem valor de venda' end
    if NEVER_SELL[itemID] then return false, 'ferramenta/pedra' end
    local db = vendorDB()
    if db.keepList[itemID] then return false, 'lista nunca vender' end
    local price, classID, subclassID = itemInfo(itemID)
    if price == 0 then return false, 'sem valor de venda' end
    if db.sellList[itemID] then return true, 'lista vender' end
    if quality == 0 then return true, 'cinza' end
    if db.bankList[itemID] or isLeather(itemID, classID, subclassID) or isCloth(itemID, classID, subclassID) then
        return false, 'couro/tecido'
    end
    local where = 'classe '..tostring(classID)..'/'..tostring(subclassID)
    if quality == 1 then
        if classID == 2 then
            if subclassID == 20 then return false, 'vara de pesca' end
            return db.vendor.whites, db.vendor.whites and 'arma branca' or 'brancos desligado'
        end
        if classID == 4 then return db.vendor.whites, db.vendor.whites and 'armadura branca' or 'brancos desligado' end
        if db.vendor.wide and classID == 7 and not KEEP_TRADE[subclassID] then return true, 'bem de troca branco' end
        if classID == nil then return false, 'tipo desconhecido' end
        return false, 'branco protegido ('..where..')'
    end
    if quality == 2 and db.vendor.greens and (classID == 2 or classID == 4) then return true, 'verde' end
    return false, 'qualidade '..tostring(quality)..' ('..where..')'
end
local function shouldSell(itemID, quality, noValue)
    local sell = sellDecision(itemID, quality, noValue)
    return sell == true
end
local function containerSlots(bag)
    local fn = (C_Container and C_Container.GetContainerNumSlots) or GetContainerNumSlots
    return number(call(fn, bag)) or 0
end
local function containerFree(bag)
    local fn = (C_Container and C_Container.GetContainerNumFreeSlots) or GetContainerNumFreeSlots
    return number(call(fn, bag)) or 0
end
local function containerItem(bag, slot)
    if C_Container and type(C_Container.GetContainerItemInfo) == 'function' then
        local info = plain(call(C_Container.GetContainerItemInfo, bag, slot), 'table')
        if not info then return nil end
        return number(info.itemID), number(info.quality), info.hasNoValue == true, info.isLocked == true
    end
    local _, _, locked, quality, _, _, _, _, noValue, itemID = callAll(GetContainerItemInfo, bag, slot)
    return number(itemID), number(quality), noValue == true, locked == true
end
-- Usa (clique direito) até 6 itens por vez que passam no filtro; com o vendedor aberto vende,
-- com o banco aberto guarda.
local function moveBatch(filter)
    local moved, pending, waiting = 0, 0, 0
    local use = (C_Container and C_Container.UseContainerItem) or UseContainerItem
    lastAct, lastActAt = 'UseContainerItem (vender/guardar)', (GetTime and GetTime() or 0)
    for bag = 0, lastBag() do
        for slot = 1, containerSlots(bag) do
            local itemID, quality, noValue, locked = containerItem(bag, slot)
            if itemID and filter(itemID, quality, noValue) then
                if locked then
                    pending = pending + 1
                elseif moved < 6 then
                    call(use, bag, slot)
                    moved = moved + 1
                else
                    waiting = waiting + 1
                end
            end
        end
    end
    return moved, pending, waiting
end
local function money(copper)
    copper = copper or 0
    return string.format('%dg %ds %dc', math.floor(copper/10000), math.floor(copper/100)%100, copper%100)
end
local function finishSale()
    vendor.selling, vendor.sold = false, true
    local db = vendorDB()
    local repaired = 0
    if db.vendor.repair and boolean(call(CanMerchantRepair)) then
        local cost, can = call(GetRepairAllCost)
        cost = number(cost) or 0
        if can and cost > 0 and (number(call(GetMoney)) or 0) >= cost then
            act('RepairAllItems', RepairAllItems)
            repaired = cost
        end
    end
    vendor.seq = (vendor.seq + 1) % 256
    local earned = (number(call(GetMoney)) or 0) - vendor.money + repaired
    local day = ledgerDay()
    day.sold = day.sold + math.max(0, earned)
    day.repair = day.repair + repaired
    ledgerMoney = number(call(GetMoney))
    print(string.format('SanTTos: vendeu %d itens por %s%s.', vendor.count, money(math.max(0, earned)),
        repaired > 0 and (' e consertou por '..money(repaired)) or ''))
end
local function bankFree()
    local free = containerFree(-1)
    for bagID = lastBag() + 1, lastBag() + 7 do free = free + containerFree(bagID) end
    return free
end
local function finishBank(full)
    bank.working, bank.done, bank.full = false, true, full
    bank.seq = (bank.seq + 1) % 8
    print('SanTTos: guardou '..bank.count..' itens no banco'..(full and ' (banco cheio!)' or '')..'.')
end
local function serviceTick(dt)
    if vendor.open and vendor.selling and not vendor.blocked then
        vendor.timer = vendor.timer + dt
        if vendor.timer >= .3 then
            vendor.timer = 0
            local moved, pending = moveBatch(shouldSell)
            vendor.count = vendor.count + moved
            if moved == 0 and pending == 0 then
                vendor.idle = vendor.idle + 1
                if vendor.idle >= 2 then finishSale() end
            else
                vendor.idle = 0
            end
        end
    end
    if bank.open and bank.working and not bank.blocked then
        bank.timer = bank.timer + dt
        if bank.timer >= .3 then
            bank.timer = 0
            local hasRoom = bankFree() > 0
            local moved, pending, waiting = 0, 0, 0
            if hasRoom then moved, pending, waiting = moveBatch(shouldBank) end
            bank.count = bank.count + moved
            if moved == 0 and pending == 0 then
                bank.idle = bank.idle + 1
                if bank.idle >= 2 then
                    -- Sobrou couro sem espaço no banco: avisa como banco cheio.
                    local remaining = 0
                    for bagID = 0, lastBag() do
                        for slot = 1, containerSlots(bagID) do
                            local itemID = containerItem(bagID, slot)
                            if itemID and shouldBank(itemID) then remaining = remaining + 1 end
                        end
                    end
                    finishBank(remaining > 0 and not hasRoom)
                end
            else
                bank.idle = 0
            end
        end
    end
end
local function vendorOpened()
    vendor.open, vendor.sold, vendor.blocked = true, false, false
    vendor.selling = vendorDB().vendor.auto and true or false
    vendor.timer, vendor.idle, vendor.count = 0, 0, 0
    vendor.money = number(call(GetMoney)) or 0
end
-- 14/12: com o banco desligado no app, abrir o banco à mão guardava o couro. Agora só guarda
-- quando o próprio app pediu: o macro STFBanco "arma" a guarda antes de o urso abrir o banco.
local BANK_ARM = '\n/run SanTTosFarm_BankArm()'
function SanTTosFarm_BankArm() bank.armedAt = GetTime and GetTime() or 0 end
local function bankOpened()
    local now = GetTime and GetTime() or 0
    local armed = bank.armedAt ~= nil and now - bank.armedAt < 90
    bank.armedAt = nil
    bank.open, bank.done, bank.full, bank.blocked = true, false, false, false
    bank.working, bank.timer, bank.idle, bank.count = armed, 0, 0, 0
end
local function bankMacroUpgrade()
    -- Macros STFBanco feitos antes da 0.7.28 só selecionavam o banqueiro: ganham a linha que arma.
    if bank.upgraded or macrosReadyAt == 0 or boolean(call(InCombatLockdown)) ~= false or not macrosReady() then return end
    bank.upgraded = true
    local index = number(call(GetMacroIndexByName, MACROS.bank)) or 0
    if index == 0 then return end
    local body = text(call(GetMacroBody, index))
    if body and not body:find('SanTTosFarm_BankArm', 1, true) then
        editMacro(index, MACROS.bank, 'INV_Misc_Bag_10', body:gsub('%s+$', '')..BANK_ARM)
    end
end
local function vendorValue()
    local db = vendorDB()
    local state = (vendor.open and 1 or 0) + (vendor.selling and 2 or 0) + (vendor.sold and 4 or 0)
        + (vendor.blocked and 8 or 0) + (db.vendor.auto and 16 or 0) + 32*math.min(vendor.count, 7)
    return state + 256*keyVK('MACRO '..MACROS.vendor) + 65536*vendor.seq
end
local function bankValue()
    local state = (bank.open and 1 or 0) + (bank.working and 2 or 0) + (bank.done and 4 or 0)
        + (bank.full and 8 or 0) + (bank.blocked and 16 or 0)
    return keyVK('MACRO '..MACROS.bank), state + 32*bank.seq
end
local function itemFrom(message)
    local id = tonumber(message:match('item:(%d+)') or message:match('^%s*(%d+)%s*$') or '')
    if id then return id end
    local name = message:match('^%s*(.-)%s*$')
    if name and name ~= '' then
        local _, link = call((C_Item and C_Item.GetItemInfo) or GetItemInfo, name)
        link = text(link)
        if link then return tonumber(link:match('item:(%d+)')) end
    end
    return nil
end
local function setupService(kind)
    local label = kind == 'bank' and 'banqueiro' or 'vendedor'
    if boolean(call(InCombatLockdown)) then print('SanTTos: saia do combate primeiro.'); return end
    local name = text(call(UnitName, 'target'))
    if not name or boolean(call(UnitCanAttack, 'player', 'target')) then
        print('SanTTos: selecione o '..label..' (NPC amigável) e repita o comando.'); return
    end
    local macro, body = MACROS[kind], '/targetexact '..name..(kind == 'bank' and BANK_ARM or '')
    local index = number(call(GetMacroIndexByName, macro)) or 0
    if index > 0 then
        editMacro(index, macro, 'INV_Misc_Bag_10', body)
    else
        index = number(act('CreateMacro '..tostring(macro), CreateMacro, macro, 'INV_Misc_Bag_10', body, nil)) or 0
    end
    if index == 0 then print('SanTTos: não consegui criar o macro (limite de macros gerais cheio?).'); return end
    local key = text(call(GetBindingKey, 'MACRO '..macro))
    if not key then
        for _, candidate in ipairs(SERVICE_KEYS) do
            local action = text(call(GetBindingAction, candidate))
            if not action or action == '' then key = candidate; break end
        end
        if not key then print('SanTTos: F6, F7, F9–F12 e o teclado numérico estão ocupados. Libere uma tecla e repita.'); return end
        act('SetBindingMacro '..tostring(macro), SetBindingMacro, key, macro)
        act('SaveBindings', SaveBindings, number(call(GetCurrentBindingSet)) or 1)
    end
    vendorDB().vendor[kind..'Name'] = name
    print('SanTTos: '..label..' "'..name..'" salvo. Atalho '..key..' seleciona o '..label..'.')
end
-- 31/12: vendedor com conversa (ex.: Ott, em Brill) abre a janela de fala com "I would like to
-- buy from you" em vez da loja, e o app ficava parado ali. Com o vendedor (ou banqueiro) salvo no
-- /stf, o addon escolhe sozinho a opção de comprar (ou do banco).
local GOSSIP_ICONS = {vendor={[132060]=true}, banker={[132050]=true}}
local GOSSIP_WORDS = {vendor={'buy', 'browse', 'goods', 'compr', 'mercador', 'vend'},
    banker={'bank', 'deposit', 'banco', 'cofre'}}
local function gossipMatch(want, icon, label, kind)
    if kind == want or GOSSIP_ICONS[want][tonumber(icon) or -1] then return true end
    label = string.lower(text(label) or '')
    for _, word in ipairs(GOSSIP_WORDS[want]) do
        if label:find(word, 1, true) then return true end
    end
    return false
end
local function gossipService()
    local npc = text(call(UnitName, 'npc')) or text(call(UnitName, 'target'))
    local saved = vendorDB().vendor
    local want
    if npc and npc == saved.vendorName then want = 'vendor'
    elseif npc and npc == saved.bankName then want = 'banker' end
    if not want then return end
    if C_GossipInfo and C_GossipInfo.GetOptions then
        local options = call(C_GossipInfo.GetOptions)
        if type(options) ~= 'table' then return end
        for _, option in ipairs(options) do
            if type(option) == 'table' and gossipMatch(want, option.icon, option.name, option.type) then
                act('SelectOption', C_GossipInfo.SelectOption, option.gossipOptionID or option.orderIndex)
                return
            end
        end
    elseif GetGossipOptions and SelectGossipOption then
        local list = {call(GetGossipOptions)}
        for i = 1, #list, 2 do
            if gossipMatch(want, nil, list[i], list[i+1]) then
                act('SelectGossipOption', SelectGossipOption, (i+1)/2)
                return
            end
        end
    end
end
local LISTS = {vender={'sellList', 'keepList', ' será vendido.'}, naovender={'keepList', 'sellList', ' não será vendido.'},
    guardar={'bankList', nil, ' irá para o banco.'}, naoguardar={nil, 'bankList', ' não irá para o banco.'}}
local SWITCHES = {brancos='whites', venda='auto', consertar='repair', amplo='wide', verdes='greens'}
-- ------------------------------------------------------------------ couro leve (0.7.12)
-- No vendedor: 3 Ruined Leather Scraps -> 1 Light Leather (Couraria). Um macro só, editado
-- pelo addon: fechado = "/cast Couraria" (abre a janela); aberto = "/run SanTTosFarm_Craft()".
local SCRAP, LIGHT, CRAFT_MACRO = 2934, 2318, 'STFCouro'
local LEATHERWORKING = {2108, 3104, 3811, 10662}
local craft = {open=false, working=false, done=false, nothing=false, seq=0, started=0, lastCast=0, made=0}
local function spellName(id)
    if C_Spell and type(C_Spell.GetSpellInfo) == 'function' then
        local info = plain(call(C_Spell.GetSpellInfo, id), 'table')
        if info then return text(info.name) end
    end
    return text(call(GetSpellInfo, id))
end
local function professionName()
    for i = #LEATHERWORKING, 1, -1 do
        local name = spellName(LEATHERWORKING[i])
        local known = (IsPlayerSpell and boolean(call(IsPlayerSpell, LEATHERWORKING[i])))
            or (IsSpellKnown and boolean(call(IsSpellKnown, LEATHERWORKING[i])))
        if name and known then return name end
    end
    return nil
end
local function countItem(itemID)
    local total = 0
    for bagID = 0, lastBag() do
        for slot = 1, containerSlots(bagID) do
            local id = containerItem(bagID, slot)
            if id == itemID then
                local info = C_Container and plain(call(C_Container.GetContainerItemInfo, bagID, slot), 'table')
                total = total + ((info and number(info.stackCount)) or 1)
            end
        end
    end
    return total
end
local function setCraftMacro(body)
    if boolean(call(InCombatLockdown)) then return end
    local index = number(call(GetMacroIndexByName, CRAFT_MACRO)) or 0
    if index > 0 then editMacro(index, CRAFT_MACRO, 'INV_Misc_LeatherScrap_03', body) end
end
local function openBody()
    local name = professionName()
    return name and ('/cast '..name) or '/run print("SanTTos: aprenda Couraria")'
end
-- 08/12: o aviso "janela aberta" ficava ligado de uma vez anterior (o evento de fechar não vinha),
-- o app achava a Couraria aberta, apertava o atalho e nada era fabricado. Agora a janela é conferida
-- pelo próprio quadro na tela; o evento só vale se o cliente não tiver nenhum desses quadros.
-- 14/12: em forma animal (gato/urso) a janela abre mas nada é fabricado: o jogo recusa fabricar
-- metamorfoseado. O atalho sai da forma e fabrica. 16/12: depois o mesmo atalho volta para a
-- forma em que o Druida estava (Felino, no farm do usuário).
local CRAFT_RUN = '/cancelform\n/run SanTTosFarm_Craft()'
local CAT_FORM = 768
local function inForm()
    return (number(call(GetShapeshiftForm)) or 0) > 0
end
local function noteForm()
    -- Guarda a forma atual (antes do /cancelform) para voltar a ela depois de fabricar.
    local index = number(call(GetShapeshiftForm)) or 0
    if index == 0 then return end
    local _, _, _, spellID = call(GetShapeshiftFormInfo, index)
    craft.formSpell = number(spellID) or craft.formSpell
end
local function formBody()
    local id = craft.formSpell
    if not id and (boolean(call(IsSpellKnown, CAT_FORM)) or boolean(call(IsPlayerSpell, CAT_FORM))) then id = CAT_FORM end
    local name = id and spellName(id)
    return name and '/cast '..name or nil
end
local function tradeOpen()
    local known = false
    for _, name in ipairs({'TradeSkillFrame', 'ProfessionsFrame', 'ClassicTradeSkillFrame'}) do
        local f = _G[name]
        if type(f) == 'table' and type(f.IsShown) == 'function' then
            known = true
            local ok, shown = pcall(f.IsShown, f)
            if ok and shown then return true end
        end
    end
    if known then return false end
    return craft.open
end
local function craftMode(open)
    if inForm() then craft.reform = false; noteForm() end
    if craft.reform and (craft.done or not open) and not craft.working then
        local body = formBody()
        if body then return 'form', body end
    end
    if open then return 'run', CRAFT_RUN end
    return 'cast', openBody()
end
local function syncCraftMacro()
    local open = tradeOpen()
    local mode, body = craftMode(open)
    if mode ~= craft.macroOpen and not boolean(call(InCombatLockdown)) and macrosReady() then
        craft.macroOpen = mode
        setCraftMacro(body)
    end
    return open
end
-- Chamado pelo macro (tecla = evento de hardware), com a janela da Couraria aberta.
function SanTTosFarm_Craft()
    if not tradeOpen() then
        print('SanTTos: a janela da Couraria não está aberta; aperte o atalho de novo.')
        syncCraftMacro()
        return
    end
    craft.reform = true               -- o macro tirou a forma animal: depois volta a ela
    local count = math.floor(countItem(SCRAP)/3)
    if count < 1 then craft.nothing = true; craft.done = true; craft.seq = (craft.seq+1)%256; return end
    craft.made = countItem(LIGHT)
    if C_TradeSkillUI and type(C_TradeSkillUI.GetAllRecipeIDs) == 'function'
            and type(C_TradeSkillUI.CraftRecipe) == 'function' then
        for _, recipeID in ipairs(plain(call(C_TradeSkillUI.GetAllRecipeIDs), 'table') or {}) do
            local schematic = plain(call(C_TradeSkillUI.GetRecipeSchematic, recipeID, false), 'table')
            if schematic and number(schematic.outputItemID) == LIGHT then
                call(C_TradeSkillUI.CraftRecipe, recipeID, count)
                craft.working, craft.started = true, GetTime and GetTime() or 0
                return
            end
        end
    end
    for i = 1, number(call(GetNumTradeSkills)) or 0 do
        local link = text(call(GetTradeSkillItemLink, i))
        if link and tonumber(link:match('item:(%d+)')) == LIGHT then
            act('DoTradeSkill', DoTradeSkill, i, count)
            craft.working, craft.started = true, GetTime and GetTime() or 0
            return
        end
    end
    print('SanTTos: não achei a receita de Light Leather na Couraria (C_TradeSkillUI='
        ..tostring(C_TradeSkillUI ~= nil)..', GetNumTradeSkills='..tostring(type(GetNumTradeSkills) == 'function')..').')
    craft.nothing, craft.done = true, true
    craft.seq = (craft.seq+1)%256
end
local function finishCraft()
    craft.working, craft.done = false, true
    craft.seq = (craft.seq+1)%256
    local made = countItem(LIGHT) - craft.made
    local day = ledgerDay()
    day.crafted = day.crafted + math.max(0, made)
    print('SanTTos: fabricou '..math.max(0, made)..' Light Leather.')
    call(CloseTradeSkill)
end
local function craftTick()
    if not craft.working then return end
    local now = GetTime and GetTime() or 0
    local idle = now - math.max(craft.started, craft.lastCast)
    if countItem(SCRAP) < 3 and idle > 1.5 then finishCraft()
    elseif idle > 6 then finishCraft() end           -- parou de fabricar (movimento, erro)
end
local function craftEvent(event, unit)
    if event == 'TRADE_SKILL_SHOW' then
        craft.open, craft.done, craft.nothing = true, false, false
        craft.macroOpen = 'run'
        setCraftMacro(CRAFT_RUN)
    elseif event == 'TRADE_SKILL_CLOSE' then
        craft.open = false
        local mode, body = craftMode(false)
        craft.macroOpen = mode
        setCraftMacro(body)
    elseif event == 'UNIT_SPELLCAST_SUCCEEDED' and unit == 'player' and craft.working then
        craft.lastCast = GetTime and GetTime() or 0
    end
end
local function craftValue()
    local scraps = countItem(SCRAP)
    local open = syncCraftMacro()
    local state = (open and 1 or 0) + (craft.working and 2 or 0) + (craft.done and 4 or 0)
        + ((craft.nothing or scraps < 3 or not professionName()) and 8 or 0)
    return state, keyVK('MACRO '..CRAFT_MACRO), craft.seq
end
local function setupCraft()
    if boolean(call(InCombatLockdown)) then print('SanTTos: saia do combate primeiro.'); return end
    if not professionName() then print('SanTTos: você ainda não tem Couraria.'); return end
    local index = number(call(GetMacroIndexByName, CRAFT_MACRO)) or 0
    if index == 0 then
        index = number(act('CreateMacro '..tostring(CRAFT_MACRO), CreateMacro, CRAFT_MACRO, 'INV_Misc_LeatherScrap_03', openBody(), nil)) or 0
    else
        setCraftMacro(openBody())
    end
    if index == 0 then print('SanTTos: não consegui criar o macro (limite de macros gerais cheio?).'); return end
    local key = text(call(GetBindingKey, 'MACRO '..CRAFT_MACRO))
    if not key then
        for _, candidate in ipairs(SERVICE_KEYS) do
            local action = text(call(GetBindingAction, candidate))
            if not action or action == '' then key = candidate; break end
        end
        if not key then print('SanTTos: F6, F7, F9–F12 e o teclado numérico estão ocupados. Libere uma tecla e repita.'); return end
        act('SetBindingMacro '..tostring(CRAFT_MACRO), SetBindingMacro, key, CRAFT_MACRO)
        act('SaveBindings', SaveBindings, number(call(GetCurrentBindingSet)) or 1)
    end
    print('SanTTos: Light Leather no vendedor ligado. Atalho '..key..'.')
end
-- ------------------------------------------------------------------ correio (0.7.13)
-- Manda couro, peles e tecido para outro personagem (/stf correio Nome). A caixa de correio
-- é aberta pela Tecla de interação; o macro STFCorreio limpa o alvo (fechado) e envia (aberto).
local MAIL_MACRO = 'STFCorreio'
-- 01/12: com a Tecla de interação ligada o F pegava o cadáver ao lado em vez do agressor (esfolava
-- apanhando). Ela fica desligada e só liga no correio: o macro fechado faz /console ... 3.
-- 11/12: o "/console SoftTargetInteract 3" do macro não ligava a Tecla de interação (ficava 0);
-- pelo /run SetCVar ligou e a caixa abriu. O macro fechado agora chama o addon.
local MAIL_CLOSED_BODY = '/run SanTTosFarm_MailPrep()\n/cleartarget'
local softSince = nil
local function softInteract(value)
    if boolean(call(InCombatLockdown)) then return end
    local set = (C_CVar and C_CVar.SetCVar) or SetCVar
    act('SetCVar SoftTargetInteract', set, 'SoftTargetInteract', tostring(value))
end
local mail = {open=false, sending=false, done=false, error=false, seq=0, batch=0, sent=0, alt=false}
-- Se "Nome Sobrenome" não for aceito, tenta "Nome-Sobrenome" (o sobrenome ocupa o lugar do reino).
local function mailName()
    local to = vendorDB().vendor.mailTo
    if to and mail.alt then return (to:gsub(' ', '-')) end
    return to
end
local function mailableCount()
    local n = 0
    for bagID = 0, lastBag() do
        for slot = 1, containerSlots(bagID) do
            local itemID = containerItem(bagID, slot)
            if itemID and shouldBank(itemID) then n = n + 1 end
        end
    end
    return n
end
local function setMailMacro(body)
    if boolean(call(InCombatLockdown)) then return end
    local index = number(call(GetMacroIndexByName, MAIL_MACRO)) or 0
    if index > 0 then editMacro(index, MAIL_MACRO, 'INV_Letter_15', body) end
end
local function finishMail(errorText)
    mail.sending = false
    if errorText then
        mail.error = true
        print('SanTTos: '..errorText)
    else
        mail.done = true
        if mail.sent > 0 then print('SanTTos: enviou '..mail.sent..' itens para '..tostring(mailName())..'.') end
        call(CloseMail)
    end
    mail.seq = (mail.seq + 1) % 256
end
-- 10/12: o aviso "correio aberto" ficava ligado de uma vez anterior; o app pulava a abertura da caixa
-- e mandava enviar com o correio fechado. Agora vale o quadro do correio na tela.
local MAIL_RUN = '/run SanTTosFarm_Mail()'
function SanTTosFarm_MailPrep()
    softSince = nil
    softInteract(3)
end
-- Destaque da Tecla de interação (0.7.24): bit 20 = algo destacado; bit 21 = parece caixa de correio;
-- bit 22 = este addon informa o destaque. Vai no campo do Target Last Target (pacote principal).
local MAILBOX_WORDS = {'mailbox', 'correio', 'buz', 'briefkasten', 'lettres', 'posta', 'почтов'}
local function softValue()
    local value = 4194304 + (inForm() and 8388608 or 0)   -- bit 23: em forma animal (informativo)
    local name = text(call(UnitName, 'softinteract'))
    if name and name ~= '' then
        value = value + 1048576
        local lower = name:lower()
        for _, word in ipairs(MAILBOX_WORDS) do
            if lower:find(word, 1, true) then value = value + 2097152; break end
        end
    end
    return value
end
local function mailOpen()
    local f = _G.MailFrame
    if type(f) == 'table' and type(f.IsShown) == 'function' then
        local ok, shown = pcall(f.IsShown, f)
        return (ok and shown) and true or false
    end
    return mail.open
end
local function syncMailMacro()
    local open = mailOpen()
    if open ~= mail.macroOpen and not boolean(call(InCombatLockdown)) and macrosReady() then
        if open and not mail.macroOpen then
            -- caixa acabou de abrir (mesmo se o evento não veio): começa um envio novo
            mail.done, mail.error, mail.sending, mail.sent, mail.retry = false, false, false, 0, false
        end
        mail.macroOpen = open
        setMailMacro(open and MAIL_RUN or MAIL_CLOSED_BODY)
    end
    return open
end
-- Chamado pelo macro (tecla = evento de hardware) com a caixa de correio aberta. Um envio por tecla.
function SanTTosFarm_Mail()
    if not mailOpen() then
        print('SanTTos: a caixa de correio não está aberta.')
        syncMailMacro()
        return
    end
    if mail.sending then return end
    local to = mailName()
    if not to or to == '' then finishMail('digite /stf correio Nome Sobrenome no WoW.'); return end
    if mail.retry then
        -- os itens continuam anexados do envio que falhou: só reenvia com o outro formato de nome
        mail.retry, mail.sending, mail.sendAt = false, true, GetTime and GetTime() or 0
        act('SendMail', SendMail, to, 'SanTTos: couro', '')
        return
    end
    if text(call(GetSendMailItem, 1)) then
        -- Itens ainda anexados de um envio sem resposta: só manda de novo, sem anexar por cima.
        mail.sending, mail.sendAt = true, GetTime and GetTime() or 0
        act('SendMail', SendMail, to, 'SanTTos: couro', '')
        return
    end
    if type(MailFrameTab_OnClick) == 'function' and MailFrameTab2 then pcall(MailFrameTab_OnClick, MailFrameTab2, 2) end
    local pickup = (C_Container and C_Container.PickupContainerItem) or PickupContainerItem
    lastAct, lastActAt = 'PickupContainerItem (correio)', (GetTime and GetTime() or 0)
    local attached = 0
    for bagID = 0, lastBag() do
        for slot = 1, containerSlots(bagID) do
            local itemID, _, _, locked = containerItem(bagID, slot)
            if attached < 12 and itemID and not locked and shouldBank(itemID) then
                local info = C_Container and plain(call(C_Container.GetContainerItemInfo, bagID, slot), 'table')
                mail.items = mail.items or {}
                mail.items[itemID] = (mail.items[itemID] or 0) + ((info and number(info.stackCount)) or 1)
                call(pickup, bagID, slot)
                attached = attached + 1
                act('ClickSendMailItemButton', ClickSendMailItemButton, attached)
            end
        end
    end
    if attached == 0 then
        if mail.sent == 0 then
            local locked = 0
            for bagID = 0, lastBag() do
                for slot = 1, containerSlots(bagID) do
                    local itemID, _, _, isLocked = containerItem(bagID, slot)
                    if itemID and isLocked and shouldBank(itemID) then locked = locked + 1 end
                end
            end
            print('SanTTos: nada para enviar — '..(locked > 0 and (locked..' itens de couro/tecido estão travados')
                or 'nenhum couro, pele ou tecido na bolsa')..'.')
        end
        finishMail(); return
    end
    mail.sending, mail.batch, mail.sendAt = true, attached, GetTime and GetTime() or 0
    act('SendMail', SendMail, to, 'SanTTos: couro', '')
end
local function mailEvent(event)
    if event == 'MAIL_SHOW' then
        mail.open, mail.done, mail.error, mail.sending, mail.sent, mail.retry = true, false, false, false, 0, false
        mail.macroOpen = true
        setMailMacro(MAIL_RUN)
    elseif event == 'MAIL_CLOSED' then
        mail.open, mail.sending = false, false
        mail.macroOpen = false
        setMailMacro(MAIL_CLOSED_BODY)
        softInteract(0)
    elseif event == 'MAIL_SEND_SUCCESS' and mail.sending then
        mail.sending = false
        mail.sent = mail.sent + mail.batch
        local day = ledgerDay()
        day.mails, day.postage = day.mails + 1, day.postage + 30
        for itemID, qty in pairs(mail.items or {}) do day.mailed[itemID] = (day.mailed[itemID] or 0) + qty end
        mail.items = nil
        ledgerMoney = number(call(GetMoney))
        if mailableCount() == 0 then finishMail()
        else
            -- 13/12: o 2º envio na mesma janela ficava sem resposta. Fecha a caixa; o app
            -- reabre e manda o próximo lote, até acabar o couro.
            mail.seq = (mail.seq + 1) % 256
            act('CloseMail', CloseMail)
        end
    elseif event == 'MAIL_FAILED' and mail.sending then
        call(ClearCursor)
        mail.items = nil
        local to = vendorDB().vendor.mailTo or ''
        if not mail.alt and to:find(' ') then
            mail.alt, mail.retry, mail.sending = true, true, false
            mail.seq = (mail.seq + 1) % 256        -- o app aperta o atalho de novo
            return
        end
        finishMail('o envio falhou (nome certo? mesmo primeiro nome do remetente? dinheiro para o selo?).')
    end
end
-- ------------------------------------------------------------------ corpos pendentes (0.7.20)
-- Com 3 ou mais mobs, o último alvo e o foco só alcançam dois corpos. O addon anota
-- quem atacou o Druida (alvo, foco, placas de nome) e o macro STFCorpo seleciona pelo nome
-- um corpo ainda não coletado: "/targetexact Nome", com rodízio quando há nomes
-- diferentes. Só seleciona; quem confere se o corpo é mesmo pendente é o app.
local CORPSE_MACRO = 'STFCorpo'
local CORPSE_ICON = 'INV_Misc_Pelt_Wolf_01'
local CORPSE_TTL = 150
local corpses = {kills={}, turn=0, count=0, nextSync=0}
local function corpseNow() return GetTime and GetTime() or 0 end
-- 11/12: registrar o registro de combate (COMBAT_LOG_EVENT_UNFILTERED) é proibido a addons neste
-- cliente (taint.log apontou o RegisterEvent). Agora a lista vem de quem é visto atacando o Druida:
-- alvo, foco e placas de nome. Quem fugir vivo fica na lista até expirar; o app só coleta cadáver.
local function corpseWatch(unit, now)
    local guid = text(call(UnitGUID, unit))
    if not guid or not guid:match('^Creature%-') then return end
    local known = corpses.kills[guid]
    if known then known.at = now; return end
    if boolean(call(UnitCanAttack, 'player', unit)) ~= true or boolean(call(UnitIsDeadOrGhost, unit)) ~= false then return end
    local attacking = boolean(call(UnitIsUnit, unit..'target', 'player'))
    local threat = number(call(UnitThreatSituation, 'player', unit))
    if not attacking and not (threat and threat >= 2) then return end
    local name = text(call(UnitName, unit))
    if not name or name == '' then return end
    corpses.seq = (corpses.seq or 0) + 1
    corpses.kills[guid] = {name=name, at=now, order=corpses.seq}
end
local function corpseScan(now)
    if boolean(call(UnitAffectingCombat, 'player')) ~= true then return end
    corpseWatch('target', now); corpseWatch('focus', now)
    for i = 1, 40 do
        if boolean(call(UnitExists, 'nameplate'..i)) then corpseWatch('nameplate'..i, now) end
    end
end
local function corpseTarget()
    local guid = text(call(UnitGUID, 'target'))
    if guid and corpses.kills[guid] and boolean(call(UnitIsDeadOrGhost, 'target')) then return guid end
    return nil
end
local function corpseLooted()
    local guid = corpseTarget()
    if guid then corpses.kills[guid].looted = true; corpses.nextSync = 0 end
end
local function corpseSkinned()
    local guid = corpseTarget()
    if guid then corpses.kills[guid] = nil; corpses.nextSync = 0 end
end
function SanTTosFarm_Corpse()
    -- Segunda linha do macro: se o nome não trouxe um corpo pendente, a próxima tenta outro nome.
    if not corpseTarget() then corpses.turn = corpses.turn + 1; corpses.nextSync = 0 end
end
-- 27/12: nomes dos bichos já esfolados (por personagem). Sem corpo pendente da última luta, o
-- macro STFCorpo procura por esses nomes corpos deixados por outros jogadores. "/cleartarget
-- [nodead]" tira a seleção de quem estiver vivo: o app nunca vai atrás de bicho vivo por isso.
local SCAN_NAMES = 8
local function skinNames()
    local known = database().skinMobs
    if type(known) ~= 'table' then return {} end
    local list = {}
    for name, at in pairs(known) do
        if type(name) == 'string' and type(at) == 'number' then list[#list+1] = {name, at} end
    end
    table.sort(list, function(a, b) return a[2] > b[2] end)
    local names = {}
    for i = 1, math.min(#list, SCAN_NAMES) do names[i] = list[i][1] end
    return names
end
local function rememberSkinMob()
    if not boolean(call(UnitIsDeadOrGhost, 'target')) then return end
    local name = text(call(UnitName, 'target'))
    if not name or name == '' then return end
    local db = database()
    db.skinMobs = type(db.skinMobs) == 'table' and db.skinMobs or {}
    db.skinMobs[name] = time and time() or 0
    corpses.nextSync = 0
end
-- 27/12 (0.7.35): também guarda o nome de bicho esfolável que aparece no alvo (vivo, pelo histórico
-- de esfolas, ou morto com "Esfolável"), com a hora: os bichos da região atual ficam na frente.
local function noteSkinTarget()
    local name = text(call(UnitName, 'target'))
    if not name or name == '' or boolean(call(UnitCanAttack, 'player', 'target')) ~= true then return end
    local db = database()
    local id = identity('target')
    local entry = type(db.yield) == 'table' and db.yield[id]
    local skinnable = type(entry) == 'table' and (tonumber(entry.skins) or 0) > 0
    if not skinnable and boolean(call(UnitIsDeadOrGhost, 'target')) then skinnable = corpseSkinState() == true end
    if not skinnable then return end
    db.skinMobs = type(db.skinMobs) == 'table' and db.skinMobs or {}
    local now = time and time() or 0
    if db.skinMobs[name] and db.skinMobs[name] > now - 60 then return end
    db.skinMobs[name] = now
    local count, oldest, oldestAt = 0, nil, nil
    for known, at in pairs(db.skinMobs) do
        count = count + 1
        if not oldestAt or at < oldestAt then oldest, oldestAt = known, at end
    end
    if count > 30 then db.skinMobs[oldest] = nil end
end
local MACRO_MAX = 255
local function corpseBody()
    local list, names, seen = {}, {}, {}
    for _, kill in pairs(corpses.kills) do list[#list+1] = kill end
    table.sort(list, function(a, b) return a.order < b.order end)
    for _, kill in ipairs(list) do
        if not seen[kill.name] then seen[kill.name] = true; names[#names+1] = kill.name end
    end
    local tail = '/run SanTTosFarm_Corpse()'
    if #names > 0 then
        return '/targetexact '..names[corpses.turn % #names + 1]..'\n/cleartarget [nodead]\n'..tail
    end
    -- Procura: vários nomes num toque só. Cada linha só age se a anterior não deixou um corpo
    -- selecionado ([noexists]); quem estiver vivo é tirado da seleção na hora.
    names = skinNames()
    if #names == 0 then return tail end
    -- 31/12: primeiro o corpo morto que a Tecla de interação destaca ao lado do personagem (acha
    -- mesmo quando o nome pegaria um bicho vivo antes); depois os nomes.
    local pool = math.min(#names, 8)
    local body = '/cleartarget [dead]\n/target [@softinteract,dead] softinteract\n'
    for i = 0, pool - 1 do
        local name = names[(corpses.turn + i) % pool + 1]
        local line = '/targetexact [noexists] '..name..'\n/cleartarget [nodead]\n'
        if #body + #line + #tail > MACRO_MAX then break end
        body = body..line
    end
    return body..tail
end
local function corpseTick()
    local now = corpseNow()
    if now < corpses.nextSync then return end
    corpses.nextSync = now + .25
    corpseScan(now)
    pcall(noteSkinTarget)
    local count = 0
    for guid, kill in pairs(corpses.kills) do
        if now - kill.at > CORPSE_TTL then corpses.kills[guid] = nil else count = count + 1 end
    end
    -- Corpo já saqueado que não mostra esfola (não esfolável): sai da lista.
    local guid = corpseTarget()
    if guid and corpses.kills[guid].looted and boolean(call(UnitAffectingCombat, 'player')) == false
        and corpseSkinState() == false then
        corpses.kills[guid] = nil; count = count - 1
    end
    corpses.count = count
    if boolean(call(InCombatLockdown)) ~= false or not macrosReady() then return end
    local body = corpseBody()
    local index = number(call(GetMacroIndexByName, CORPSE_MACRO)) or 0
    if index == 0 then
        if (count == 0 and #skinNames() == 0) or corpses.failed then return end
        index = number(act('CreateMacro '..tostring(CORPSE_MACRO), CreateMacro, CORPSE_MACRO, CORPSE_ICON, body, nil)) or 0
        if index == 0 then
            corpses.failed = true
            print('SanTTos: não consegui criar o macro STFCorpo (limite de macros gerais cheio?). Sem ele, só 2 corpos por luta.')
            return
        end
        corpses.body = body
    elseif body ~= corpses.body then
        editMacro(index, CORPSE_MACRO, CORPSE_ICON, body)
        corpses.body = body
    end
    if corpses.bound or text(call(GetBindingKey, 'MACRO '..CORPSE_MACRO)) then return end
    corpses.bound = true      -- uma tentativa por sessão
    for _, candidate in ipairs(SERVICE_KEYS) do
        local action = text(call(GetBindingAction, candidate))
        if not action or action == '' then
            act('SetBindingMacro '..tostring(CORPSE_MACRO), SetBindingMacro, candidate, CORPSE_MACRO)
            act('SaveBindings', SaveBindings, number(call(GetCurrentBindingSet)) or 1)
            print('SanTTos: macro STFCorpo no atalho '..candidate..' (coleta o 3º corpo em diante).')
            return
        end
    end
    print('SanTTos: sem tecla livre (F6, F7, F9–F12, teclado numérico) para o macro STFCorpo. Associe uma tecla a ele para coletar o 3º corpo em diante.')
end
-- 27/12: vida do personagem em % + 1 (0 = não deu para ler). Reserva para quando a barra na
-- tela fica ilegível (brilho de combate, algo por cima).
local function healthValue()
    local maxHealth = number(call(UnitHealthMax, 'player')) or 0
    if maxHealth <= 0 then return 0 end
    local health = number(call(UnitHealth, 'player'))
    if not health then return 0 end
    return math.floor(math.min(100, math.max(0, health*100/maxHealth))+.5)+1
end
-- 31/12: na patrulha (fora de combate, sem alvo vivo) a Tecla de interação fica ligada só para
-- destacar o corpo morto que estiver ao lado; com alvo vivo ou em combate ela desliga, para o F
-- nunca pegar um cadáver no lugar do bicho (problema de 01/12).
local function softCorpse()
    if not boolean(call(UnitExists, 'softinteract')) then return false end
    return boolean(call(UnitIsDeadOrGhost, 'softinteract')) == true
end
local function scanReady()
    return keyVK('MACRO '..CORPSE_MACRO) > 0 and #skinNames() > 0
end
local function scanValue()
    -- bit 16: corpo morto destacado ao lado; bit 17: o STFCorpo está pronto para procurar corpos.
    if not scanReady() then return 0 end
    return 131072 + (softCorpse() and 65536 or 0)
end
local function corpseValue()
    return 256*keyVK('MACRO '..CORPSE_MACRO) + 65536*math.min(math.max(corpses.count, 0), 15)
end
local autoSoft = false
-- 01/01: só enquanto anda na patrulha. Parado (esfolando, saqueando, descansando) é quando outro
-- bicho costuma atacar, e em combate o jogo não deixa desligar: a tecla ficava presa no destaque e o
-- Druida apanhava de costas para o 2º bicho até morrer.
local function walking()
    local speed = number(call(GetUnitSpeed, 'player'))
    if speed ~= nil then return speed > 0 end
    return boolean(call(IsPlayerMoving)) == true
end
local function autoSoftWanted()
    local live = boolean(call(UnitExists, 'target')) and not boolean(call(UnitIsDeadOrGhost, 'target'))
    return scanReady() and walking() and not live and not boolean(call(UnitAffectingCombat, 'player'))
        and not mailOpen() and not mail.sending
end
local function softGuard()
    local get = (C_CVar and C_CVar.GetCVar) or GetCVar
    local value = tonumber(text(call(get, 'SoftTargetInteract')) or '0') or 0
    local now = GetTime and GetTime() or 0
    if not boolean(call(InCombatLockdown)) then
        local want = autoSoftWanted()
        if want and value == 0 then
            softInteract(3); autoSoft = true; value = 3
        elseif autoSoft and not want then
            autoSoft = false
            if not mailOpen() then softInteract(0); value = 0 end
        end
    end
    if value > 0 and not mailOpen() and not autoSoft then
        softSince = softSince or now
        if now - softSince > 15 then softInteract(0); softSince = nil end
    else
        softSince = nil
    end
end
-- ------------------------------------------------------------------ pesca (0.7.17)
-- "Clique para mover" desligado enquanto pesca: um clique direito fora da sua boia (ela sumiu no
-- instante do clique, ou era a boia de outro jogador) fazia o personagem andar até lá (06/12).
-- Volta a ligar 20 s depois da última pesca, para o farm de couro continuar igual.
local FISHING_IDS = {[7620]=true, [7731]=true, [7732]=true, [18248]=true, [33095]=true, [51294]=true,
    [88868]=true, [131474]=true, [131476]=true}
local fishingLast = nil
local function isFishing(id)
    if not id then return false end
    if FISHING_IDS[id] then return true end
    local name, known = spellName(id), spellName(7620)
    return name ~= nil and known ~= nil and name == known
end
local function setClickToMove(value)
    if boolean(call(InCombatLockdown)) then return false end
    local set = (C_CVar and C_CVar.SetCVar) or SetCVar
    act('SetCVar autoInteract', set, 'autoInteract', value)
    return true
end
local function fishingStarted()
    fishingLast = GetTime and GetTime() or 0
    if cvar('autoInteract') == 1 and setClickToMove('0') then database().ctmRestore = true end
end
local function fishingGuard()
    local db = database()
    if not db.ctmRestore then return end
    local now = GetTime and GetTime() or 0
    fishingLast = fishingLast or now          -- depois de um /reload no meio da pesca
    if state.casting == 0 and now - fishingLast > 20 and setClickToMove('1') then db.ctmRestore = nil end
end

local function mailValue()
    local open = syncMailMacro()
    if not open then mail.sending = false end
    -- 12/12: um envio ficou sem resposta (nem sucesso nem falha) e travou o correio. Depois de 8 s
    -- solta o envio; o app aperta o atalho de novo e os itens ainda anexados vão no próximo.
    if mail.sending and (GetTime and GetTime() or 0)-(mail.sendAt or 0) > 8 then
        mail.sending = false
        mail.seq = (mail.seq + 1) % 256
        print('SanTTos: o correio não respondeu ao envio; tentando de novo.')
    end
    local state = (open and 1 or 0) + (mail.sending and 2 or 0) + (mail.done and 4 or 0) + (mail.error and 8 or 0)
    return state, keyVK('MACRO '..MAIL_MACRO), mail.seq
end
local function setupMail(name)
    if boolean(call(InCombatLockdown)) then print('SanTTos: saia do combate primeiro.'); return end
    -- WoW Forever: nome + sobrenome ("Santozza Gorn"). Guarda como foi digitado.
    local words = {}
    for word in tostring(name or ''):gmatch('%S+') do words[#words+1] = word end
    if #words < 1 or #words > 2 then
        print('SanTTos: use /stf correio Nome Sobrenome (ex.: /stf correio Santozza Gorn)'); return
    end
    name = table.concat(words, ' ')
    vendorDB().vendor.mailTo = name
    local index = number(call(GetMacroIndexByName, MAIL_MACRO)) or 0
    if index == 0 then
        index = number(act('CreateMacro '..tostring(MAIL_MACRO), CreateMacro, MAIL_MACRO, 'INV_Letter_15', MAIL_CLOSED_BODY, nil)) or 0
    else
        setMailMacro(MAIL_CLOSED_BODY)
    end
    if index == 0 then print('SanTTos: não consegui criar o macro (limite de macros gerais cheio?).'); return end
    local key = text(call(GetBindingKey, 'MACRO '..MAIL_MACRO))
    if not key then
        for _, candidate in ipairs(SERVICE_KEYS) do
            local action = text(call(GetBindingAction, candidate))
            if not action or action == '' then key = candidate; break end
        end
        if not key then print('SanTTos: F6, F7, F9–F12 e o teclado numérico estão ocupados. Libere uma tecla e repita.'); return end
        act('SetBindingMacro '..tostring(MAIL_MACRO), SetBindingMacro, key, MAIL_MACRO)
        act('SaveBindings', SaveBindings, number(call(GetCurrentBindingSet)) or 1)
    end
    print('SanTTos: couro e tecido vão pelo correio para '..name..'. Atalho '..key..'.')
end
local function vendorCommand(message)
    local db = vendorDB()
    local verb, rest = message:match('^(%S+)%s*(.*)$')
    if verb == 'vendedor' then setupService('vendor'); return true end
    if verb == 'banco' then setupService('bank'); return true end
    if verb == 'couro' then setupCraft(); return true end
    if verb == 'correio' then setupMail(rest); return true end
    if LISTS[verb] then
        local id = itemFrom(rest or '')
        if not id then print('SanTTos: use /stf '..verb..' [arraste o item para o chat]'); return true end
        local add, remove, note = LISTS[verb][1], LISTS[verb][2], LISTS[verb][3]
        if add then db[add][id] = true end
        if remove then db[remove][id] = nil end
        print('SanTTos: item '..id..note)
        return true
    end
    if SWITCHES[verb] then
        db.vendor[SWITCHES[verb]] = (rest == 'on')
        print('SanTTos: '..verb..' '..(db.vendor[SWITCHES[verb]] and 'ligado' or 'desligado')..'.')
        return true
    end
    if verb == 'diagnostico' or verb == 'diag' then
        for i, b in ipairs(database().blocked or {}) do
            if i > 3 then break end
            print('SanTTos: bloqueio '..i..': '..tostring(b.fn)..' ('..tostring(b.kind)..') em '..tostring(b.when)
                ..'; última ação: '..tostring(b.last))
        end
        local total, sell, keep = 0, 0, 0
        for bagID = 0, lastBag() do
            for slot = 1, containerSlots(bagID) do
                local itemID, quality, noValue = containerItem(bagID, slot)
                if itemID then
                    total = total + 1
                    if shouldSell(itemID, quality, noValue) then sell = sell + 1
                    elseif shouldBank(itemID) then keep = keep + 1 end
                end
            end
        end
        print(string.format('SanTTos: %d itens nas bolsas, %d seriam vendidos, %d são couro/tecido. '
            ..'C_Item=%s GetItemInfo=%s C_Container=%s', total, sell, keep,
            tostring(C_Item ~= nil), tostring(type(GetItemInfo) == 'function'), tostring(C_Container ~= nil)))
        -- O que fica na bolsa e por quê (um item de cada tipo).
        local seen, shown = {}, 0
        for bagID = 0, lastBag() do
            for slot = 1, containerSlots(bagID) do
                local itemID, quality, noValue = containerItem(bagID, slot)
                if itemID and not seen[itemID] and shown < 15 then
                    seen[itemID] = true
                    local ok, why = sellDecision(itemID, quality, noValue)
                    if not ok and why ~= 'couro/tecido' then
                        local info = C_Container and plain(call(C_Container.GetContainerItemInfo, bagID, slot), 'table')
                        local label = (info and text(info.hyperlink)) or ('item '..itemID)
                        print('  fica: '..label..' ('..itemID..') — '..why)
                        shown = shown + 1
                    end
                end
            end
        end
        return true
    end
    if verb == 'lista' then
        local function ids(list) local out = {}; for id in pairs(db[list]) do out[#out+1] = tostring(id) end
            return #out > 0 and table.concat(out, ', ') or 'nenhum' end
        print('SanTTos vende: cinzas'..(db.vendor.whites and ', armas/armaduras brancas' or '')
            ..(db.vendor.wide and ', bens de troca brancos sem uso (carne, partes)' or '')
            ..(db.vendor.greens and ', armas/armaduras verdes' or '')..'. Extras: '..ids('sellList')
            ..'. Nunca: '..ids('keepList')..'. Banco: couro, peles, tecido e '..ids('bankList')..'.')
        return true
    end
    return false
end
-- 0.7.16 (pesca): o que está debaixo do mouse. O app passa o mouse sobre a boia candidata e só
-- clica se o jogo disser "boia de pesca" (nome no tooltip) e não um jogador ou NPC.
-- Usa o bit 16 de caps e os bits 4/8 de flags, que eram da distância (removida na 0.7.x).
local BOBBER_NAMES = {['Fishing Bobber']=true, ['Boia de Pesca']=true, ['Boia de pesca']=true, ['Bobber']=true,
    ['Corcho de pesca']=true, ['Flotteur']=true, ['Schwimmer']=true, ['Galleggiante']=true, ['Поплавок']=true}
local function mouseoverValue()
    local tip=_G.GameTooltip
    if type(UnitExists) ~= 'function' or not tip then return nil end
    if boolean(call(UnitExists,'mouseover')) then return 8 end
    if tip and type(tip.IsShown)=='function' and boolean(call(tip.IsShown,tip)) then
        local line=_G.GameTooltipTextLeft1
        local name=line and type(line.GetText)=='function' and text(call(line.GetText,line))
        if name and BOBBER_NAMES[name] then return 4 end
    end
    return 0
end

local function navValues(heartbeat)
    local caps, flags = 0, 0
    -- UnitPosition devolve (Y oeste, X norte) em jardas no mundo aberto.
    local posY, posX = call(UnitPosition,'player')
    local wx, wy = signed(posX), signed(posY)
    if wx and wy then caps=caps+1 else wx, wy = 0, 0 end
    local facing=plain(call(GetPlayerFacing),'number')
    local face=0
    if facing and facing == facing and facing >= 0 and facing < 7 then caps=caps+2; face=math.floor(facing*1000000) end
    local mapID=number(call(C_Map and C_Map.GetBestMapForUnit,'player')) or 0
    local mx, my = 0, 0
    if mapID > 0 and C_Map and C_Map.GetPlayerMapPosition then
        local position=call(C_Map.GetPlayerMapPosition,mapID,'player')
        if type(position)=='table' and type(position.GetXY)=='function' then
            local x,y=call(position.GetXY,position)
            x,y=plain(x,'number'),plain(y,'number')
            if x and y and x>=0 and x<=1 and y>=0 and y<=1 then caps=caps+4; mx=math.floor(x*1000000); my=math.floor(y*1000000) end
        end
    end
    local dead=boolean(call(UnitIsDeadOrGhost,'player'))
    if dead ~= nil then caps=caps+8; if dead then flags=flags+1 end end
    if boolean(call(UnitIsGhost,'player')) then flags=flags+2 end
    -- CheckInteractDistance foi removido: o WoW bloqueia essa chamada para addons
    -- ("Interface action failed because of an AddOn"). Distância fica indisponível.
    local eating=auraEating()
    if eating ~= nil then caps=caps+32; if eating then flags=flags+16 end end
    if boolean(call(IsMounted)) then flags=flags+32 end
    if boolean(call(IsResting)) then flags=flags+64 end
    if boolean(call(IsSwimming)) then flags=flags+128 end
    local okMouse, mouse = pcall(mouseoverValue)
    if okMouse and mouse ~= nil then caps=caps+16; flags=flags+mouse end
    -- 0.7.8: vendedor no campo 17. 0.7.9: banco no campo 13 (no lugar dos atalhos de passo lateral).
    local bankKey, bankState = 0, 0
    local craftState, craftKey, craftSeq = 0, 0, 0
    local mailState, mailKey, mailSeq = 0, 0, 0
    if type(GetMoney) == 'function' then
        caps=caps+128+256+512+1024       -- 0.7.12: couro leve no campo 16; 0.7.13: correio no campo 15
        mailState, mailKey, mailSeq = mailValue()
        bankKey, bankState = bankValue()
        craftState, craftKey, craftSeq = craftValue()
    end
    local classification=text(call(UnitClassification,'target'))
    local class=0
    if classification then
        caps=caps+64
        class=({normal=0, elite=1, rare=2, rareelite=3, worldboss=4, trivial=5, minus=5})[classification] or 0
    end
    -- Tipo da criatura (público): 1 fera, 2 humanoide, 3 outro, 0 sem alvo.
    local creatureType=text(call(UnitCreatureType,'target'))
    local creature=0
    if creatureType then
        creature=({Beast=1, Fera=1, Humanoid=2, Humanoide=2})[creatureType] or 3
    end
    local values={0x534E56,1,heartbeat,caps,flags,wx,wy,face,mapID,mx,my,
        keyVK('MOVEFORWARD')+256*keyVK('TURNLEFT')+65536*keyVK('TURNRIGHT'),
        keyVK('JUMP')+256*bankKey+65536*bankState,
        yieldState.seq,class+16*mailState+256*mailKey+65536*mailSeq,creature+16*craftState+256*craftKey+65536*craftSeq,vendorValue()}
    values[18]=checksum(values)
    return values
end
local blockedShown = {}
local function noteBlocked(event, fn)
    fn = text(fn) or '?'
    local now = GetTime and GetTime() or 0
    local parts = {}
    for i, h in ipairs(actHistory) do
        if i > 3 then break end
        parts[#parts+1] = string.format('%s há %.0f s', h[1], now - h[2])
    end
    local recent = #parts > 0 and table.concat(parts, '; ') or 'nenhuma desde que entrou no jogo'
    local kind = event == 'ADDON_ACTION_FORBIDDEN' and 'proibida' or 'bloqueada em combate'
    local db = database()
    db.blocked = db.blocked or {}
    table.insert(db.blocked, 1, {fn=fn, kind=kind, last=recent, when=(date and date('%d/%m %H:%M:%S')) or ''})
    while #db.blocked > 10 do table.remove(db.blocked) end
    if not blockedShown[fn] then
        blockedShown[fn] = true
        print('SanTTos: o WoW barrou a função '..fn..' ('..kind..'). Últimas ações do addon: '..recent
            ..'. Clique em Ignore e mande esta linha para o Claude.')
    end
end
frame:SetScript('OnEvent', function(self, event, ...)
    pcall(craftEvent, event, ...)
    if event == 'PLAYER_MONEY' or event == 'PLAYER_ENTERING_WORLD' then pcall(ledgerMoneyEvent, vendor.open) end
    pcall(mailEvent, event)
    if event == 'PLAYER_ENTERING_WORLD' then macrosReadyAt = (GetTime and GetTime() or 0) + 8 end
    if event == 'PLAYER_REGEN_DISABLED' then observedCombat=true
    elseif event == 'PLAYER_REGEN_ENABLED' then observedCombat=false
    elseif event == 'PLAYER_STARTED_MOVING' then observedMoving=true
    elseif event == 'PLAYER_STOPPED_MOVING' then observedMoving=false
    elseif event == 'PLAYER_ENTERING_WORLD' or event == 'PLAYER_LEAVING_WORLD' then
        observedCombat=nil; observedMoving=nil
    elseif event == 'ADDON_LOADED' then
        local name = ...
        if name == 'SanTTosFarmTelemetry' then database() end
    elseif event == 'UI_SCALE_CHANGED' or event == 'DISPLAY_SIZE_CHANGED' then scale()
    elseif event == 'LOOT_OPENED' then state.lootOpen=true; state.lootOpenSeq=nextCount(state.lootOpenSeq)
        recordYield(); pcall(corpseLooted)
    elseif event == 'LOOT_CLOSED' then state.lootOpen=false; state.loot=nextCount(state.loot)
    elseif event == 'BAG_UPDATE_DELAYED' then state.bag=nextCount(state.bag)
    elseif event == 'MERCHANT_SHOW' then vendorOpened()
    elseif event == 'GOSSIP_SHOW' then pcall(gossipService)
    elseif event == 'BANKFRAME_OPENED' then bankOpened()
    elseif event == 'BANKFRAME_CLOSED' then bank.open=false; bank.working=false
    elseif event == 'MERCHANT_CLOSED' then vendor.open=false; vendor.selling=false
    elseif event == 'ADDON_ACTION_BLOCKED' or event == 'ADDON_ACTION_FORBIDDEN' then
        local name, fn = ...
        if name == 'SanTTosFarmTelemetry' then pcall(noteBlocked, event, fn) end
        if name == 'SanTTosFarmTelemetry' and vendor.open then
            vendor.blocked=true; vendor.selling=false
            print('SanTTos: o WoW bloqueou a venda automática. Venda manualmente desta vez.')
        end
        if name == 'SanTTosFarmTelemetry' and bank.open then
            bank.blocked=true; bank.working=false
            print('SanTTos: o WoW bloqueou guardar no banco pelo addon.')
        end
    elseif event == 'UI_ERROR_MESSAGE' then
        local id, message = ...
        message = text(message)
        if message then state.error=nextCount(state.error); state.errorKind=errorKind(message) end
        if message and state.errorKind == 7 then
            -- 27/12: guarda as últimas mensagens que o app não conhece, para saber o que o jogo recusou.
            local db = database()
            db.errors = type(db.errors) == 'table' and db.errors or {}
            -- 31/12: uma linha por mensagem diferente (o "Not enough energy" repetido apagava o resto).
            for i = #db.errors, 1, -1 do
                local line = db.errors[i]
                if type(line) ~= 'string' or line:sub(10) == message then table.remove(db.errors, i) end
            end
            table.insert(db.errors, 1, (date and date('%H:%M:%S') or '00:00:00')..' '..message)
            while #db.errors > 20 do table.remove(db.errors) end
        end
        if message and craft.working then print('SanTTos: a Couraria recusou: '..message) end
    elseif event:find('^UNIT_SPELLCAST') then
        local unit, castGUID, spellID = ...
        unit, castGUID, spellID = text(unit), text(castGUID), number(spellID)
        if unit ~= 'player' then return end
        if event == 'UNIT_SPELLCAST_START' or event == 'UNIT_SPELLCAST_CHANNEL_START' then
            state.casting=1
            if isFishing(spellID) then pcall(fishingStarted) end
            state.pendingNpc=0; state.pendingToken=0; state.pendingLevel=0; state.pendingCast=nil
            if spellID and isSkin(spellID) and castGUID then
                state.pendingNpc,state.pendingToken,state.pendingLevel=pickSkinCorpse()
                state.pendingCast=castGUID
            end
        elseif event == 'UNIT_SPELLCAST_SUCCEEDED' then
            state.cast=nextCount(state.cast); state.lastSpell=spellID or 0
            if spellID and isSkin(spellID) then
                local id, token, level = state.pendingNpc, state.pendingToken, state.pendingLevel
                if not castGUID or castGUID ~= state.pendingCast then id=0; token=0; level=0 end
                state.skin=nextCount(state.skin); state.skinNpc=id; state.skinToken=token
                pcall(rememberSkinMob)
                pcall(corpseSkinned)
                state.skinRank=skinSkill()
                if id > 0 and level > 0 and state.skinRank > 0 then
                    database().known[id]={skinnable=true, rank=state.skinRank, level=level}
                end
                yieldState.skinNpc=id; yieldState.skinAt=call(GetTime) or 0
                state.pendingNpc=0; state.pendingToken=0; state.pendingLevel=0; state.pendingCast=nil
            end
        else
            state.casting=0
            if isFishing(spellID) then fishingLast = GetTime and GetTime() or 0 end
            if event == 'UNIT_SPELLCAST_FAILED' or event == 'UNIT_SPELLCAST_INTERRUPTED' then
                state.pendingNpc=0; state.pendingToken=0; state.pendingLevel=0; state.pendingCast=nil
            end
        end
    end
end)
for _, event in ipairs({'ADDON_LOADED','UI_SCALE_CHANGED','DISPLAY_SIZE_CHANGED','LOOT_OPENED','LOOT_CLOSED',
    'PLAYER_REGEN_DISABLED','PLAYER_REGEN_ENABLED','PLAYER_STARTED_MOVING','PLAYER_STOPPED_MOVING',
    'PLAYER_ENTERING_WORLD','PLAYER_LEAVING_WORLD',
    'BAG_UPDATE_DELAYED','UI_ERROR_MESSAGE','MERCHANT_SHOW','MERCHANT_CLOSED','BANKFRAME_OPENED','BANKFRAME_CLOSED',
    'GOSSIP_SHOW',
    'TRADE_SKILL_SHOW','TRADE_SKILL_CLOSE','UNIT_SPELLCAST_SUCCEEDED',
    'MAIL_SHOW','MAIL_CLOSED','MAIL_SEND_SUCCESS','MAIL_FAILED','PLAYER_MONEY',
    'ADDON_ACTION_BLOCKED','ADDON_ACTION_FORBIDDEN','UNIT_SPELLCAST_START','UNIT_SPELLCAST_STOP',
    'UNIT_SPELLCAST_CHANNEL_START','UNIT_SPELLCAST_CHANNEL_STOP','UNIT_SPELLCAST_FAILED',
    'UNIT_SPELLCAST_INTERRUPTED','UNIT_SPELLCAST_SUCCEEDED'}) do pcall(frame.RegisterEvent,frame,event) end
local elapsed = 0
frame:SetScript('OnUpdate', function(self, dt)
    elapsed=elapsed+dt
    pcall(serviceTick, dt)
    pcall(craftTick)
    pcall(softGuard)
    pcall(fishingGuard)
    pcall(corpseTick)
    pcall(bankMacroUpgrade)
    if elapsed < .10 then return end
    elapsed=0; state.heartbeat=nextCount(state.heartbeat)
    local flags, caps = 0, 0
    local exists = boolean(call(UnitExists,'target'))
    if exists then flags=flags+1 end
    local npc, token, guid = identity('target')
    if guid or exists == false then caps=caps+1 end
    local dead = boolean(call(UnitIsDeadOrGhost,'target'))
    if dead ~= nil then caps=caps+2 end
    if dead then flags=flags+4 end
    local attackable = boolean(call(UnitCanAttack,'player','target'))
    if attackable ~= nil then caps=caps+4 end
    if attackable then flags=flags+2 end
    if boolean(call(UnitIsPlayer,'target')) then flags=flags+8 end
    if guid and (guid:match('^Pet%-') or guid:match('^Player%-')) then flags=flags+16 end
    local combat = boolean(call(UnitAffectingCombat,'player'))
    if combat == nil then combat=observedCombat end
    if combat ~= nil then caps=caps+128 end
    if combat then flags=flags+32 end
    caps=caps+512
    if combat and exists and dead == false and attackable then
        local targetsPlayer = boolean(call(UnitIsUnit,'targettarget','player'))
        local targetCombat = boolean(call(UnitAffectingCombat,'target'))
        local threat = number(call(UnitThreatSituation,'player','target'))
        if (targetsPlayer and targetCombat) or (threat and threat >= 2 and threat <= 3) then
            flags=flags+1024
        end
    end
    if boolean(call(UnitIsUnit,'target','focus')) then flags=flags+2048 end
    if boolean(call(UnitExists,'focus')) and boolean(call(UnitIsDeadOrGhost,'focus')) ~= true then flags=flags+4096 end
    -- Mob já marcado por outro jogador (nome cinza): sem saque nem couro para nós.
    local tapDenied = boolean(call(UnitIsTapDenied,'target'))
    if exists and tapDenied ~= nil then caps=caps+1024; if tapDenied then flags=flags+8192 end end
    local speed = plain(call(GetUnitSpeed,'player'),'number')
    if speed ~= nil and (speed ~= speed or speed < 0 or speed > MAX) then speed=nil end
    local moving=observedMoving
    if speed ~= nil then moving=speed > .1 end
    if moving ~= nil then caps=caps+8; if moving then flags=flags+64 end end
    if state.casting > 0 then flags=flags+128 end
    if state.lootOpen then flags=flags+256 end
    local slot = number(database().actionSlot) or 1
    local actionType, actionID = call(GetActionInfo, slot)
    actionType, actionID=text(actionType),number(actionID)
    local spellID = actionType == 'spell' and actionID or 0
    local range = nil
    if spellID > 0 and C_Spell then range=call(C_Spell.IsSpellInRange,spellID,'target') end
    range=boolean(range)
    local rangeState=0
    if range ~= nil then caps=caps+16; rangeState=range and 2 or 1 end
    local free, bagsKnown = 0, true
    local freeFn = C_Container and C_Container.GetContainerNumFreeSlots or GetContainerNumFreeSlots
    local sizeFn = C_Container and C_Container.GetContainerNumSlots or GetContainerNumSlots
    for bag=0,4 do
        local n = number(call(freeFn,bag))
        -- Uma bolsa sem slots confirmados conta como zero. Nil em uma bolsa
        -- existente/desconhecida continua indisponivel, nunca vira espaco livre.
        if n == nil and number(call(sizeFn,bag)) == 0 then n=0 end
        if n == nil then bagsKnown=false else free=free+n end
    end
    if bagsKnown then caps=caps+32 end
    local rank = skinSkill()
    if rank > 0 then caps=caps+64 end
    local known = database().known[npc]
    local knownState, knownRank = 0, 0
    local targetLevel = number(call(UnitLevel,'target')) or 0
    if type(known) == 'table' and known.skinnable == true and targetLevel > 0
        and (dead == false or targetLevel <= (number(known.level) or 0)) then
        -- O ID comprova o tipo vivo. Para um corpo de nível ainda não testado,
        -- a coleta usa a identificação atual de Skinning do próprio cadáver.
        knownState=1; knownRank=number(known.rank) or 0
    end
    if dead == true and combat == false then
        local skinnable=corpseSkinState()
        if skinnable ~= nil then caps=caps+256 end
        if skinnable then flags=flags+512 end
    end
    local values={0x535446,2,state.heartbeat,flags,caps,npc,token,
        targetLevel,number(call(UnitLevel,'player')) or 0,free,
        state.loot,state.bag,state.cast,state.lastSpell,state.skin,state.skinNpc,state.skinToken,state.skinRank,
        state.casting,rangeState,number(call(UnitReaction,'target','player')) or 0,knownState,knownRank,
        state.errorKind,state.error,keyVK('INTERACTTARGET'),keyVK('TARGETNEARESTENEMY'),keyVK('TARGETLASTTARGET')+(select(2, pcall(corpseValue)) or 0)+(select(2, pcall(softValue)) or 0),
        keyVK('MOVEBACKWARD')+256*keyVK('FOCUSTARGET')+65536*keyVK('TARGETFOCUS'),rank,cvar('autoInteract')+256*(select(2, pcall(healthValue)) or 0),cvar('autoLootDefault')+256*(select(2, pcall(manaValue)) or 0)+(select(2, pcall(scanValue)) or 0),spellID,session,state.lootOpenSeq}
    values[36]=checksum(values)
    for i,value in ipairs(values) do
        value=number(value) or 0
        paint(cells[i*2-1],math.floor(value/4096))
        paint(cells[i*2],value%4096)
    end
    local ok, nav = pcall(navValues, state.heartbeat)
    if ok and nav then
        for i,value in ipairs(nav) do
            value=number(value) or 0
            paint(navCells[i*2-1],math.floor(value/4096))
            paint(navCells[i*2],value%4096)
        end
    end
end)
SLASH_SANTTOSFARM1='/stf'
SlashCmdList.SANTTOSFARM=function(message)
    -- tolera espaços extras e maiúsculas no comando ("/stf  Correio Santozza Gorn")
    message = tostring(message or ''):match('^%s*(.-)%s*$')
    local first, rest = message:match('^(%S+)(.*)$')
    if first then message = first:lower()..rest end
    local slot=tonumber(message:match('^slot%s+(%d+)$'))
    if slot and slot >= 1 and slot <= 120 then database().actionSlot=slot; print('SanTTos: slot da magia = '..slot); return end
    if vendorCommand(message) then return end
    if message == 'off' then frame:Hide(); return end
    if message == 'on' then frame:Show(); return end
    print('SanTTos 0.7.38: comando não reconhecido ('..message..'). Use: /stf correio Nome Sobrenome | /stf couro | /stf diagnostico | /stf vendedor | /stf banco (com o NPC no alvo) | /stf vender, naovender, guardar, '
        ..'naoguardar [item] | /stf lista | /stf amplo, brancos, verdes, consertar on|off | /stf on | /stf off')
end
