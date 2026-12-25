from gui import *
import tempfile,time,ctypes as ct,struct
from editor import Editor
from develop import load
import tifffile
root=tk.Tk()
root.withdraw()
errors=[]
root.report_callback_exception=lambda a,b,c: errors.append(str(b))
messagebox.showerror=lambda title,msg,**kw:errors.append(str(msg))
app=Window(root)
def wait(job):
    start=time.time()
    root.update()
    while (job.busy or (job is app and not app.events.empty())) and time.time()-start<180:
        root.update()
        time.sleep(.025)
    root.update()
    assert not errors and not job.busy,errors

def drop_files(paths):
    data=struct.pack('IiiII',20,0,0,0,1)+('\0'.join(paths)+'\0\0').encode('utf-16-le')
    k=ct.windll.kernel32
    k.GlobalAlloc.restype=ct.c_void_p
    k.GlobalLock.restype=ct.c_void_p
    handle=ct.c_void_p(k.GlobalAlloc(0x42,len(data)))
    ptr=k.GlobalLock(handle)
    ct.memmove(ptr,data,len(data))
    k.GlobalUnlock(handle)
    ct.windll.user32.SendMessageW(ct.c_void_p(app.tree.winfo_id()),0x233,handle,0)
    wait(app)
with tempfile.TemporaryDirectory(dir='.') as tmp:
    folder=Path(tmp).resolve()
    data=folder/'mixed files'
    data.mkdir()
    im=np.zeros((600,800,3),np.uint16)
    cv.circle(im,(380,280),230,(23000,31000,33000),-1)
    im[310:320]=0
    for name in ('one test.tif','two.tiff','three_stitch.tif'):
        tifffile.imwrite(str(data/name),im,photometric='rgb')
    drop_files([str(data/'two.tiff'),str(data)])
    print('Drop',app.paths)
    assert len(app.paths)==2
    tifffile.imwrite(str(folder/'moon.tif'),im,photometric='rgb')
    mask=np.ones((600,800),np.uint8)
    mask[310:320]=0
    moon.write_png(folder/'coverage.png',mask)
    app.job = dict(files=app.paths,draft=im[:,:,::-1].astype(np.float32),size=(6400,4800))
    app.controls()
    for mode in ('Balanced','Corrected','Color field','Brightness field'):
        app.mode.set(mode)
        app.refresh()
        assert app.picture.size==(800,600)
    app.job = None
    app.result=folder
    app.edit()
    e=app.editor
    e.win.withdraw()
    e.canvas.winfo_width=lambda:610
    e.canvas.winfo_height=lambda:580
    e.mode.set('Square')
    e.change_frame(None)
    e.fix.invoke()
    wait(e)
    print(e.files,app.views['values'])
    assert e.path.name=='display.tif'
    e.vars['Brightness'].set(25)
    e.vars['Color'].set(60)
    e.vars['Iterations'].set(3)
    e.set_view('detail')
    e.set_view('fit')
    from types import SimpleNamespace
    def gesture(x,y,r,b):
        e.press(SimpleNamespace(x=x,y=y))
        ev=SimpleNamespace(x=r,y=b)
        e.drag(ev)
        e.release(ev)
    old=e.rect()
    e.zoom_box()
    gesture(100,150,400,400)
    assert e.view=='zoom' and e.rect()==old
    e.set_view('fit')
    e.draw_crop()
    gesture(100,150,400,400)
    assert e.rect()==old and e.pending
    first=e.pending
    gesture(220,240,240,260)
    assert first!=e.pending
    e.hover(SimpleNamespace(x=420,y=420))
    gesture(420,420,460,470)
    assert e.pending[2]-e.pending[0]>first[2]-first[0]
    new=e.pending
    e.apply_btn.invoke()
    assert e.mode.get()=='Manual' and e.rect()==new
    e.undo_btn.invoke()
    assert e.rect()==old
    e.redo_btn.invoke()
    assert e.rect()==new
    e.draw_crop()
    gesture(200,250,230,260)
    e.cancel_tool()
    assert e.rect()==new
    e.clear()
    e.travel(False)
    assert e.rect()==new and e.vars['Brightness'].get()==25
    e.travel(False)
    e.vars['Exposure'].set(1)
    assert not e.future
    e.travel(False)
    e.draw_crop()
    gesture(100,150,400,400)
    e.apply_crop()
    print(e.rect())
    dest=folder/'test.tif'
    filedialog.asksaveasfilename=lambda **kw:str(dest)
    e.save.invoke()
    wait(e)
    print(e.path,e.image.shape)
    assert e.path==dest
    e.close()
    root.destroy()
    assert not errors,errors
