"""Política determinística, separada de captura de tela e teclado."""
from dataclasses import dataclass
from typing import Optional
import math
import time


@dataclass(frozen=True)
class Observation:
    timestamp: float
    health: Optional[float]
    energy: Optional[float]
    target_health: Optional[float]
    hostile: bool
    cat: bool
    combat: bool
    focused: bool = True
    geometry_ok: bool = True
    valid: bool = True
    errors: tuple = ()
    target_reaction: str = "unknown"

    @property
    def attackable(self):
        # Nome legado do protocolo: hostile agora significa alvo permitido.
        return self.hostile

    @property
    def mana(self):
        # O campo do protocolo visual é compartilhado com o perfil Feral legado.
        return self.energy


@dataclass(frozen=True)
class Decision:
    state: str
    reason: str
    action: Optional[str] = None
    stop: bool = False
    log: bool = False      # força o registro no log de transições mesmo sem ação


@dataclass
class PolicySettings:
    critical_health: float = 0.25
    heal_below: float = 0.70
    minimum_energy: float = 0.45
    attack_interval: float = 1.1
    no_progress_timeout: float = 15.0
    heal_wait: float = 10.0
    maximum_session: float = 120.0
    stale_after: float = 1.0

    def validate(self):
        for name in ("critical_health", "heal_below", "minimum_energy"):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 < value < 1:
                raise ValueError(f"Configuração inválida: {name}")
        if self.critical_health >= self.heal_below:
            raise ValueError("O limite de cura precisa ser maior que o de parada.")
        for name in ("attack_interval", "no_progress_timeout", "heal_wait", "maximum_session", "stale_after"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"Configuração inválida: {name}")
        if self.maximum_session > 300:
            raise ValueError("Este protótipo limita cada teste a 300 segundos.")


class FeralPolicy:
    """Controla um alvo já selecionado e em alcance; nunca movimenta o personagem.

    Não há seleção automática, saque, pontos de combo ou retomada após falha.
    A sessão exige 5 leituras válidas e termina ao perder foco ou integridade.
    """
    def __init__(self, settings=None):
        self.settings = settings or PolicySettings()
        self.settings.validate()
        self.reset()

    def reset(self, now=None):
        self.started = time.monotonic() if now is None else now
        self.stopped = False
        self.valid_frames = 0
        self.next_action = self.started
        self.shape_attempts = 0
        self.heal_attempts = 0
        self.last_target_health = None
        self.progress_at = self.started
        self.engaged = False
        self.recovering = False
        self.recovery_until = self.started

    def halt(self, reason):
        self.stopped = True
        return Decision("PARADO", reason, stop=True)

    def step(self, o: Observation, now=None):
        now = time.monotonic() if now is None else now
        s = self.settings
        if self.stopped:
            return Decision("PARADO", "Sessão encerrada; reinicie manualmente.", stop=True)
        if not o.focused:
            return self.halt("O WoW perdeu o foco.")
        if not o.geometry_ok:
            return self.halt("A janela mudou de tamanho ou posição; recalibre.")
        age = now - o.timestamp
        if not math.isfinite(age) or age < -0.1 or age > s.stale_after:
            return self.halt("Leitura de tela desatualizada.")
        if not o.valid or o.health is None or o.energy is None:
            return self.halt("Leitura inválida: " + "; ".join(o.errors or ("Confira a calibração.",)))
        for value in (o.health, o.energy, o.target_health):
            if value is not None and (not math.isfinite(value) or not 0 <= value <= 1):
                return self.halt("Percentual inválido na leitura.")
        if now - self.started >= s.maximum_session:
            return self.halt("Tempo máximo do teste atingido.")
        if o.health <= s.critical_health:
            return self.halt("Vida abaixo do limite; assuma o controle.")
        self.valid_frames += 1
        if self.valid_frames < 5:
            return Decision("VALIDANDO", f"Leitura válida {self.valid_frames}/5.")

        if self.recovering:
            if o.combat:
                return self.halt("Entrou em combate durante a recuperação.")
            if now < self.recovery_until:
                return Decision("RECUPERANDO", "Aguardando o efeito da cura.")
            self.recovering = False

        # Não cancela forma nem cura automaticamente durante combate.
        if o.combat and not o.hostile:
            return self.halt("Em combate sem alvo permitido reconhecido.")
        if o.combat and o.health < s.heal_below:
            return self.halt("Vida baixa em combate; assuma o controle.")

        if not o.combat and o.health < s.heal_below:
            if now < self.next_action:
                return Decision("AGUARDANDO", "Intervalo de recuperação.")
            if self.heal_attempts >= 2:
                return self.halt("Duas tentativas de cura sem recuperação suficiente.")
            self.heal_attempts += 1
            self.recovering = True
            self.recovery_until = now + s.heal_wait
            self.next_action = self.recovery_until
            return Decision("CURANDO", "Executar a macro de cura configurada.", "heal")

        self.heal_attempts = 0
        if not o.cat:
            if now < self.next_action:
                return Decision("AGUARDANDO", "Aguardando a mudança de forma.")
            if self.shape_attempts >= 2:
                return self.halt("Não confirmou a forma felina após duas tentativas.")
            self.shape_attempts += 1
            self.next_action = now + 3
            return Decision("TRANSFORMANDO", "Ativar forma felina.", "cat")
        self.shape_attempts = 0

        if o.target_health is None or o.target_health <= 0.01:
            if self.engaged:
                return self.halt("O alvo morreu ou deixou de ser reconhecido. Confira o resultado.")
            return Decision("SEM ALVO", "Selecione manualmente um inimigo em alcance corpo a corpo.")
        if not o.hostile:
            return Decision("ALVO IGNORADO", "O alvo não está entre as cores permitidas ou não foi reconhecido.")

        if not self.engaged:
            self.engaged = True
            self.progress_at = now
            self.last_target_health = o.target_health
        elif o.target_health < self.last_target_health - 0.015:
            self.progress_at = now
            self.last_target_health = o.target_health
        if now - self.progress_at > s.no_progress_timeout:
            return self.halt("O alvo não perdeu vida; pode estar fora de alcance ou bloqueado.")
        if o.energy < s.minimum_energy:
            return Decision("ENERGIA", "Aguardando energia para o gerador configurado.")
        if now < self.next_action:
            return Decision("COMBATE", "Aguardando intervalo entre ações.")
        self.next_action = now + s.attack_interval
        return Decision("COMBATE", "Executar o gerador configurado.", "attack")


