"""Accept Windows Explorer drops through the native Tk window."""
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import sys


def expand(paths):
    result = []
    for value in paths:
        path = Path(value)
        folder = path.is_dir()
        for p in sorted(path.iterdir()) if folder else [path]:
            if p.suffix.lower() not in ('.tif','.tiff') or not p.is_file():
                continue
            if folder and ('stitch' in p.stem.lower() or p.stem.lower() in ('moon','display')
                           or p.stem.lower().startswith('edited_')):
                continue
            result.append(p.resolve())
    return list(dict.fromkeys(result))


def install(root,widget,events):
    if sys.platform!='win32':
        return False
    shell,controls,user = ct.windll.shell32,ct.windll.comctl32,ct.windll.user32
    addr = ct.c_size_t
    msg = [wt.HWND,wt.UINT,addr,ct.c_ssize_t]
    proc = ct.WINFUNCTYPE(ct.c_ssize_t,*(msg+[addr,addr]))
    controls.SetWindowSubclass.argtypes = [wt.HWND,proc,addr,addr]
    controls.RemoveWindowSubclass.argtypes = [wt.HWND,proc,addr]
    controls.DefSubclassProc.argtypes = msg
    controls.DefSubclassProc.restype = ct.c_ssize_t
    shell.DragAcceptFiles.argtypes = [wt.HWND,wt.BOOL]
    shell.DragQueryFileW.argtypes = [wt.HANDLE,wt.UINT,wt.LPWSTR,wt.UINT]
    shell.DragQueryFileW.restype = wt.UINT
    shell.DragFinish.argtypes = [wt.HANDLE]
    user.GetAncestor.argtypes = [wt.HWND,wt.UINT]
    user.GetAncestor.restype = wt.HWND

    @proc
    def callback(hwnd,message,wparam,lparam,ident,data):
        if message==0x233:  # WM_DROPFILES
            paths = []
            try:
                query = shell.DragQueryFileW
                for i in range(query(wparam,0xffffffff,None,0)):
                    buf = ct.create_unicode_buffer(query(wparam,i,None,0)+1)
                    query(wparam,i,buf,len(buf))
                    paths.append(buf.value)
            finally:
                shell.DragFinish(wparam)
            # A posted WM_DROPFILES runs inside Tcl's native event dispatch.
            # Even after_idle calls Tk and can leave _tkinter without a saved
            # Python thread state. Only hand off data here, never call Tk.
            events.put(('drop',paths))
            return 0
        if message==0x82:  # WM_NCDESTROY
            controls.RemoveWindowSubclass(hwnd,callback,ident)
        return controls.DefSubclassProc(hwnd,message,wparam,lparam)

    root.update_idletasks()
    root._drop_proc = callback
    targets = {widget.winfo_id(),user.GetAncestor(root.winfo_id(),2)}
    installed = False
    for hwnd in targets:
        if hwnd and controls.SetWindowSubclass(hwnd,callback,1,0):
            shell.DragAcceptFiles(hwnd,True)
            installed = True
    return installed
