"""Regras de sobrevivência: poção em combate, fuga ao ponto seguro, cura e comida.

Apenas decide; quem executa é o GrindPolicy. Vida vem da barra calibrada.
"""
from dataclasses import dataclass
import math


@dataclass
class SurvivalSettings:
    potion_key: str = ''          # poção/pedra de vida (em combate)
    potion_below: float = .45
    potion_cooldown: float = 120.0
    mana_potion_key: str = ''     # 27/12: poção de mana (em combate); divide a espera com a de vida
    mana_potion_below: float = .30
    flee_below: float = .35       # em combate: abandona a luta e corre ao ponto seguro
    flee_enabled: bool = True
    flee_timeout: float = 40.0
    heal_key: str = ''            # cura fora de combate (macro que sai da forma e cura)
    heal_cast: float = 3.0
    food_key: str = ''            # comida/bebida
    rest_below: float = .60
    rest_until: float = .95
    rest_timeout: float = 40.0

    def validate(self):
        for name in ('potion_below', 'mana_potion_below', 'flee_below', 'rest_below', 'rest_until'):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 < value < 1:
                raise ValueError('Percentual inválido: '+name)
        if self.flee_enabled and self.flee_below <= .25:
            raise ValueError('A fuga precisa começar acima de 25% (abaixo disso o app para por segurança).')
        if not self.rest_below < self.rest_until:
            raise ValueError('"Descansar abaixo de" precisa ser menor que "descansar até".')
        keys = [k for k in (self.potion_key, self.mana_potion_key, self.heal_key, self.food_key) if k]
        if len(set(keys)) != len(keys):
            raise ValueError('Poção de vida, poção de mana, cura e comida precisam de teclas diferentes.')


class Rest:
    """Fora de combate: cura (se houver tecla), depois come, até a vida subir."""

    def __init__(self, settings, now):
        self.s = settings
        self.started = now
        self.step_name = 'curar' if settings.heal_key else 'comer'
        self.until = now
        self.healed = 0
        self.ate = False

    def step(self, now, health, eating, moving):
        s = self.s
        if health >= s.rest_until:
            return 'done', None, 'Vida recuperada.'
        if now-self.started > s.rest_timeout:
            return 'done', None, 'Tempo de descanso esgotado; seguindo com a vida atual.'
        if now < self.until:
            return 'wait', None, 'Aguardando a cura/comida fazer efeito.'
        if moving:
            return 'wait', 'stop', 'Parando para descansar.'
        if self.step_name == 'curar' and self.healed < 2 and health < s.rest_until-.1:
            self.healed += 1
            self.until = now+s.heal_cast+.5
            return 'wait', 'heal', 'Lançando a cura configurada.'
        self.step_name = 'comer'
        if s.food_key and not self.ate and not eating:
            self.ate = True
            self.until = now+1.5
            return 'wait', 'food', 'Comendo/bebendo.'
        return 'wait', None, 'Recuperando a vida.' if eating else 'Regenerando a vida.'


class PotionTimer:
    def __init__(self):
        self.ready_at = 0.0

    def want(self, settings, now, health, combat):
        if settings.potion_key and combat and health < settings.potion_below and now >= self.ready_at:
            self.ready_at = now+settings.potion_cooldown
            return True
        return False

    def want_mana(self, settings, now, mana, combat):
        """mana: 0 a 1, ou None se o addon não informou. No WoW as poções dividem a mesma espera."""
        if (settings.mana_potion_key and combat and mana is not None and mana < settings.mana_potion_below
                and now >= self.ready_at):
            self.ready_at = now+settings.potion_cooldown
            return True
        return False