@dataclass
class WarlockSettings:
    critical_health: float = 0.25
    minimum_combat_health: float = 0.50
    recover_health_until: float = 0.85
    minimum_mana: float = 0.15
    recover_mana_below: float = 0.30
    recover_mana_until: float = 0.70
    cast_interval: float = 3.0
    no_progress_timeout: float = 15.0
    recovery_timeout: float = 60.0
    maximum_session: float = 120.0
    stale_after: float = 1.0

    def validate(self):
        percentages = ("critical_health", "minimum_combat_health", "recover_health_until",
                       "minimum_mana", "recover_mana_below", "recover_mana_until")
        for name in percentages:
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 < value < 1:
                raise ValueError(f"Percentual inválido: {name}")
        if not self.critical_health < self.minimum_combat_health < self.recover_health_until:
            raise ValueError("Confira os limites de vida.")
        if not self.recover_mana_below < self.recover_mana_until or self.minimum_mana >= self.recover_mana_until:
            raise ValueError("Confira os limites de mana.")
        for name in ("cast_interval", "no_progress_timeout", "recovery_timeout", "maximum_session", "stale_after"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"Tempo inválido: {name}")
        if not 0.5 <= self.cast_interval <= 10:
            raise ValueError("O intervalo de lançamentos precisa estar entre 0,5 e 10 segundos.")
        if self.maximum_session > 300:
            raise ValueError("O protótipo limita cada sessão a 300 segundos.")


