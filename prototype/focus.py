"""07/12: o farm só para no F8 (ou no botão Parar).

Se outra janela ficar na frente do WoW, o farm solta as teclas, espera um instante
e traz o WoW de volta. Se a janela da frente for o próprio SanTTos Farm (você foi
clicar em Parar ou olhar o painel), ele dá um tempo antes de puxar o WoW de novo.
"""
import json
import time

RETRY = 1.0       # segundos entre tentativas de trazer o WoW para a frente
OWN_GRACE = 10.0  # tempo para mexer no próprio app antes de o WoW voltar para a frente


class FocusKeeper:
    def __init__(self, app, hwnd, retry=RETRY, own_grace=OWN_GRACE, clock=None):
        self.app, self.hwnd = app, hwnd
        self.retry, self.own_grace = retry, own_grace
        self.clock = clock or (lambda: time.monotonic())
        self.lost_since = None
        self.last_try = None
        self.times_lost = 0

    def _call(self, name, default=None):
        fn = getattr(self.app.windows_api, name, None)
        if fn is None:
            return default
        try:
            return fn()
        except Exception:
            return default

    def ensure(self, on_lost=None):
        """True se o WoW está na frente e o farm pode agir. False: espere e chame de novo."""
        api = self.app.windows_api
        if api.focused(self.hwnd):
            if self.lost_since is not None:
                self.app.log.info(json.dumps({'event': 'focus_back',
                                              'segundos': round(self.clock()-self.lost_since, 1)}))
                self.lost_since = None
            return True
        is_window = getattr(api, 'is_window', None)
        if is_window is not None and not is_window(self.hwnd):
            raise RuntimeError('A janela do WoW foi fechada.')
        now = self.clock()
        if self.lost_since is None:
            self.lost_since, self.last_try = now, None
            self.times_lost += 1
            if on_lost is not None:
                on_lost()
            self.app.log.info(json.dumps({'event': 'focus_lost', 'janela': self._call('foreground_title', '')},
                                         ensure_ascii=False))
        if self._call('foreground_is_own', False) and now-self.lost_since < self.own_grace:
            return False
        if self.last_try is None or now-self.last_try >= self.retry:
            self.last_try = now
            activate = getattr(api, 'activate', None)
            if activate is not None:
                try:
                    if activate(self.hwnd):
                        return self.ensure()
                except Exception:
                    self.app.log.exception('Não foi possível trazer o WoW para a frente')
        return False
