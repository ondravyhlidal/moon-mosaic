"""16-bit RGB lunar editing. Rectangles are left, top, right, bottom (exclusive)."""
from pathlib import Path
from tempfile import TemporaryDirectory
import cv2 as cv
import numpy as np
import tifffile
import background


def load(path):
    try:
        im = tifffile.memmap(str(path),mode='r')
    except (ValueError,TypeError):
        from moon import read
        im = read(path)[:,:,::-1]
    if im.ndim!=3 or im.shape[2]!=3 or im.dtype!=np.uint16:
        raise ValueError('Choose a 16-bit RGB TIFF.')
    return im


def bounds(image,shape):
    """Measure the largest illuminated region and ignore isolated border noise."""
    lum = cv.cvtColor(image,cv.COLOR_RGB2GRAY)
    lum = cv.GaussianBlur(lum,(0,0),1.6)
    high = np.percentile(lum,99.5)
    if high<100:
        return None
    mask = (lum>max(200,high*.105)).astype('uint8')
    mask = cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((9,9),np.uint8))
    _,_,stats,_ = cv.connectedComponentsWithStats(mask)
    if len(stats)<2:
        return None
    largest = stats[1:,4].max()
    # Include large pieces separated by narrow gaps between panels.
    parts = stats[1:][stats[1:,4]>=largest*.04]
    x,y = parts[:,:2].min(0)
    r,b = (parts[:,:2]+parts[:,2:4]).max(0)
    h,w = shape[:2]
    return (
        round(x*w/image.shape[1]),round(y*h/image.shape[0]),
        round(r*w/image.shape[1]),round(b*h/image.shape[0]))


def frame(box,mode,margin):
    x,y,r,b = box
    w,h = r-x,b-y
    if mode=='Square':
        w = h = max(w,h)
    pad = round(max(w,h)*margin/100)
    w,h = w+2*pad,h+2*pad
    left,top = (x+r-w)//2,(y+b-h)//2
    return left,top,left+w,top+h


def grade(src,p,scale=1.):
    """Richardson-Lucy restoration on luminance, followed by tone and color."""
    if not any(p[k] for k in p if k!='Radius'):
        if src.dtype==np.uint16:
            return src.copy()
        return np.clip(src+.5,0,65535).astype(np.uint16)
    rgb = src.astype(np.float32)/65535.
    rgb *= np.float32([2**(p['Warmth']/200+p['Tint']/400),
                       2**(-p['Tint']/300),2**(-p['Warmth']/200+p['Tint']/400)])
    lum = cv.cvtColor(rgb,cv.COLOR_RGB2GRAY)
    val = lum.copy()
    sigma = p['Radius']*scale
    if p['Iterations'] and sigma>=.3:
        k = 2*int(np.ceil(3*sigma))+1
        def blur(a):
            return cv.GaussianBlur(a,(k,k),sigma)
        for _ in range(int(p['Iterations'])):
            val *= blur((lum+.0001)/(blur(val)+.0001))
        val = np.clip(val,lum*.45,lum*1.8)
    if p['Clarity']:
        val += .012*p['Clarity']*(val-cv.GaussianBlur(val,(0,0),max(.4,12*scale)))
    val = np.maximum(0,val)*2**p['Exposure']
    t = np.minimum(val,1)
    val *= np.exp2((p['Shadows']*(1-t)**3+p['Highlights']*t*t)/100.)
    val += .009*p['Contrast']*(t-.5)*4*t*(1-t)
    val = np.maximum(0,val)
    rgb *= (val/np.maximum(lum,1e-8))[:,:,None]
    rgb = val[:,:,None]+(rgb-val[:,:,None])*(1+p['Saturation']/100)
    return np.clip(rgb*65535+.5,0,65535).astype(np.uint16)


def extract(image,rect):
    x,y,r,b = rect
    h,w = image.shape[:2]
    tile = np.zeros((b-y,r-x,3),np.uint16)
    l,t = max(0,x),max(0,y)
    if l<min(w,r) and t<min(h,b):
        tile[t-y:min(h,b)-y,l-x:min(w,r)-x] = image[t:b,l:r]
    return tile


def gradient_field(image,color,brightness,radius):
    if not color and not brightness:
        return None
    h,w = image.shape[:2]
    draft = cv.resize(image,((w+7)//8,(h+7)//8),interpolation=cv.INTER_AREA)
    return background.estimate(draft[:,:,::-1].astype(np.float32),radius,color/100.,brightness/100.)


def corrected_rgb(src,field,x=0,y=0,preview=False):
    if field is None:
        return src
    if preview:
        field = cv.resize(field,src.shape[1::-1],interpolation=cv.INTER_LINEAR)
    bgr = background.correct(src[:,:,::-1].astype(np.float32),field,y=y,x=x,scale=8 if preview else 1)
    return bgr[:,:,::-1]


def process(image,rect,p,field=None):
    x,y,r,b = rect
    # Each iteration has two finite convolutions. Keep their support off tile edges.
    halo = int(2*np.ceil(3*p['Radius'])*p['Iterations'])+(52 if p['Clarity'] else 0)
    h,w = image.shape[:2]
    result = np.zeros((b-y,r-x,3),np.uint16)
    l,t,u,v = max(0,x),max(0,y),min(w,r),min(h,b)
    if l<u and t<v:
        a,c = max(0,l-halo),max(0,t-halo)
        buf = grade(corrected_rgb(image[c:v+halo,a:u+halo],field,a,c),p)
        result[t-y:v-y,l-x:u-x] = buf[t-c:v-c,l-a:u-a]
    return result


def export(image,rect,p,path,notify,field=None):
    x,y,r,b = rect
    path = Path(path)
    with TemporaryDirectory(dir=str(path.parent)) as tmp:
        target = Path(tmp)/'edited.tif'
        dest = tifffile.memmap(str(target),shape=(b-y,r-x,3),dtype=np.uint16,photometric='rgb')
        try:
            for j in range(y,b,768):
                for i in range(x,r,1536):
                    notify(((j-y)+(i-x)/(r-x)*min(768,b-j))/(b-y))
                    tile = process(image,(i,j,min(i+1536,r),min(j+768,b)),p,field)
                    dest[j-y:j-y+tile.shape[0],i-x:i-x+tile.shape[1]] = tile
            dest.flush()
        finally:
            del dest
        notify(1.)
        target.replace(path)