class WarlockPolicy:
    """Um alvo manual, uma magia configurada, recuperação passiva e fila de Skinning.

    A fila de profissão é um ponto de parada manual. A ausência da barra de vida
    do alvo não comprova que exista cadáver saqueável ou esfolável.
    """
    uses_mana = True

    def __init__(self, settings=None, profession="Skinning"):
        self.settings = settings or WarlockSettings()
        self.settings.validate()
        self.profession = profession
        self.reset()

    def reset(self, now=None):
        self.started = time.monotonic() if now is None else now
        self.stopped = False
        self.valid_frames = 0
        self.next_cast = self.started
        self.engaged = False
        self.last_target_health = None
        self.progress_at = self.started
        self.recovering_since = None

    def halt(self, reason, state="PARADO"):
        self.stopped = True
        return Decision(state, reason, stop=True)

    def step(self, o, now=None):
        now = time.monotonic() if now is None else now
        s = self.settings
        if self.stopped:
            return Decision("PARADO", "Sessão encerrada; reinicie manualmente.", stop=True)
        if not o.focused:
            return self.halt("O WoW perdeu o foco.")
        if not o.geometry_ok:
            return self.halt("A janela mudou; refaça a calibração.")
        age = now - o.timestamp
        if not math.isfinite(age) or age < -0.1 or age > s.stale_after:
            return self.halt("Leitura de tela desatualizada.")
        if not o.valid or o.health is None or (self.uses_mana and o.mana is None):
            return self.halt("Leitura inválida: " + "; ".join(o.errors or ("Confira a calibração.",)))
        for value in (o.health, o.target_health, o.mana if self.uses_mana else None):
            if value is not None and (not math.isfinite(value) or not 0 <= value <= 1):
                return self.halt("Percentual inválido na leitura.")
        if now - self.started >= s.maximum_session:
            return self.halt("Tempo máximo do teste atingido.")
        if o.health <= s.critical_health:
            return self.halt("Vida crítica; assuma o controle.")
        self.valid_frames += 1
        if self.valid_frames < 5:
            return Decision("VALIDANDO", f"Leitura válida {self.valid_frames}/5.")

        if o.target_health is None or o.target_health <= 0.01:
            if self.engaged:
                if o.combat:
                    return self.halt("O alvo deixou de ser reconhecido e você ainda está em combate.")
                if self.profession == "Skinning":
                    return self.halt("Alvo finalizado ou perdido. Confira o cadáver e faça o saque manual. Depois use o botão Skinning para testar a esfola sob o cursor.", "SAQUE / SKINNING")
                return self.halt("Alvo finalizado ou perdido; confira o resultado.")
            if o.combat:
                return self.halt("Em combate sem alvo reconhecido.")
        if o.combat:
            if not o.hostile:
                return self.halt("Em combate sem alvo permitido reconhecido.")
            if o.health < s.minimum_combat_health:
                return self.halt("Vida baixa em combate; assuma o controle.")
            if self.uses_mana and o.mana < s.minimum_mana:
                return self.halt("Mana insuficiente durante combate; assuma o controle.")
            if self.recovering_since is not None:
                return self.halt("Entrou em combate durante a recuperação.")
        else:
            need_recovery = o.health < s.recover_health_until or (self.uses_mana and o.mana < max(s.recover_mana_below, s.minimum_mana))
            if self.recovering_since is not None:
                need_recovery = o.health < s.recover_health_until or (self.uses_mana and o.mana < s.recover_mana_until)
            if need_recovery:
                if self.recovering_since is None:
                    self.recovering_since = now
                if now - self.recovering_since > s.recovery_timeout:
                    return self.halt("Vida/mana não recuperaram no prazo. Confira o jogo." if self.uses_mana else "Vida não recuperou no prazo. Recupere antes de reiniciar.")
                return Decision("RECUPERANDO", "Aguardando regeneração passiva de vida e mana. Nenhuma tecla é enviada." if self.uses_mana else "Aguardando recuperar a vida. Fúria não é requisito para iniciar.")
            self.recovering_since = None

        if o.target_health is None or o.target_health <= 0.01:
            return Decision("SEM ALVO", "Selecione manualmente um inimigo em alcance da sua magia e vire para ele.")
        if not o.hostile:
            return Decision("ALVO IGNORADO", "O alvo não está entre as cores permitidas ou não foi reconhecido.")
        if not self.engaged:
            self.engaged = True
            self.progress_at = now
            self.last_target_health = o.target_health
        elif o.target_health < self.last_target_health - 0.015:
            self.progress_at = now
            self.last_target_health = o.target_health
        if now - self.progress_at > s.no_progress_timeout:
            return self.halt("O alvo não perdeu vida. Confira alcance, direção, linha de visão e a magia da tecla configurada.")
        if now < self.next_cast:
            return Decision("COMBATE", "Aguardando o intervalo configurado entre lançamentos.")
        self.next_cast = now + s.cast_interval
        return Decision("COMBATE", "Lançar a magia ofensiva da tecla configurada." if self.uses_mana else "Acionando a tecla de ataque/macro configurada.", "attack")


class DruidStarterPolicy(WarlockPolicy):
    """Druida sem Forma Felina: um alvo selecionado, uma magia, mana e descanso.

    Não envia teclas de transformação, pet ou habilidade ainda não aprendida.
    """
    def __init__(self, settings=None, profession=""):
        super().__init__(settings,profession)


class DruidBearPolicy(DruidStarterPolicy):
    """Ataque por macro, sem requisitos de mana/fúria ou transformação automática."""
    uses_mana = False
