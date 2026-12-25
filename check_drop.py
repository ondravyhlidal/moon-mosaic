"""Windows regression test for posted Explorer drops during Tk mainloop.
Run with no arguments, 'all' or 'folder'. Add 'tree' to target the list.
"""
from gui import *
import struct,ctypes as ct,sys
root=tk.Tk()
root.withdraw()
app=Window(root)
folder = Path('images').resolve()
paths = drops.expand([folder])
assert paths, 'Put test frames in images first'
if 'folder' in sys.argv:
    paths=[folder]
elif 'all' not in sys.argv:
    paths=paths[:2]
expected = drops.expand(paths)
errors = []
root.report_callback_exception=lambda a,b,c: errors.append(str(b))
messagebox.showerror=lambda title,msg,**kw: errors.append(str(msg))
def post():
    data=struct.pack('IiiII',20,0,0,0,1)+('\0'.join(map(str,paths))+'\0\0').encode('utf-16-le')
    k=ct.windll.kernel32
    k.GlobalAlloc.restype=ct.c_void_p
    k.GlobalLock.restype=ct.c_void_p
    handle=ct.c_void_p(k.GlobalAlloc(0x42,len(data)))
    ptr=k.GlobalLock(handle)
    ct.memmove(ptr,data,len(data))
    k.GlobalUnlock(handle)
    hwnd=app.tree.winfo_id() if 'tree' in sys.argv else ct.windll.user32.GetAncestor(root.winfo_id(),2)
    print('posting',hwnd,len(paths),flush=True)
    assert ct.windll.user32.PostMessageW(ct.c_void_p(hwnd),0x233,handle,0)
def check():
    if errors or (app.paths and not app.busy):
        print('loaded',len(app.paths),flush=True)
        root.destroy()
    else:
        root.after(100,check)
root.after(200,post)
root.after(300,check)
root.after(90000,root.destroy)
root.mainloop()
assert not errors,errors
assert app.paths==expected and not app.busy
assert len(app.images)==len(app.icons)==len(expected)
