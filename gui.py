"""Moon Mosaic desktop application."""
import os
import queue
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
import moon
import workflow
import background
import cv2 as cv
import numpy as np

BASE = Path(__file__).resolve().parent
from theme import BG, PANEL, LINE, WHITE, MUTED, BLUE, label, button
import drops


class Cancelled(Exception):
    pass


class Window:
    def __init__(self,root):
        self.root = root
        root.title('Moon Mosaic')
        root.configure(bg=BG)
        root.geometry('{}x{}'.format(min(root.winfo_screenwidth()-60,1370),
                                     min(root.winfo_screenheight()-90,900)))
        root.minsize(940,620)
        self.paths,self.images,self.icons = [],{},{}
        self.busy = False
        self.job = self.result = self.photo = self.picture = None
        self.zoom,self.pan = 1.,[0,0]
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.timer = None
        self.folder = BASE/'output'
        self.mode = tk.StringVar(value='Frame')
        self.strength = tk.IntVar(value=60)
        self.brightness = tk.IntVar(value=25)
        self.radius = tk.IntVar(value=640)
        self.cosmetic = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value='Add TIFF images or select a folder to begin.')
        self.count = tk.StringVar()
        self.details = tk.StringVar()
        self.actions = []
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('Treeview',background=PANEL,fieldbackground=PANEL,
                        foreground=WHITE,rowheight=58,borderwidth=0,font=('Segoe UI',9))
        style.map('Treeview',background=[('selected','#285365')],foreground=[('selected',WHITE)])
        style.configure('Horizontal.TProgressbar',background=BLUE,troughcolor=LINE,borderwidth=0)
        head = tk.Frame(root,bg=BG)
        head.pack(fill='x',padx=18,pady=12)
        label(head,'Moon Mosaic',WHITE,17,True).pack(side='left')
        self.edit_btn = button(head,'3   Post-process',self.edit)
        self.edit_btn.pack(side='right',padx=(10,0))
        self.create_btn = button(head,'2   Create Mosaic',self.create,True)
        self.create_btn.pack(side='right')
        self.reg_btn = button(head,'1   Register',self.register,True)
        self.reg_btn.pack(side='right',padx=10)
        self.cancel = button(head,'Cancel',self.cancel_job)
        self.cancel.pack(side='right')
        foot = tk.Frame(root,bg=PANEL)
        foot.pack(side='bottom',fill='x')
        self.open_btn = button(foot,'Open results',self.open_results)
        self.open_btn.pack(side='right',padx=10,pady=8)
        self.progress = ttk.Progressbar(foot,length=155)
        self.progress.pack(side='left',padx=16)
        label(foot,'',textvariable=self.status,anchor='w').pack(side='left',fill='x',expand=True)
        side = tk.Frame(root,bg=PANEL,width=335)
        side.pack(side='left',fill='y',padx=(14,0),pady=(0,12))
        side.pack_propagate(False)
        bar = tk.Frame(side,bg=PANEL)
        bar.pack(fill='x',padx=10,pady=10)
        for text,fn in [('+ Images',self.pick),('+ Folder',self.pick_folder),('Remove',self.remove)]:
            b = button(bar,text,fn)
            b.pack(side='left',padx=3)
            self.actions.append(b)
        label(side,'',BLUE,10,True,textvariable=self.count).pack(anchor='w',padx=14)
        label(side,'Drop TIFFs or folders here',MUTED,9).pack(anchor='w',padx=14)
        box = tk.Frame(side,bg=PANEL)
        box.pack(side='bottom',fill='x',padx=14,pady=10)
        label(box,'Background extraction',WHITE,11,True).pack(anchor='w')
        label(box,'Gradient removal · 0% disables each control',MUTED,9).pack(anchor='w')
        self.sliders = []
        for title,var,lo,hi,step,suffix in [('Color',self.strength,0,100,5,'%'),
                                             ('Brightness',self.brightness,0,100,5,'%'),
                                             ('Radius',self.radius,128,2048,64,' px')]:
            row = tk.Frame(box,bg=PANEL)
            row.pack(fill='x',pady=3)
            label(row,title,width=10,anchor='w').pack(side='left')
            value = label(row,'',BLUE,9,width=8,anchor='e')
            value.pack(side='right')
            def changed(*args,v=var,l=value,s=suffix):
                l.config(text=str(v.get())+s)
                self.schedule()
            changed()
            var.trace_add('write',changed)
            scale = tk.Scale(row,variable=var,from_=lo,to=hi,resolution=step,orient='horizontal',
                             showvalue=False,bg=PANEL,troughcolor=LINE,highlightthickness=0,
                             activebackground=BLUE,bd=0,width=12,sliderlength=16)
            scale.pack(side='left',fill='x',expand=True)
            self.sliders.append(scale)
        self.check = tk.Checkbutton(box,text='Also save gap-filled display copy',variable=self.cosmetic,
                                    bg=PANEL,fg=WHITE,selectcolor=LINE,activebackground=PANEL,
                                    activeforeground=BLUE,font=('Segoe UI',9))
        self.check.pack(anchor='w',pady=4)
        self.dest = button(box,'Output folder…',self.choose_output)
        self.dest.pack(anchor='w')
        self.location = label(box,str(self.folder),MUTED,9,wraplength=302,justify='left')
        self.location.pack(anchor='w')
        listing = tk.Frame(side,bg=PANEL)
        listing.pack(fill='both',expand=True,pady=6)
        scroll = ttk.Scrollbar(listing)
        scroll.pack(side='right',fill='y')
        self.tree = ttk.Treeview(listing,show='tree',yscrollcommand=scroll.set)
        self.tree.column('#0',width=300,minwidth=100)
        self.tree.pack(fill='both',expand=True)
        scroll.config(command=self.tree.yview)
        self.tree.tag_configure('used',foreground=BLUE)
        self.tree.tag_configure('rejected',foreground='#ffab91')
        self.tree.bind('<<TreeviewSelect>>',self.selection)
        self.tree.bind('<Delete>',lambda event:self.remove())
        body = tk.Frame(root,bg=BG)
        body.pack(fill='both',expand=True,padx=14,pady=(0,12))
        toolbar = tk.Frame(body,bg=BG)
        toolbar.pack(fill='x',pady=(0,8))
        self.views = ttk.Combobox(toolbar,textvariable=self.mode,state='readonly',width=20)
        self.views.pack(side='left')
        self.views.bind('<<ComboboxSelected>>',lambda e:self.refresh(True))
        for title,fn in [('Fit',self.reset),('+',lambda:self.magnify(1.3)),('−',lambda:self.magnify(.77))]:
            button(toolbar,title,fn).pack(side='right',padx=2)
        label(toolbar,'Scroll to zoom · Drag to pan',MUTED,9).pack(side='right',padx=8)
        label(body,'',MUTED,9,textvariable=self.details,anchor='w').pack(side='bottom',fill='x',pady=5)
        self.canvas = tk.Canvas(body,bg='#07090d',highlightthickness=0)
        self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<MouseWheel>',lambda e:self.magnify(1.2 if e.delta>0 else 1/1.2))
        self.canvas.bind('<ButtonPress-1>',lambda e:setattr(self,'origin',(e.x,e.y)))
        self.canvas.bind('<B1-Motion>',self.drag)
        if drops.install(root,self.tree,self.events):
            self.status.set('Drop TIFF files or folders onto the image list, or click + Images.')
        self.controls()
        root.after(60,self.poll)
        root.protocol('WM_DELETE_WINDOW',self.close)

    def controls(self):
        for widget in self.actions+self.sliders+[self.dest,self.check,self.edit_btn]:
            widget.config(state='disabled' if self.busy else 'normal')
        for widget,enabled in [(self.reg_btn,len(self.paths)>=2 and not self.busy),
                               (self.create_btn,self.job is not None and not self.busy),
                               (self.cancel,self.busy),(self.open_btn,self.result is not None)]:
            widget.config(state='normal' if enabled else 'disabled')
        modes = ['Frame']
        if self.job:
            modes += ['Balanced','Corrected','Color field','Brightness field']
        if self.result:
            modes.append('Saved mosaic')
            if (self.result/'display.tif').exists():
                modes.append('Cosmetic corrected')
        self.views.config(values=modes,state='disabled' if self.busy else 'readonly')
        self.count.set('{} frames'.format(len(self.paths)) if not self.job else
                       '{} used   ·   {} rejected'.format(len(self.job['files']),len(self.paths)-len(self.job['files'])))

    def pick(self):
        self.add(filedialog.askopenfilenames(initialdir=BASE/'images',filetypes=[('TIFF images','*.tif *.tiff')]))

    def pick_folder(self):
        folder = filedialog.askdirectory(initialdir=BASE/'images')
        if folder:
            self.drop([folder])

    def drop(self,paths):
        if self.busy:
            self.status.set('Finish or cancel the current task before adding frames.')
            return
        try:
            self.add(drops.expand(paths))
        except OSError as exc:
            messagebox.showerror('Cannot add files',str(exc))

    def edit(self):
        from editor import Editor
        source = self.result/('display.tif' if self.mode.get()=='Cosmetic corrected' else 'moon.tif') if self.result else None
        if getattr(self,'editor',None) and self.editor.win.winfo_exists():
            self.editor.win.lift()
            if source and source!=self.editor.path:
                self.editor.add(source,self.editor.path is not None and source.parent==self.editor.folder and
                                self.editor.path.name in ('moon.tif','display.tif'))
            return
        self.editor = Editor(self.root,source,self.folder,self.controls)

    def choose_output(self):
        folder = filedialog.askdirectory(initialdir=self.folder)
        if folder:
            self.folder = Path(folder)
            self.location.config(text=folder)

    def open_results(self):
        os.startfile(str(self.result))

    def invalidate(self):
        self.job = self.result = None
        self.mode.set('Frame')
        self.refresh(True)
        for item in self.tree.get_children():
            self.tree.item(item,tags=())
        self.progress['value'] = 0

    def add(self,paths):
        new = [p for p in dict.fromkeys(Path(x).resolve() for x in paths) if p not in self.paths]
        if not new:
            self.status.set('No new TIFF files found. Duplicates are skipped.')
            return
        self.invalidate()
        def load():
            for i,path in enumerate(new):
                self.notify(100*i/len(new),'Loading '+path.name)
                img = moon.read(path)
                w = min(1152,img.shape[1])
                h = round(img.shape[0]*w/img.shape[1])
                small = cv.resize(img,(w,h),interpolation=cv.INTER_AREA)
                self.events.put(('thumbnail',path,(small>>8).astype(np.uint8)))
        self.start('load',load)

    def insert(self,path,img):
        self.paths.append(path)
        self.images[path] = img
        thumb = Image.fromarray(img[:,:,::-1])
        thumb.thumbnail((74,46))
        self.icons[path] = ImageTk.PhotoImage(thumb)
        name = path.name.replace('Snapshot at ','').replace(' of Moon_','  ·  ')
        self.tree.insert('','end',iid=str(path),text='  '+name,image=self.icons[path])
        self.count.set('{} frames'.format(len(self.paths)))
        if len(self.paths)==1:
            self.tree.selection_set(str(path))
            self.show(img,path.name,True)

    def remove(self):
        if self.busy or not self.tree.selection():
            return
        self.invalidate()
        for item in self.tree.selection():
            path = Path(item)
            self.tree.delete(item)
            self.paths.remove(path)
            del self.icons[path],self.images[path]
        if self.paths:
            self.tree.selection_set(str(self.paths[0]))
        else:
            self.picture = None
            self.details.set('')
            self.draw()
        self.status.set('Selection changed. Register again to update the mosaic.')
        self.controls()

    def selection(self,event):
        if not self.busy and self.tree.selection():
            self.mode.set('Frame')
            self.refresh(True)

    def schedule(self):
        if self.job and not self.busy:
            if self.timer:
                self.root.after_cancel(self.timer)
            if self.mode.get() not in ('Color field','Brightness field'):
                self.mode.set('Corrected')
            self.timer = self.root.after(140,self.refresh)

    def refresh(self,reset=False):
        self.timer = None
        mode = self.mode.get()
        if mode=='Frame':
            if self.tree.selection():
                path = Path(self.tree.selection()[0])
                self.show(self.images[path],path.name,reset)
            return
        if not self.job:
            return
        if mode in ('Saved mosaic','Cosmetic corrected'):
            name = 'display' if mode=='Cosmetic corrected' else 'moon'
            preview = 'display.png' if name=='display' else 'preview.png'
            self.show(moon.read_png(self.result/preview),str(self.result/(name+'.tif')),reset)
            return
        image = self.job['draft']
        caption = 'Registration preview   ·   {} × {} px at export'.format(*self.job['size'])
        if mode!='Balanced':
            field = background.estimate(image,self.radius.get(),self.strength.get()/100.,
                                        self.brightness.get()/100.)
            if mode=='Brightness field':
                gain = np.zeros(image.shape[:2],np.float32) if field is None else field[:,:,3]
                view = np.clip(128+gain*260,0,255).astype(np.uint8)
                view[image.mean(2)<3500] = 0
                self.show(cv.cvtColor(view,cv.COLOR_GRAY2BGR),
                          'Brightness correction · lighter areas gain light, darker areas lose light. Gray is unchanged.',reset)
                return
            if mode=='Color field':
                neutral = np.zeros_like(image) if field is None else -field[:,:,:3]
                view = np.clip(128+neutral*1100,0,255).astype(np.uint8)
                view[image.mean(2)<3500] = 0
                self.show(view,'Estimated color cast, amplified for inspection. Gray indicates no correction.',reset)
                return
            image = background.correct(image,field,scale=8)
        self.show(workflow.to_byte(image),caption,reset)

    def show(self,bgr,caption,reset=False):
        self.picture = Image.fromarray(bgr[:,:,::-1])
        self.details.set(caption)
        if reset:
            self.reset()
        else:
            self.draw()

    def reset(self):
        self.zoom,self.pan = 1.,[0,0]
        self.draw()

    def magnify(self,factor):
        self.zoom = min(8,max(1,self.zoom*factor))
        if self.zoom==1:
            self.pan = [0,0]
        self.draw()

    def drag(self,event):
        self.pan[0] += event.x-self.origin[0]
        self.pan[1] += event.y-self.origin[1]
        self.origin = event.x,event.y
        self.draw()

    def draw(self):
        c = self.canvas
        w,h = c.winfo_width(),c.winfo_height()
        c.delete('all')
        if self.picture is None:
            c.create_text(w/2,h/2,text='Add lunar frames to preview them here',fill=MUTED,font=('Segoe UI',14))
            return
        iw,ih = self.picture.size
        s = min(w/iw,h/ih)*self.zoom
        x,y = self.pan
        x = np.clip(x,-max(0,(iw*s-w)/2),max(0,(iw*s-w)/2))
        y = np.clip(y,-max(0,(ih*s-h)/2),max(0,(ih*s-h)/2))
        self.pan = [x,y]
        dw,dh = max(1,min(w,int(iw*s))),max(1,min(h,int(ih*s)))
        left = max(0,(iw-dw/s)/2-x/s)
        top = max(0,(ih-dh/s)/2-y/s)
        box = (left,top,min(iw,left+dw/s),min(ih,top+dh/s))
        self.photo = ImageTk.PhotoImage(self.picture.resize((dw,dh),Image.BILINEAR,box))
        c.create_image(w//2,h//2,image=self.photo)

    def notify(self,p,text,image=None,indices=None):
        if self.stop.is_set():
            raise Cancelled()
        self.events.put(('progress',p,text,image,indices))

    def start(self,kind,fn):
        self.busy = True
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.stop.clear()
        self.controls()
        self.progress['value'] = 0
        self.status.set('Starting…')
        def run():
            try:
                result = fn()
                self.events.put(('done',kind,result))
            except Cancelled:
                self.events.put(('cancel',))
            except Exception as exc:
                self.events.put(('error',str(exc),traceback.format_exc()))
        threading.Thread(target=run,daemon=True).start()

    def cancel_job(self):
        self.stop.set()
        self.cancel.config(state='disabled')
        self.status.set('Stopping after the current processing step…')

    def close(self):
        if self.busy:
            self.cancel_job()
            self.root.after(200,self.close)
        else:
            self.root.destroy()

    def register(self):
        self.invalidate()
        self.reset()
        paths = self.paths.copy()
        self.start('register',lambda:workflow.prepare(paths,self.notify))

    def create(self):
        args = (self.job,self.folder,self.radius.get(),self.strength.get()/100.,
                self.cosmetic.get(),self.notify,self.brightness.get()/100.)
        self.start('create',lambda:workflow.create(*args))

    def poll(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind=='drop':
                    self.drop(event[1])
                elif kind=='thumbnail':
                    self.insert(*event[1:])
                elif kind=='progress':
                    _,percent,text,image,indices = event
                    self.progress['value'] = percent
                    if not self.stop.is_set():
                        self.status.set(text)
                    if image is not None:
                        self.show(image,'Live registration   ·   provisional alignment',True)
                        for i,p in enumerate(self.paths):
                            self.tree.item(str(p),tags=('used',) if i in indices else ())
                else:
                    self.busy = False
                    if kind=='cancel':
                        self.status.set('Cancelled.')
                    elif kind=='error':
                        self.status.set('Processing stopped.')
                        print(event[2])
                        messagebox.showerror('Moon Mosaic',event[1])
                    else:
                        self.progress['value'] = 100
                        _,task,result = event
                        if task=='load':
                            self.status.set('Select a frame to inspect it, then click Register.')
                        elif task=='register':
                            self.job = result
                            for p in self.paths:
                                self.tree.item(str(p),tags=('used' if p in result['files'] else 'rejected',))
                            self.mode.set('Corrected')
                            self.refresh(True)
                            self.status.set('Registered. Rejected frames appear in orange. Adjust color before export.')
                        else:
                            self.result = result
                            self.mode.set('Saved mosaic')
                            self.refresh(True)
                            self.status.set('Mosaic saved in '+result.name)
                    self.controls()
        except queue.Empty:
            pass
        finally:
            self.root.after(60,self.poll)


if __name__=='__main__':
    root = tk.Tk()
    Window(root)
    root.mainloop()
