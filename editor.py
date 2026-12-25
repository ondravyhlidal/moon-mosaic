"""Non-destructive desktop editor for finished lunar mosaics."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from tempfile import TemporaryDirectory
import queue
import threading
import cv2 as cv
import numpy as np
from PIL import Image, ImageTk
from theme import BG,PANEL,LINE,WHITE,MUTED,BLUE,button,label
import develop
import cosmetic


class Editor:
    def __init__(self,parent,source,folder,on_change):
        self.win = w = tk.Toplevel(parent,bg=BG) if parent is not None else tk.Tk()
        if parent is None:
            ttk.Style(w).theme_use('clam')
        w.configure(bg=BG)
        w.title('Moon Mosaic   /   Post-processing')
        w.geometry('{}x{}'.format(min(1400,w.winfo_screenwidth()-60),min(930,w.winfo_screenheight()-90)))
        w.minsize(910,650)
        self.on_change = on_change
        self.folder = folder
        self.files = []
        self.history = {}
        self.past,self.future = [],[]
        self.restoring = self.sliding = False
        self.pending = self.gesture = self.baseline = None
        self.zoom_scale = 1.
        self.tool = None
        self.path = self.image = self.timer = self.manual = self.focus = None
        self.queue = queue.Queue()
        self.busy = False
        self.vars,self.defaults,self.sliders = {},{},[]
        self.mode = tk.StringVar(value='Original')
        self.before = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value='Open a 16-bit TIFF to begin.')
        self.info = tk.StringVar()
        head = tk.Frame(w,bg=BG)
        head.pack(fill='x',padx=16,pady=12)
        label(head,'Post-processing',WHITE,16,True).pack(side='left')
        self.undo_btn = button(head,'Undo',lambda:self.travel(False))
        self.undo_btn.pack(side='left',padx=(20,5))
        self.redo_btn = button(head,'Redo',lambda:self.travel(True))
        self.redo_btn.pack(side='left')
        w.bind('<Control-z>',lambda e:self.travel(False))
        w.bind('<Control-y>',lambda e:self.travel(True))
        w.bind('<Control-Shift-Z>',lambda e:self.travel(True))
        w.bind('<Escape>',lambda e:self.cancel_tool())
        w.bind('<Return>',lambda e:self.apply_crop() if self.view=='crop' else None)
        self.save = button(head,'Export TIFF…',self.export,True)
        self.save.pack(side='right')
        self.open = button(head,'Open TIFF…',self.pick)
        self.open.pack(side='right',padx=10)
        foot = tk.Frame(w,bg=PANEL)
        foot.pack(side='bottom',fill='x')
        self.progress = ttk.Progressbar(foot,length=140)
        self.progress.pack(side='left',padx=12,pady=14)
        label(foot,'',textvariable=self.status,anchor='w').pack(side='left',fill='x',expand=True)
        side = tk.Frame(w,bg=PANEL,width=338)
        side.pack(side='right',fill='y',padx=12,pady=(0,12))
        side.pack_propagate(False)
        label(side,'Processed images',BLUE,11,True).pack(anchor='w',padx=14,pady=(10,4))
        listbox = tk.Frame(side,bg=BG)
        listbox.pack(fill='x',padx=12)
        scroll = ttk.Scrollbar(listbox)
        scroll.pack(side='right',fill='y')
        self.list = tk.Listbox(listbox,height=4,yscrollcommand=scroll.set,bg=BG,fg=WHITE,font=('Segoe UI',10),
                               selectbackground='#285365',selectforeground=WHITE,
                               highlightthickness=0,bd=0,exportselection=False)
        self.list.pack(fill='x',expand=True)
        scroll.config(command=self.list.yview)
        self.list.bind('<<ListboxSelect>>',self.select)
        self.fix = button(side,'Cosmetic correction',self.cosmetic)
        self.fix.pack(fill='x',padx=12,pady=6)
        self.hint = label(side,'',MUTED,9,justify='left',wraplength=306)
        self.hint.pack(anchor='w',padx=12)
        self.reset = button(side,'Reset edits',self.clear)
        self.reset.pack(side='bottom',fill='x',padx=12,pady=8)
        tabs = ttk.Notebook(side)
        tabs.pack(fill='both',expand=True,padx=10,pady=(8,0))
        def page(title):
            f = tk.Frame(tabs,bg=PANEL)
            tabs.add(f,text=title)
            return f
        tone = page('Light')
        for k in ['Exposure','Contrast','Highlights','Shadows','Clarity']:
            if k=='Exposure':
                self.slider(tone,k,-3,3,.05,0)
            else:
                self.slider(tone,k,-100,100,1,0)
        color = page('Color')
        for k in ['Warmth','Tint','Saturation']:
            self.slider(color,k,-100,100,1,0)
        gradient = page('Gradient')
        self.slider(gradient,'Brightness',0,100,5,0)
        self.slider(gradient,'Color',0,100,5,0)
        self.slider(gradient,'Scale px',128,2048,64,640)
        label(gradient,'Additional correction for this TIFF. Start with 20–30% brightness. Strong correction can flatten natural lunar shading.',MUTED,9,justify='left',wraplength=280).pack(anchor='w',padx=8,pady=8)
        detail = page('Detail')
        label(detail,'Richardson–Lucy deconvolution',BLUE,10,True).pack(anchor='w',padx=8,pady=8)
        self.slider(detail,'Radius',.5,4,.1,1.5)
        self.slider(detail,'Iterations',0,15,1,0)
        label(detail,'Radius is the estimated blur sigma in pixels. Start at 1.5 px and 3 iterations. Zero iterations disables sharpening. Inspect at 1:1 for halos and noise.',MUTED,9,justify='left',wraplength=285).pack(anchor='w',padx=8,pady=8)
        crop = page('Frame')
        self.combo = ttk.Combobox(crop,values=('Original','Square','Proportional','Manual'),
                                  textvariable=self.mode,state='readonly')
        self.combo.pack(fill='x',padx=8,pady=10)
        self.combo.bind('<<ComboboxSelected>>',self.change_frame)
        self.slider(crop,'Margin %',0,30,1,5)
        self.cropbtn = button(crop,'Draw or edit crop',self.draw_crop)
        self.cropbtn.pack(fill='x',padx=8,pady=6)
        label(crop,'Square centers the illuminated Moon. Proportional fits the visible shape of a crescent. Extra space is black. Move the crop or drag its handles, then click Apply crop.',MUTED,9,justify='left',wraplength=280).pack(anchor='w',padx=8)
        body = tk.Frame(w,bg=BG)
        body.pack(fill='both',expand=True,padx=(12,0),pady=(0,12))
        bar = tk.Frame(body,bg=BG)
        bar.pack(fill='x',pady=(0,8))
        self.fit = button(bar,'Fit',lambda:self.set_view('fit'))
        self.fit.pack(side='left')
        self.detail = button(bar,'1:1 detail',lambda:self.set_view('detail'))
        self.detail.pack(side='left',padx=6)
        self.zoom_btn = button(bar,'Zoom box',self.zoom_box)
        self.zoom_btn.pack(side='left',padx=(0,5))
        self.compare = tk.Checkbutton(bar,text='Before',variable=self.before,command=self.render,
                          bg=BG,fg=WHITE,activebackground=BG,activeforeground=BLUE,selectcolor=LINE)
        self.compare.pack(side='left')
        label(bar,'',BLUE,9,textvariable=self.info).pack(side='right')
        self.tools = tk.Frame(body,bg=BG)
        self.apply_btn = button(self.tools,'Apply crop',self.apply_crop,True)
        button(self.tools,'Cancel  (Esc)',self.cancel_tool).pack(side='left',padx=5)
        self.tip = label(self.tools,'',MUTED,9)
        self.tip.pack(side='right')
        self.canvas = tk.Canvas(body,bg='#07090d',highlightthickness=0)
        self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',self.schedule)
        self.canvas.bind('<Button-1>',self.press)
        self.canvas.bind('<B1-Motion>',self.drag)
        self.canvas.bind('<ButtonRelease-1>',self.release)
        self.canvas.bind('<Double-Button-1>',self.inspect)
        self.canvas.bind('<Motion>',self.hover)
        self.view = 'fit'
        self.controls()
        w.protocol('WM_DELETE_WINDOW',self.close)
        if source:
            self.add(source)

    def slider(self,parent,key,lo,hi,step,default):
        row = tk.Frame(parent,bg=PANEL)
        row.pack(fill='x',padx=6,pady=6)
        label(row,key,width=10,anchor='w').pack(side='left')
        var = tk.DoubleVar(value=default)
        self.vars[key],self.defaults[key] = var,default
        val = label(row,str(default),BLUE,9,width=5,anchor='e')
        val.pack(side='right')
        def change(*args):
            val.config(text='%g'%var.get())
            if not self.sliding:
                self.record()
            self.schedule()
        var.trace_add('write',change)
        slider = tk.Scale(row,variable=var,from_=lo,to=hi,resolution=step,orient='horizontal',
                          showvalue=False,bg=PANEL,troughcolor=LINE,highlightthickness=0,
                          activebackground=BLUE,bd=0,width=14,sliderlength=16)
        slider.pack(side='left',fill='x',expand=True)
        self.sliders.append(slider)
        slider.bind('<ButtonPress-1>',lambda e:setattr(self,'sliding',True))
        slider.bind('<ButtonRelease-1>',self.finish_slider)
        slider.bind('<Double-Button-1>',lambda e:var.set(default))

    def finish_slider(self,event):
        self.sliding = False
        self.record()

    def snapshot(self):
        return ({k:v.get() for k,v in self.vars.items()},self.mode.get(),self.manual)

    def update_history(self):
        for btn,stack in ((self.undo_btn,self.past),(self.redo_btn,self.future)):
            btn.config(state='normal' if stack and not self.busy and not self.tool else 'disabled')

    def record(self):
        if self.restoring or self.path is None:
            return
        current = self.snapshot()
        if self.baseline is not None and current!=self.baseline:
            self.past.append(self.baseline)
            self.past = self.past[-100:]
            self.future.clear()
        self.baseline = current
        self.update_history()

    def restore(self,state):
        values,mode,self.manual = state
        self.restoring = True
        try:
            for k,value in values.items():
                self.vars[k].set(value)
            self.mode.set(mode)
        finally:
            self.restoring = False
        self.before.set(False)

    def travel(self,redo):
        src,dst = (self.future,self.past) if redo else (self.past,self.future)
        if self.busy or self.tool or not src:
            return 'break'
        dst.append(self.baseline)
        old = self.rect()
        self.baseline = src.pop()
        self.restore(self.baseline)
        if old!=self.rect():
            self.focus = None
            self.set_view('fit')
        else:
            self.render()
        self.update_history()
        self.status.set('Redid edit.' if redo else 'Undid edit.')
        return 'break'

    def settings(self):
        return {k:v.get() for k,v in self.vars.items() if k not in ('Margin %','Brightness','Color','Scale px')}

    def gradient(self):
        key = tuple(self.vars[k].get() for k in ('Color','Brightness','Scale px'))
        if self.field_key!=key:
            self.field = develop.gradient_field(self.image,*key)
            self.field_key = key
        return self.field

    def controls(self):
        self.update_history()
        ok = self.path is not None and not self.busy and not self.tool
        self.combo.config(state='readonly' if ok else 'disabled')
        for b in [self.save,self.fit,self.detail,self.compare,self.reset,self.cropbtn,self.zoom_btn]+self.sliders:
            b.config(state='normal' if ok else 'disabled')
        for b in (self.open,self.list):
            b.config(state='disabled' if self.busy or self.tool else 'normal')
        can = ok and self.path.name.lower()=='moon.tif' and (self.path.parent/'coverage.png').exists()
        self.fix.config(state='normal' if can else 'disabled')
        self.hint.config(text='Fills narrow gaps in a separate display copy.' if can else
                         'Select moon.tif with its coverage.png to correct gaps.')

    def pick(self):
        path = filedialog.askopenfilename(parent=self.win,initialdir=str(self.folder),
                    filetypes=[('16-bit RGB TIFF','*.tif *.tiff')])
        if path:
            self.add(Path(path))

    def add(self,path,keep=False):
        if self.busy or self.tool:
            return
        path = Path(path).resolve()
        try:
            image = develop.load(path)
            h,w = image.shape[:2]
            s = min(1.,1200/max(w,h))
            thumb = cv.resize(image,(max(1,round(w*s)),max(1,round(h*s))),interpolation=cv.INTER_AREA)
            detected = develop.bounds(thumb,image.shape)
        except Exception as exc:
            messagebox.showerror('Cannot load TIFF',str(exc),parent=self.win)
            return
        if self.path is not None:
            self.history[self.path] = self.snapshot(),self.past,self.future
        self.field_key = self.field = None
        self.path,self.folder,self.image,self.thumb,self.detected = path,path.parent,image,thumb,detected
        names = {'moon.tif':'Original mosaic','display.tif':'Cosmetic corrected'}
        siblings = [self.folder/k for k in names] if path.name in names else []
        for f in siblings+[path]:
            if f.is_file() and f not in self.files:
                self.files.append(f)
                self.list.insert('end','  '+names.get(f.name,f.name)+'   ·   '+f.parent.name)
        i = self.files.index(path)
        self.list.selection_clear(0,'end')
        self.list.selection_set(i)
        self.list.see(i)
        previous = self.snapshot() if keep else (self.defaults,'Original',None)
        state,self.past,self.future = self.history.get(path,(previous,[],[]))
        self.restore(state)
        self.baseline = self.snapshot()
        if keep and previous!=state:
            self.restore(previous)
            self.record()
        self.view = 'fit'
        self.focus = None
        self.canvas.config(cursor='')
        self.before.set(False)
        self.controls()
        self.status.set('Double-click a feature for 1:1 detail.   '+str(path))
        self.render()

    def select(self,event):
        if self.list.curselection() and not self.busy:
            chosen = self.files[self.list.curselection()[0]]
            if chosen!=self.path:
                keep = (self.path.parent==chosen.parent and
                        {chosen.name,self.path.name}=={'display.tif','moon.tif'})
                self.add(chosen,keep)

    def clear(self):
        self.restore((self.defaults,'Original',None))
        self.record()
        self.focus = None
        self.set_view('fit')

    def rect(self):
        h,w = self.image.shape[:2]
        mode = self.mode.get()
        if mode=='Manual' and self.manual:
            return self.manual
        if mode in ('Square','Proportional') and self.detected:
            return develop.frame(self.detected,mode,self.vars['Margin %'].get())
        return (0,0,w,h)

    def change_frame(self,event):
        if self.mode.get()=='Manual':
            self.mode.set(self.baseline[1])
            self.draw_crop()
        else:
            if not self.detected and self.mode.get()!='Original':
                self.status.set('Moon detection failed. Draw a crop manually.')
            self.record()
            self.set_view('fit')

    def begin_tool(self,tool):
        self.tool = tool
        self.gesture = None
        self.pending = None
        self.old_view = self.view
        self.tools.pack(fill='x',before=self.canvas,pady=(0,6))
        self.canvas.config(cursor='cross')
        self.controls()

    def draw_crop(self):
        self.begin_tool('crop')
        self.pending = self.manual if self.mode.get()=='Manual' else None
        self.apply_btn.pack(side='left')
        self.tip.config(text='Drag inside to move · Drag edges or corners to resize')
        self.status.set('Draw a crop. Press Enter to apply or Esc to cancel.')
        self.set_view('crop')

    def zoom_box(self):
        self.begin_tool('zoom')
        self.tip.config(text='Drag around the area to magnify')
        self.status.set('Zoom changes the view only. Your export area stays the same.')

    def end_tool(self):
        self.tool = self.pending = self.gesture = None
        self.apply_btn.pack_forget()
        self.tools.pack_forget()
        self.controls()

    def cancel_tool(self):
        if self.tool:
            self.end_tool()
            self.set_view(self.old_view)
            self.status.set('Selection cancelled.')

    def apply_crop(self):
        if self.tool!='crop' or not self.pending:
            return
        self.manual = self.pending
        self.mode.set('Manual')
        self.end_tool()
        self.record()
        self.focus = None
        self.set_view('fit')
        self.status.set('Crop applied. Reopen Draw or edit crop to adjust it.')

    def set_view(self,view):
        self.view = view
        self.canvas.config(cursor='cross' if self.tool else 'fleur' if view in ('detail','zoom') else '')
        self.render()

    def schedule(self,*args):
        if self.timer:
            self.win.after_cancel(self.timer)
        self.timer = self.win.after(120,self.render)

    def render(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        c = self.canvas
        cw,ch = c.winfo_width(),c.winfo_height()
        if self.image is None or min(cw,ch)<5:
            return
        h,w = self.image.shape[:2]
        x,y,r,b = self.rect()
        self.info.set('{} × {} px'.format(r-x,b-y))
        try:
            field = None if self.before.get() or self.view=='crop' else self.gradient()
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if self.view=='crop':
            x,y,r,b = 0,0,w,h
        if self.view in ('detail','zoom'):
            cx,cy = self.focus or ((x+r)//2,(y+b)//2)
            s = 1. if self.view=='detail' else max(self.zoom_scale,min(cw/(r-x),ch/(b-y)))
            rw,rh = min(r-x,max(1,round(cw/s))),min(b-y,max(1,round(ch/s)))
            l = min(max(cx-rw//2,x),r-rw)
            t = min(max(cy-rh//2,y),b-rh)
            self.focus = (l+rw//2,t+rh//2)
            rect = (l,t,l+rw,t+rh)
            dw,dh = max(1,round(rw*s)),max(1,round(rh*s))
            if s>=.75:
                out = develop.extract(self.image,rect) if self.before.get() else develop.process(self.image,rect,self.settings(),field)
                if (rw,rh)!=(dw,dh):
                    out = cv.resize(out,(dw,dh),interpolation=cv.INTER_LINEAR)
            else:
                # Downsample the visible source directly without allocating a full-size crop.
                out = np.zeros((dh,dw,3),np.uint16)
                a,d,u,v = max(0,l),max(0,t),min(w,l+rw),min(h,t+rh)
                left,top = round((a-l)*s),round((d-t)*s)
                right,bottom = round((u-l)*s),round((v-t)*s)
                if right>left and bottom>top:
                    out[top:bottom,left:right] = cv.resize(self.image[d:v,a:u],(right-left,bottom-top),interpolation=cv.INTER_AREA)
                if not self.before.get():
                    if field is not None:
                        mat = np.float64([[8*s,0,-l*s],[0,8*s,-t*s]])
                        local = cv.warpAffine(field,mat,(dw,dh),borderMode=cv.BORDER_REPLICATE)
                        out = develop.corrected_rgb(out,local,preview=True)
                    out = develop.grade(out,self.settings(),s)
            self.viewport = rect
            self.transform = ((cw-dw)//2,(ch-dh)//2,s,l,t)
            self.info.set('{:.0%}   ·   {} × {} px'.format(s,r-x,b-y))
        else:
            s = min(cw/(r-x),ch/(b-y))
            dw,dh = max(1,round((r-x)*s)),max(1,round((b-y)*s))
            self.viewport = (x,y,r,b)
            self.transform = ((cw-dw)//2,(ch-dh)//2,s,x,y)
            matrix = np.float64([[s*w/self.thumb.shape[1],0,-x*s],[0,s*h/self.thumb.shape[0],-y*s]])
            out = cv.warpAffine(develop.corrected_rgb(self.thumb,field,preview=True),matrix,(dw,dh))
            if self.view!='crop' and not self.before.get():
                out = develop.grade(out,self.settings(),min(s,1.))
        self.photo = ImageTk.PhotoImage(Image.fromarray((out>>8).astype('uint8')))
        c.delete('all')
        c.create_image(*self.transform[:2],anchor='nw',image=self.photo)
        if self.tool:
            self.overlay()

    def point(self,x,y):
        a,b,s,l,t = self.transform
        width,height = self.photo.width(),self.photo.height()
        _,_,r,d = self.viewport
        return (l+round(min(width,max(0,x-a))*(r-l)/width),
                t+round(min(height,max(0,y-b))*(d-t)/height))

    def screen_box(self):
        a,b,s,l,t = self.transform
        x,y,r,d = self.pending
        return (a+(x-l)*s,b+(y-t)*s,a+(r-l)*s,b+(d-t)*s)

    def overlay(self):
        c = self.canvas
        c.delete('box')
        if self.tool=='crop':
            self.apply_btn.config(state='normal' if self.pending else 'disabled')
        if not self.pending:
            return
        x,y,r,b = self.screen_box()
        l,t,u,v = self.pending
        self.info.set('{} × {} px'.format(u-l,v-t))
        c.create_rectangle(x,y,r,b,outline=BLUE,width=2,tags='box')
        if self.tool=='crop':
            for i in (x,(x+r)/2,r):
                for j in (y,(y+b)/2,b):
                    if i in (x,r) or j in (y,b):
                        c.create_rectangle(i-4,j-4,i+4,j+4,fill=WHITE,outline=BG,tags='box')

    def hit(self,e):
        if not self.pending or self.tool!='crop':
            return 'new'
        x,y,r,b = self.screen_box()
        if not (x-7<=e.x<=r+7 and y-7<=e.y<=b+7):
            return 'new'
        side = 'w' if abs(e.x-x)<=7 else 'e' if abs(e.x-r)<=7 else ''
        edge = 'n' if abs(e.y-y)<=7 else 's' if abs(e.y-b)<=7 else ''
        return edge+side or 'move'

    def hover(self,e):
        if self.tool=='crop' and not self.gesture:
            cursor = {'new':'cross','move':'fleur','nw':'size_nw_se','se':'size_nw_se',
                      'ne':'size_ne_sw','sw':'size_ne_sw','n':'sb_v_double_arrow',
                      's':'sb_v_double_arrow','e':'sb_h_double_arrow','w':'sb_h_double_arrow'}
            self.canvas.config(cursor=cursor[self.hit(e)])

    def inspect(self,e):
        if self.tool:
            self.press(e)
        elif not self.busy and self.image is not None and self.view in ('fit','zoom'):
            self.focus = self.point(e.x,e.y)
            self.set_view('detail')

    def press(self,e):
        if self.busy or self.image is None:
            return
        self.origin = e.x,e.y
        if self.tool:
            self.gesture = self.hit(e)
            self.initial = self.pending

    def drag(self,e):
        if self.busy or self.image is None:
            return
        if self.tool and self.gesture:
            x,y = self.point(*self.origin)
            r,b = self.point(e.x,e.y)
            action = self.gesture
            if action=='new':
                if min(abs(r-x),abs(b-y))<8:
                    self.pending = self.initial
                    self.overlay()
                    return
                self.pending = (min(x,r),min(y,b),max(x,r),max(y,b))
            else:
                l,t,u,v = self.initial
                h,w = self.image.shape[:2]
                dx,dy = r-x,b-y
                if action=='move':
                    dx,dy = max(-l,min(w-u,dx)),max(-t,min(h-v,dy))
                    self.pending = (l+dx,t+dy,u+dx,v+dy)
                else:
                    if 'w' in action: l = max(0,min(u-8,l+dx))
                    if 'e' in action: u = min(w,max(l+8,u+dx))
                    if 'n' in action: t = max(0,min(v-8,t+dy))
                    if 's' in action: v = min(h,max(t+8,v+dy))
                    self.pending = l,t,u,v
            self.overlay()
        elif not self.tool and self.view in ('detail','zoom') and self.focus:
            s = self.transform[2]
            self.focus = (self.focus[0]+round((self.origin[0]-e.x)/s),
                          self.focus[1]+round((self.origin[1]-e.y)/s))
            self.origin = e.x,e.y
            self.schedule()

    def release(self,e):
        if not self.gesture:
            return
        self.drag(e)
        self.gesture = None
        if self.tool=='zoom' and self.pending:
            x,y,r,b = self.pending
            self.focus = ((x+r)//2,(y+b)//2)
            self.zoom_scale = min(32.,self.canvas.winfo_width()/(r-x),self.canvas.winfo_height()/(b-y))
            self.end_tool()
            self.set_view('zoom')
            self.status.set('Drag to pan. Click Fit to see the whole image.')

    def cosmetic(self):
        folder = self.path.parent
        target = folder/'display.tif'
        if target.exists():
            self.add(target,True)
            return
        def run(progress):
            with TemporaryDirectory(dir=str(folder)) as tmp:
                tmp = Path(tmp)
                cosmetic.display(folder,tmp,progress)
                for name in ('display.png','display.tif'):
                    (tmp/name).rename(folder/name)
            return target
        self.start(run,True)

    def export(self):
        if self.tool:
            self.status.set('Apply or cancel the current selection before exporting.')
            return
        path = filedialog.asksaveasfilename(parent=self.win,initialdir=str(self.folder),
                    initialfile='edited_'+self.path.stem+'.tif',defaultextension='.tif',
                    filetypes=[('16-bit RGB TIFF','*.tif *.tiff')])
        if not path:
            return
        target = Path(path).resolve()
        if target in self.files or target.name.lower() in ('moon.tif','display.tif') or target.suffix.lower() not in ('.tif','.tiff'):
            messagebox.showerror('Choose a new TIFF name','Keep source images separate from exported edits.',parent=self.win)
            return
        try:
            field = self.gradient()
        except ValueError as exc:
            messagebox.showerror('Gradient correction',str(exc),parent=self.win)
            return
        rect,p,image = self.rect(),self.settings(),self.image
        def run(progress):
            develop.export(image,rect,p,target,progress,field)
            return target
        self.start(run,False)

    def start(self,fn,keep):
        self.busy = True
        self.controls()
        self.progress['value'] = 0
        self.status.set('Correcting gaps…' if keep else 'Exporting 16-bit TIFF with current settings…')
        def run():
            try:
                result = fn(lambda pct:self.queue.put(('progress',pct)))
                self.queue.put(('done',result))
            except Exception as exc:
                self.queue.put(('error',str(exc)))
        threading.Thread(target=run,daemon=True).start()
        self.win.after(80,self.poll,keep)

    def poll(self,keep):
        while not self.queue.empty():
            kind,value = self.queue.get()
            if kind=='progress':
                self.progress['value'] = value*100
                continue
            self.busy = False
            self.controls()
            if kind=='done':
                self.progress['value'] = 100
                self.add(value,keep)
                self.on_change()
                self.status.set('Cosmetic corrected copy selected.' if keep else 'Exported '+str(value))
            else:
                self.status.set('Processing stopped.')
                messagebox.showerror('Post-processing',value,parent=self.win)
            return
        self.win.after(80,self.poll,keep)

    def close(self):
        if self.busy:
            self.status.set('Please wait for the current file to finish saving.')
        else:
            if self.timer:
                self.win.after_cancel(self.timer)
            self.image = None
            self.win.destroy()


if __name__=='__main__':
    import sys
    source = Path(sys.argv[1]) if len(sys.argv)>1 else None
    app = Editor(None,source,Path(__file__).resolve().parent/'output',lambda:None)
    app.win.mainloop()
