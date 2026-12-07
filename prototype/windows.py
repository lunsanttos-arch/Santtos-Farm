"""APIs documentadas do Windows: janela, captura e entrada normal de teclado."""
import ctypes
from ctypes import wintypes
import os


KEYS = {**{str(i): 0x30 + i for i in range(10)},
        **{chr(i): i for i in range(65, 91)},
        **{f"F{i}": 0x6F + i for i in range(1, 13)},
        **{f"NUMPAD{i}": 0x60 + i for i in range(10)},
        "SPACE": 0x20, "TAB": 0x09,
        "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
        # 0.8.0: os dois últimos botões da barra principal do WoW (- e =).
        "-": 0xBD, "=": 0xBB}
OEM_KEYS = {0xBD, 0xBB}


def parse_key(value):
    raw = str(value or "").strip()
    value = raw.upper().replace(" ", "")
    if value.startswith("NUM") and not value.startswith("NUMPAD") and value[3:].isdigit():
        value = "NUMPAD" + value[3:]
    if value not in KEYS or value == "F8":
        shown = f' ("{raw}")' if raw else ""
        raise ValueError(f"Tecla não aceita{shown}. Use uma tecla simples: 0–9, A–Z, F1–F12, - ou = "
                         "(sem Shift/Ctrl). F8 é reservado para parar.")
    return KEYS[value]



class FocusLost(RuntimeError):
    """O WoW saiu da frente. Não encerra o farm: o FocusKeeper traz a janela de volta."""

