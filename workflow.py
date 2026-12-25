"""Processing jobs used by the desktop window. No Tk calls in worker threads."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime
import shutil
import numpy as np
import cv2 as cv
import moon
import background
from cosmetic import display


def overview(small,edges):
    # Grow a provisional layout along the strongest available links.
    group = max(moon.connected(edges,len(small)),key=len)
    if len(group)<2:
        return None, []
    placed = {group[0]:np.eye(3)}
    while len(placed)<len(group):
        i,j = max((k for k in edges if (k[0] in placed)!=(k[1] in placed)),
                  key=lambda k:len(edges[k]))
        a,b = np.split(edges[i,j],2,axis=1)
        if j in placed:
            i,j,a,b = j,i,b,a
        u,v = a.mean(0),b.mean(0)
        x,y = (b-v).T
        r,s = (a-u).T
        den = max(float(np.sum(x*x+y*y)),1.)
        c = np.sum(x*r+y*s)/den
        t = np.sum(x*s-y*r)/den
        R = np.array([[c,-t],[t,c]])
        mat = np.column_stack((R,u-R@v))
        placed[j] = placed[i]@np.vstack((mat,[0,0,1]))
    h,w = small.shape[1:3]
    mats = np.array([m[:2] for m in placed.values()])
    mats[:,:,2] /= 8
    corners = np.array([[0,0],[w,0],[0,h],[w,h]])
    bounds = np.vstack([moon.project(m,corners) for m in mats])
    mats[:,:,2] -= bounds.min(0)
    dims = np.ceil(np.ptp(bounds,axis=0)).astype(int)
    factor = min(1.,960/max(dims))
    dims = tuple(np.ceil(dims*factor).astype(int))
    acc = np.zeros((dims[1],dims[0],4),np.float32)
    for k,m in zip(placed,mats):
        tile = np.dstack((small[k].astype(np.float32),np.ones((h,w),np.float32)))
        acc += cv.warpAffine(tile,m*factor,dims)
    return to_byte(acc[:,:,:3]/np.maximum(acc[:,:,3:],.01)), list(placed)


def to_byte(image):
    return np.clip(image/256,0,255).astype(np.uint8)


def prepare(paths,notify):
    files = list(paths)
    n = len(files)
    def feature(i,path):
        notify(22*i/n,'Finding landmarks   {}/{}   {}'.format(i+1,n,path.name))
    p,d,small,shape = moon.features(files,feature)
    last = set()
    def matching(i,edges):
        nonlocal last
        group = set(max(moon.connected(edges,n),key=len))
        image = None
        if group!=last and edges:
            image,indices = overview(small,edges)
            last = set(indices)
        fraction = i*(2*n-i-1)/(n*(n-1))
        notify(22+67*fraction,'Matching   {} links   ·   {} frames connected'.format(
            len(edges),len(last)),image,list(last))
    edges = moon.match(p,d,matching)
    notify(90,'Solving positions and balancing overlaps')
    draft = []
    with TemporaryDirectory() as folder:
        T,size,coeff,edges = moon.fit(files,small,shape,edges,Path(folder),draft)
        report = (Path(folder)/'registration.csv').read_bytes()
    notify(96,'Refining local alignment',to_byte(draft[0]),[paths.index(p) for p in files])
    disp = moon.refine(T,edges,shape)
    return dict(files=files,T=T,size=size,coeff=coeff,disp=disp,
                draft=draft[0],report=report)


def create(job,folder,radius,strength,cosmetic,notify,brightness=0.):
    folder = Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    name = datetime.now().strftime('Moon_%Y%m%d_%H%M%S')
    with TemporaryDirectory(dir=str(folder)) as tmp:
        out = Path(tmp)
        (out/'registration.csv').write_bytes(job['report'])
        (out/'settings.txt').write_text('Color strength {:.0%}\nBrightness strength {:.0%}\nRadius {} px\n'.format(strength,brightness,radius))
        field = background.estimate(job['draft'],radius,strength,brightness)
        n = len(job['files'])
        def progress(i,path):
            notify(86*i/n,'Stacking   {}/{}   {}'.format(i+1,n,path.name) if path else 'Writing 16-bit mosaic')
        moon.render(job['files'],job['T'],job['size'],job['coeff'],job['disp'],out,progress,field)
        if cosmetic:
            notify(95,'Making separate display copy')
            display(out)
        notify(99,'Saving results')
        result = folder/name
        for filename in ('preview.png','coverage.png'):
            moon.read_png(out/filename)
        result.mkdir()
        for path in out.iterdir():
            shutil.move(str(path),str(result/path.name))
    return result

