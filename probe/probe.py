import os, subprocess, sys, time, ctypes, tempfile
sys.path.insert(0, os.getcwd())
from snapdesk.platforms.windows import WindowsBackend
import comtypes, comtypes.client
comtypes.client.GetModule("UIAutomationCore.dll")
from comtypes.gen import UIAutomationClient as U
uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
T={50018:"Tab",50019:"TabItem",50004:"Edit",50030:"Document",50003:"ComboBox"}
def pat(e,i,I):
    try:
        p=e.GetCurrentPattern(i)
        return p.QueryInterface(I) if p else None
    except Exception as x: return None
def val(e):
    p=pat(e,10002,U.IUIAutomationValuePattern)
    return p.CurrentValue if p else None
def find(root,ct):
    a=root.FindAll(4,uia.CreatePropertyCondition(30003,ct))
    return [a.GetElement(i) for i in range(a.Length)]
def dump(h):
    r=uia.ElementFromHandle(h)
    t=time.time()
    print("  root:",r.CurrentName,"|",r.CurrentClassName)
    for ct in T:
        for e in find(r,ct):
            s=pat(e,10010,U.IUIAutomationSelectionItemPattern)
            print("   ",T[ct],repr(e.CurrentName[:60]),"cls=",e.CurrentClassName,"id=",e.CurrentAutomationId,"val=",repr(val(e)),"sel=",s and s.CurrentIsSelected, "inv=",bool(pat(e,10000,U.IUIAutomationInvokePattern)))
    print("   dump",round(time.time()-t,2))
P=[os.environ["ProgramFiles"],os.environ["ProgramFiles(x86)"],os.environ["LOCALAPPDATA"]]
C={"chrome":r"Google\Chrome\Application\chrome.exe","edge":r"Microsoft\Edge\Application\msedge.exe","firefox":r"Mozilla Firefox\firefox.exe","brave":r"BraveSoftware\Brave-Browser\Application\brave.exe","opera":r"Opera\opera.exe","operagx":r"Opera GX\opera.exe","vivaldi":r"Vivaldi\Application\vivaldi.exe"}
A=["https://www.python.org/about/","https://example.com/?a=1#x","https://www.wikipedia.org/"]
B=["http://neverssl.com/","https://github.com/mayanzx/snapdesk"]
b=WindowsBackend()
def wins(exe): return [w for w in b.windows() if w.exe.lower()==exe.lower()]
def names(h):
    r=uia.ElementFromHandle(h); print("  ROOT",repr(r.CurrentName),r.CurrentClassName)
    for e in find(r,50000)[:14]: print("     btn",repr(e.CurrentName),e.CurrentClassName,e.CurrentAutomationId)
def kill(exe): subprocess.run(["taskkill","/F","/IM",os.path.basename(exe)],capture_output=True); time.sleep(3)
for n in ["opera","operagx","chrome","edge","brave","firefox"]:
    exe=next((os.path.join(p,C[n]) for p in P if os.path.exists(os.path.join(p,C[n]))),None)
    print("=====",n,exe,flush=True)
    if not exe: continue
    try:
        if n.startswith("opera"):
            subprocess.Popen([exe,"--no-first-run","--new-window",*A]); time.sleep(15)
            subprocess.Popen([exe,"--new-window",*B]); time.sleep(10)
            for w in wins(exe): print(" win",w.title); dump(w.handle)
            time.sleep(1)
            for w in wins(exe):
                dump(w.handle)
                for e in find(uia.ElementFromHandle(w.handle),50019):
                    s=pat(e,10010,U.IUIAutomationSelectionItemPattern)
                    try: s.Select()
                    except Exception as x: print("err",x)
                    time.sleep(.3); r=uia.ElementFromHandle(w.handle)
                    print("  >",e.CurrentName[:40],s and s.CurrentIsSelected,[val(q) for q in find(r,50030)],[val(q) for q in find(r,50004)][:3])
            subprocess.run(["powershell","-c","Add-Type -A System.Windows.Forms,System.Drawing;$b=New-Object Drawing.Bitmap 1920,1080;[Drawing.Graphics]::FromImage($b).CopyFromScreen(0,0,0,0,$b.Size);$b.Save('shot-%s.png')"%n])
        elif n=="firefox":
            for args in (["-private-window","https://example.com/"],["-new-window","https://example.com/"],["https://www.wikipedia.org/","https://www.python.org/"]):
                subprocess.Popen([exe,*args]); time.sleep(10); print(args)
                for w in wins(exe): names(w.handle); time.sleep(1); dump(w.handle)
        else:
            flag="--inprivate" if n=="edge" else "--incognito"
            for lang in ("en-US","pt-BR"):
                subprocess.Popen([exe,"--no-first-run","--lang="+lang,flag,"https://example.com/"]); time.sleep(10)
                for w in wins(exe): uia.ElementFromHandle(w.handle); dump(w.handle); time.sleep(2); print(lang,w.title); names(w.handle)
                kill(exe)
    except Exception:
        import traceback; traceback.print_exc()
    kill(exe)