class Windows:
    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("A captura e o teclado desta versão exigem Windows 10/11.")
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        try:
            self.user.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            self.user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except AttributeError:
            self.user.SetProcessDPIAware()
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user.GetWindowTextLengthW.restype = ctypes.c_int
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.IsWindow.argtypes = [wintypes.HWND]
        self.user.IsIconic.argtypes = [wintypes.HWND]
        self.user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        self.user.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user.GetAsyncKeyState.restype = ctypes.c_short
        self.user.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.user.GetCursorPos.restype = wintypes.BOOL
        self.user.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
        self.user.SendInput.restype = wintypes.UINT
        self.user.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        self.user.MapVirtualKeyW.restype = wintypes.UINT
        self.held = set()
        self.mouse_held = False

    def windows(self):
        result = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _):
            if not self.user.IsWindowVisible(hwnd):
                return True
            klass = ctypes.create_unicode_buffer(256)
            self.user.GetClassNameW(hwnd, klass, 256)
            title = ctypes.create_unicode_buffer(self.user.GetWindowTextLengthW(hwnd) + 1)
            self.user.GetWindowTextW(hwnd, title, len(title))
            if klass.value == "GxWindowClass" or "world of warcraft" in title.value.lower():
                result.append((int(hwnd), title.value))
            return True
        self.user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        self.user.EnumWindows(callback_type(callback), 0)
        return result

    def guard(self, hwnd, stop_event):
        """Antes de cada tecla/clique: F8 ou Parar encerram; foco perdido só adia o comando."""
        if stop_event.is_set() or self.emergency():
            raise RuntimeError("Comando cancelado: F8 ou parada.")
        if not self.focused(hwnd):
            raise FocusLost("O WoW saiu da frente; comando adiado.")

    def foreground_is_own(self):
        """A janela da frente é o próprio SanTTos Farm (ex.: indo clicar em Parar)?"""
        hwnd = self.user.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()

    def activate(self, hwnd):
        """Traz o WoW para a frente (restaura se minimizado). Devolve se conseguiu."""
        user = self.user
        user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user.SetForegroundWindow.argtypes = [wintypes.HWND]
        user.BringWindowToTop.argtypes = [wintypes.HWND]
        if user.IsIconic(hwnd):
            user.ShowWindow(hwnd, 9)  # SW_RESTORE
        if not user.SetForegroundWindow(hwnd):
            # O Windows só libera a troca de janela após uma entrada recente;
            # um toque de Alt satisfaz essa regra sem efeito no jogo.
            self._key(0x12)
            self._key(0x12, up=True)
            user.SetForegroundWindow(hwnd)
        user.BringWindowToTop(hwnd)
        return self.focused(hwnd)

    def is_window(self, hwnd):
        return bool(self.user.IsWindow(hwnd))

    def focused(self, hwnd):
        return int(self.user.GetForegroundWindow() or 0) == int(hwnd)

    def foreground_title(self):
        """Nome da janela que está na frente (para saber quem tirou o foco do WoW)."""
        hwnd = self.user.GetForegroundWindow()
        if not hwnd:
            return ''
        title = ctypes.create_unicode_buffer(self.user.GetWindowTextLengthW(hwnd) + 1)
        self.user.GetWindowTextW(hwnd, title, len(title))
        return title.value

    def emergency(self):
        return bool(self.user.GetAsyncKeyState(0x77) & 0x8001)

    def geometry(self, hwnd):
        if not self.user.IsWindow(hwnd) or self.user.IsIconic(hwnd):
            raise RuntimeError("A janela do WoW foi fechada ou minimizada.")
        rect = wintypes.RECT()
        point = wintypes.POINT(0, 0)
        if not self.user.GetClientRect(hwnd, ctypes.byref(rect)) or not self.user.ClientToScreen(hwnd, ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            raise RuntimeError("A janela não está disponível para captura.")
        return [point.x, point.y, width, height]

    def capture(self, hwnd, screen):
        from PIL import Image
        x, y, width, height = self.geometry(hwnd)
        raw = screen.grab({"left": x, "top": y, "width": width, "height": height})
        return Image.frombytes("RGB", raw.size, raw.rgb), [x, y, width, height]

    def _key(self, vk, up=False):
        # INPUT precisa conter a união completa (40 bytes no Windows x64).
        pointer = ctypes.c_size_t
        class Keyboard(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", pointer)]
        class Mouse(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG),
                        ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", pointer)]
        class Payload(ctypes.Union):
            _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]
        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("payload", Payload)]
        data = Input()
        data.type = 1
        flags = (2 if up else 0) | (1 if vk in (0x25, 0x26, 0x27, 0x28) else 0)
        # Teclas de símbolo (- e =) vão também com o código físico, que o jogo usa para elas.
        scan = self.user.MapVirtualKeyW(vk, 0) if vk in OEM_KEYS else 0
        data.payload.keyboard = Keyboard(vk, scan, flags, 0, 0)
        if self.user.SendInput(1, ctypes.byref(data), ctypes.sizeof(Input)) != 1:
            raise RuntimeError("Windows recusou a tecla. Confira se o WoW e o app usam o mesmo nível de permissão.")

    def tap(self, key, hwnd, stop_event):
        vk = parse_key(key)
        self.guard(hwnd, stop_event)
        if any(self.user.GetAsyncKeyState(modifier) & 0x8000 for modifier in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
            raise RuntimeError("Modificador de teclado pressionado; sessão interrompida.")
        self._key(vk)
        self.held.add(vk)
        try:
            stop_event.wait(0.035)
        finally:
            self._key(vk, up=True)
            self.held.discard(vk)

    def key_down(self, key, hwnd, stop_event):
        """Segura uma tecla (andar para frente). release() solta tudo ao parar."""
        vk = parse_key(key)
        self.guard(hwnd, stop_event)
        if vk not in self.held:
            self._key(vk)
            self.held.add(vk)

    def key_up(self, key):
        vk = parse_key(key)
        if vk in self.held:
            try:
                self._key(vk, up=True)
            finally:
                self.held.discard(vk)

    def hold(self, key, seconds, hwnd, stop_event):
        """Segura por um tempo curto (virar). Máximo 0,8 s."""
        vk = parse_key(key)
        self.guard(hwnd, stop_event)
        self._key(vk)
        self.held.add(vk)
        try:
            stop_event.wait(max(0.02, min(float(seconds), 0.8)))
        finally:
            self._key(vk, up=True)
            self.held.discard(vk)

    def release(self):
        for vk in tuple(self.held):
            try:
                self._key(vk, up=True)
            finally:
                self.held.discard(vk)
        if getattr(self, "mouse_held", False):
            try:
                self._mouse_button(up=True)
            finally:
                self.mouse_held = False

    def cancel_movement(self, key, hwnd):
        """Interrompe Click to Move. Sem foco, envia apenas à janela original.

        Mensagens em segundo plano dependem do cliente; não são garantia de freio.
        """
        import time
        vk = parse_key(key)
        if self.focused(hwnd):
            self._key(vk)
            try:
                time.sleep(.06)
            finally:
                self._key(vk, up=True)
        else:
            self.user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            scan = self.user.MapVirtualKeyW(vk, 0)
            flags = 1 | (scan << 16) | ((1 << 24) if vk in (0x25, 0x26, 0x27, 0x28) else 0)
            self.user.PostMessageW(hwnd, 0x100, vk, flags)
            self.user.PostMessageW(hwnd, 0x101, vk, flags | (3 << 30))

    def cursor_position(self, hwnd):
        point = wintypes.POINT()
        if not self.user.GetCursorPos(ctypes.byref(point)):
            raise RuntimeError("Não foi possível ler o cursor.")
        left, top, width, height = self.geometry(hwnd)
        x, y = point.x-left, point.y-top
        if not (0 <= x < width and 0 <= y < height):
            raise RuntimeError("O cursor saiu da janela do jogo.")
        return (x, y)

    def _mouse_button(self, up=False):
        class Keyboard(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Mouse(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Payload(ctypes.Union):
            _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]
        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("payload", Payload)]
        data = Input()
        data.type = 0
        data.payload.mouse.flags = 0x0010 if up else 0x0008
        if self.user.SendInput(1, ctypes.byref(data), ctypes.sizeof(Input)) != 1:
            raise RuntimeError("O Windows recusou o clique do mouse.")

    def move_cursor(self, hwnd, x, y):
        """Põe o mouse num ponto da janela do WoW (coordenadas da captura)."""
        left, top, width, height = self.geometry(hwnd)
        x, y = int(round(x)), int(round(y))
        if not (0 <= x < width and 0 <= y < height):
            raise RuntimeError("Ponto fora da janela do jogo.")
        self.user.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        self.user.SetCursorPos.restype = wintypes.BOOL
        if not self.user.SetCursorPos(left+x, top+y):
            raise RuntimeError("O Windows recusou mover o mouse.")
        return (x, y)

    def cursor_handle(self):
        """Identificador do desenho atual do cursor. O WoW troca o cursor em cima de
        objetos que você pode usar (como a SUA boia). None se indisponível."""
        class CursorInfo(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("cursor", wintypes.HANDLE), ("point", wintypes.POINT)]
        info = CursorInfo()
        info.size = ctypes.sizeof(CursorInfo)
        self.user.GetCursorInfo.argtypes = [ctypes.POINTER(CursorInfo)]
        self.user.GetCursorInfo.restype = wintypes.BOOL
        if not self.user.GetCursorInfo(ctypes.byref(info)):
            return None
        return int(info.cursor or 0) or None

    def click_at(self, hwnd, x, y, stop_event, settle=.07):
        """Pesca: leva o mouse até a boia e dá um clique direito.
        settle=0 quando o mouse já está parado ali (puxada mais rápida)."""
        self.guard(hwnd, stop_event)
        point = self.move_cursor(hwnd, x, y)
        if settle:
            stop_event.wait(settle)
        self.right_click(hwnd, point, stop_event)

    def right_click(self, hwnd, expected_cursor, stop_event):
        self.guard(hwnd, stop_event)
        if any(self.user.GetAsyncKeyState(key) & 0x8000 for key in (0x01, 0x02, 0x10, 0x11, 0x12, 0x5B, 0x5C)):
            raise RuntimeError("Solte os botões do mouse e modificadores antes do teste.")
        current = self.cursor_position(hwnd)
        if max(abs(a-b) for a, b in zip(current, expected_cursor)) > 2:
            raise RuntimeError("O cursor mudou desde a leitura; clique cancelado.")
        self.mouse_held = True
        try:
            self._mouse_button()
            stop_event.wait(.035)
        finally:
            self._mouse_button(up=True)
            self.mouse_held = False
