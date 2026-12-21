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
C={"chrome":r"Google\Chrome\Application\chrome.exe","edge":r"Microsoft\Edge\Application\msedge.exe","firefox":r"Mozilla Firefox\firefox.exe","brave":r"BraveSoftware\Brave-Browser\Application\brave.exe","opera":r"Programs\Opera\opera.exe","operagx":r"Programs\Opera GX\opera.exe","vivaldi":r"Vivaldi\Application\vivaldi.exe"}
A=["https://www.python.org/about/","https://example.com/?a=1#x","https://www.wikipedia.org/"]
B=["http://neverssl.com/","https://github.com/mayanzx/snapdesk"]
b=WindowsBackend()
for n,rel in C.items():
    exe=next((os.path.join(p,rel) for p in P if os.path.exists(os.path.join(p,rel))),None)
    print("=====",n,exe,flush=True)
    if not exe: continue
    try:
        extra=[] if n=="firefox" else ["--no-first-run","--no-default-browser-check"]
        def cmd(u): return [exe,"-new-window",u[0]]+[y for x in u[1:] for y in("-new-tab",x)] if n=="firefox" else [exe,*extra,"--new-window",*u]
        subprocess.Popen(cmd(A)); time.sleep(12)
        subprocess.Popen(cmd(B)); time.sleep(8)
        ws=[w for w in b.windows() if w.exe.lower()==exe.lower()]
        for w in ws: print(" win",w.handle,w.title)
        for w in ws: dump(w.handle)
        time.sleep(2)
        for w in ws:
            r=uia.ElementFromHandle(w.handle)
            print(" -- switching",w.title)
            for e in find(r,50019):
                t=time.time()
                s=pat(e,10010,U.IUIAutomationSelectionItemPattern)
                try: s.Select()
                except Exception as x: print("   select err",x)
                for d in(.05,.2,.5,1.0):
                    time.sleep(d)
                    print("   ",repr(e.CurrentName[:40]),"t",round(time.time()-t,2),"sel",s and s.CurrentIsSelected,"docs",[val(q) for q in find(r,50030)],"edits",[val(q) for q in find(r,50004)][:3],flush=True)
        subprocess.run(["powershell","-c","Add-Type -A System.Windows.Forms,System.Drawing;$b=New-Object Drawing.Bitmap 1920,1080;[Drawing.Graphics]::FromImage($b).CopyFromScreen(0,0,0,0,$b.Size);$b.Save('shot-%s.png')"%n])
        ctypes.windll.user32.ShowWindow(ws[0].handle,6); time.sleep(1); print(" -- minimized"); dump(ws[0].handle)
    except Exception as x:
        import traceback; traceback.print_exc()
    subprocess.run(["taskkill","/F","/IM",os.path.basename(exe)],capture_output=True); time.sleep(2)
