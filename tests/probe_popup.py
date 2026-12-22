"""Temporário: por que a popup não abre no Firefox?"""
import ctypes, http.server, os, subprocess, sys, threading, time
from ctypes import wintypes
from pathlib import Path
from snapdesk.platforms import browsers, get_backend, windows as W
from tests import e2e_abas as e
import comtypes
hits = []
class P(e.Page):
    def do_GET(self): hits.append(self.path); super().do_GET()
exe = os.path.join(os.environ["ProgramFiles"], e.PATHS["firefox"][0])
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", 8766), P).serve_forever, daemon=True).start()
e.skip_first_run("firefox", exe)
b = get_backend(); u = ctypes.windll.user32
def state(label):
    print("\n##", label, "pedidos:", [h for h in hits if "favicon" not in h])
    def cb(h, _):
        if W._exe_of(h).lower() == exe.lower() and u.IsWindowVisible(h):
            r = wintypes.RECT(); u.GetWindowRect(h, ctypes.byref(r))
            print("  ", h, W._class_name(h), repr(W._title(h)), "dono", u.GetWindow(h, 4), "ex", hex(u.GetWindowLongPtrW(h, -20) & 0xffffffff), "cloaked", W._is_cloaked(h), (r.left, r.top, r.right, r.bottom), "frente" if u.GetForegroundWindow() == h else "")
        return True
    u.EnumWindows(W.WndEnumProc(cb), 0)
    sys.stdout.flush()
subprocess.Popen([exe, e.LOCAL + "?abre"]); time.sleep(12)
comtypes.CoInitialize(); ui = browsers._Automation()
w = [w for w in b.windows() if w.exe.lower() == exe.lower()][0]
def button():
    for _ in range(30):
        f = ui.root(w.handle).FindAll(4, ui.uia.CreatePropertyCondition(30003, 50000))
        for i in range(f.Length):
            if f.GetElement(i).CurrentName == "abrir popup": return f.GetElement(i)
        time.sleep(.5)
state("inicio")
bt = button(); r = bt.CurrentBoundingRectangle
print("botao", (r.left, r.top, r.right, r.bottom), "tela", u.GetSystemMetrics(0), u.GetSystemMetrics(1))
print("no ponto:", W._title(u.WindowFromPoint(wintypes.POINT((r.left+r.right)//2, (r.top+r.bottom)//2))))
ui._pattern(bt, 10000, ui.api.IUIAutomationInvokePattern).Invoke(); time.sleep(4); state("invoke")
browsers.focus(w.handle); print("cursor", u.SetCursorPos((r.left+r.right)//2, (r.top+r.bottom)//2)); time.sleep(.3)
u.mouse_event(2,0,0,0,0); time.sleep(.1); u.mouse_event(4,0,0,0,0); time.sleep(4); state("clique lento")
bt.SetFocus(); time.sleep(.3); u.keybd_event(0x20,0,0,0); time.sleep(.1); u.keybd_event(0x20,0,2,0); time.sleep(4); state("espaco")
print("nomes na janela:", [(x.CurrentControlType, x.CurrentName) for x in (lambda f:[f.GetElement(i) for i in range(f.Length)])(ui.root(w.handle).FindAll(4, ui.uia.CreateTrueCondition())) if x.CurrentName][:90])
