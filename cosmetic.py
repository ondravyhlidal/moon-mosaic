"""Make a separate cosmetic TIFF from the measured mosaic and coverage map."""
from pathlib import Path
import cv2 as cv
import numpy as np
import tifffile


def display(out, destination=None, progress=None):
    destination = destination or out
    src = tifffile.memmap(str(out/'moon.tif'),mode='r')
    from moon import read_png, write_png
    valid = read_png(out/'coverage.png')>0
    h,w = valid.shape
    if src.shape[:2] != valid.shape:
        raise ValueError("Coverage dimensions do not match the mosaic.")
    dst = tifffile.memmap(str(destination/'display.tif'),shape=src.shape,dtype=src.dtype,photometric='rgb')
    dst[:] = src
    # Interpolate only vertical runs bracketed by observed pixels.
    # Average nearby rows to reduce the strong noise on sensor borders.
    filled = 0
    for x in range(w):
        if progress and x%256==0:
            progress(x/w)
        borders = np.flatnonzero(valid[1:,x]!=valid[:-1,x])+1
        for start,end in zip(borders,borders[1:]):
            if valid[start,x] or end-start>40 or start<50 or end+50>h:
                continue
            if not (valid[start-28:start,x].all() and valid[end:end+28,x].all()):
                continue
            # Fade a local color adjustment into the two exposed edges.
            lo,hi = max(0,x-45),min(w,x+46)
            above = src[start-50:start-12,lo:hi].mean((0,1))
            below = src[end+12:end+50,lo:hi].mean((0,1))
            if min(above.min(),below.min())>4000:
                ratio = np.clip(np.sqrt(below/above),.85,1.17)
                for edge,direction in [(start-1,-1),(end,1)]:
                    rows = edge+direction*np.arange(320)
                    rows = rows[(rows>=0)&(rows<h)]
                    fade = np.exp(-(np.arange(len(rows))/165.)**2)[:,None]
                    column = src[rows,x].astype(np.float32)
                    stripe = src[rows,max(0,x-3):x+4].astype(np.float32)
                    smooth = cv.GaussianBlur(stripe,(7,7),1.6)[:,min(x,3)]
                    column += (smooth-column)*np.exp(-(np.arange(len(rows))/55.)**2)[:,None]
                    dst[rows,x] = np.clip(column*ratio**(-direction*fade),0,65535)
            top = dst[start-26:start-14,x].mean(0)
            bottom = dst[end+14:end+26,x].mean(0)
            y = np.arange(start-20,end+20)[:,None]
            t = (y-start+20)/(end-start+40)
            bridge = (1-t)*top+t*bottom
            alpha = np.clip(np.minimum(y-start+20,end+19-y)/15,0,1)
            region = dst[start-20:end+20,x]
            region[:] = region*(1-alpha)+bridge*alpha
            filled += end-start
    dst.flush()
    thumb = cv.resize(dst,(w//6,h//6),interpolation=cv.INTER_AREA)
    write_png(destination/'display.png',(thumb[:,:,::-1]>>8).astype(np.uint8))
    del dst
    print('Interpolated missing pixels in display copy',filled)


if __name__ == '__main__':
    display(Path('output'))

