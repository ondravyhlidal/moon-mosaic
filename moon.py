"""Register, balance and stack overlapping lunar TIFFs."""
from pathlib import Path
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
import argparse
import csv
import cv2 as cv
import numpy as np
import tifffile
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import lsqr

cv.setNumThreads(6)


def write_png(path,image):
    ok,encoded = cv.imencode('.png',image)
    if not ok:
        raise IOError('Cannot encode '+str(path))
    encoded.tofile(str(path))


def read_png(path):
    image = cv.imdecode(np.fromfile(str(path),np.uint8),cv.IMREAD_UNCHANGED)
    if image is None:
        raise IOError('Cannot read '+str(path))
    return image


def read(path):
    if all(ord(c)<128 for c in str(path)):
        im = cv.imread(str(path), cv.IMREAD_UNCHANGED)
    else:
        im = cv.imdecode(np.fromfile(str(path),np.uint8),cv.IMREAD_UNCHANGED)
    if im is None or im.ndim != 3 or im.shape[2] != 3 or im.dtype != np.uint16:
        raise ValueError('Expected 16-bit RGB TIFF: ' + str(path))
    return im


def features(files, progress=None):
    sift = cv.SIFT_create(nfeatures=3200, contrastThreshold=.015)
    clahe = cv.createCLAHE(3, (20, 12))
    points, descriptors, small = [], [], []
    for path in files:
        if progress:
            progress(len(points), path)
        im = read(path)
        h, w = im.shape[:2]
        if small and (h,w) != shape:
            raise ValueError('Frame dimensions differ: ' + str(path))
        shape = h,w
        small.append(cv.resize(im,(w//8,h//8),interpolation=cv.INTER_AREA))
        gray = cv.cvtColor(cv.pyrDown(im), cv.COLOR_BGR2GRAY)
        gray = clahe.apply((gray >> 8).astype(np.uint8))
        mask = np.zeros_like(gray)
        mask[35:-35,35:-35] = 255
        kp, d = sift.detectAndCompute(gray, mask)
        if d is None or len(d)<10:
            raise ValueError('Too little detail: ' + str(path))
        points.append(np.float32([k.pt for k in kp])*2)
        descriptors.append(np.sqrt(d / (d.sum(1,keepdims=True)+1e-8)))
    return points, descriptors, np.array(small), shape


def match(points, descriptors, progress=None):
    edges = {}
    for i,d in enumerate(descriptors):
        matcher = cv.FlannBasedMatcher(dict(algorithm=1, trees=4),dict(checks=48))
        matcher.add([d])
        matcher.train()
        for j in range(i+1,len(points)):
            pairs = [(m.trainIdx,m.queryIdx) for m,n in matcher.knnMatch(descriptors[j],k=2)
                     if m.distance < .78*n.distance]
            if len(pairs)<7:
                continue
            a,b = np.array(pairs).T
            x,y = points[i][a],points[j][b]
            M,ok = cv.estimateAffinePartial2D(x,y,method=cv.RANSAC,ransacReprojThreshold=5)
            if M is None or ok.sum()<7 or abs(np.linalg.norm(M[0,:2])-1)>.025:
                continue
            p = np.column_stack((x,y))[ok.ravel()>0]
            if np.linalg.norm(np.ptp(p[:,:2],axis=0))>210:
                edges[i,j] = p
        if progress:
            progress(i+1, edges)
        print('Matched',i,'links',len(edges),flush=True)
    return edges


def connected(edges, n):
    groups = []
    left = set(range(n))
    while left:
        group = {min(left)}
        while True:
            expanded = group.union(*(k for k in edges if group.intersection(k)))
            if expanded == group:
                break
            group = expanded
        left -= group
        groups.append(sorted(group))
    return groups


def register(edges, n, shape):
    groups = connected(edges,n)
    print('Connected groups',groups)
    if len(groups)>1 or not edges:
        raise ValueError('Insufficient overlap. Separate groups by row number: '+str([[i+1 for i in g] for g in groups]))

    center = np.array(shape[::-1])/2
    rows,cols,data = [],[],[]
    weights = []
    for (i,j),p in edges.items():
        a = np.arange(len(p))*2+len(weights)*2
        for frame,xy,sign in [(i,p[:,:2],1),(j,p[:,2:],-1)]:
            x,y = ((xy-center)/1000).T
            one = np.ones_like(x)
            for offset,axis,v in [(0,0,x),(0,1,y),(1,0,-y),(1,1,x),(2,0,one),(3,1,one)]:
                rows.append(a+axis)
                cols.append(np.full_like(a,4*frame+offset))
                data.append(sign*v)
        weights.extend([min(1,(80/len(p))**.5)]*len(p))
    A = coo_matrix((np.concatenate(data),(np.concatenate(rows),np.concatenate(cols))),
                   shape=(2*len(weights),4*n)).tocsr()
    ref = n//2
    keep = np.arange(4*n)//4 != ref
    B = A[:,keep]
    b = -A[:,4*ref].toarray().ravel()*1000
    base = np.repeat(weights,2)
    wt = base
    for _ in range(4):
        sol = lsqr(B.multiply(wt[:,None]),b*wt,atol=1e-10,btol=1e-10,iter_lim=1000)[0]
        residual = np.linalg.norm((B@sol-b).reshape(-1,2),axis=1)
        wt = base*np.repeat(np.minimum(1,3/(residual+.001))**.5,2)
    print('Landmark errors in pixels',np.percentile(residual,[50,90,99]))
    params = np.zeros(4*n)
    params[4*ref] = 1000
    params[keep] = sol
    transforms = []
    for a,b,x,y in params.reshape(-1,4):
        R = np.array([[a,-b],[b,a]])/1000
        transforms.append(np.column_stack((R,[x,y]-R@center)))
    T = np.array(transforms)
    corners = np.float64([[0,0],[0,1],[1,0],[1,1]])*center*2
    bounds = np.array([corners@m[:,:2].T+m[:,2] for m in T])
    origin = np.floor(bounds.min((0,1)))
    T[:,:,2] -= origin
    size = np.ceil(bounds.max((0,1))-origin).astype(int)
    return T,tuple(size)


def basis(points,shape):
    x,y = (points/(np.array(shape[::-1])/2)-1).T
    return np.column_stack((np.ones_like(x),x,y,x*y,x*x-1/3,y*y-1/3))


def balance(small,T,shape):
    # Compare smoothed samples in sensor coordinates to preserve lunar shading.
    n = len(T)
    smooth = [cv.GaussianBlur(im.astype(np.float32),(0,0),1.4) for im in small]
    h,w = shape
    grid = np.mgrid[80:h-80:64,80:w-80:64][::-1].reshape(2,-1).T
    blocks = []
    def sample(i,xy):
        return cv.remap(smooth[i],((xy-3.5)/8).astype(np.float32)[:,None,:],
                        None,cv.INTER_LINEAR)[:,0]
    for i,m in enumerate(T):
        world = grid@m[:,:2].T+m[:,2]
        first = sample(i,grid)
        for j in range(i):
            inv = cv.invertAffineTransform(T[j])
            xy = world@inv[:,:2].T+inv[:,2]
            k = ((xy>70)&(xy<[w-70,h-70])).all(1)
            if k.sum()<12:
                continue
            a,b = first[k],sample(j,xy[k])
            valid = (np.minimum(a,b).min(1)>3500)&(np.maximum(a,b).max(1)<61000)
            if valid.sum()<12:
                continue
            X = np.column_stack((basis(grid[k][valid],shape),-basis(xy[k][valid],shape)))
            idx = np.r_[6*i:6*i+6,6*j:6*j+6]
            blocks.append((idx,X,np.log(b[valid]/a[valid])))
    if not blocks:
        raise ValueError('No illuminated overlaps for color matching')
    coeff = np.zeros((6*n,3))
    for iteration in range(5):
        lhs = np.diag(np.tile([12.,95,95,140,140,140],n))
        rhs = np.zeros_like(coeff)
        errors = []
        for idx,X,target in blocks:
            err = np.abs(X@coeff[idx]-target).mean(1)
            errors.append(err)
            weight = np.minimum(1,.035/(err+1e-6)) if iteration else np.ones(len(err))
            WX = X.T*weight
            lhs[np.ix_(idx,idx)] += WX@X
            rhs[idx] += WX@target
        coeff = np.linalg.solve(lhs,rhs)
        if iteration in (0,4):
            print('Median overlap log difference',np.median(np.concatenate(errors)))
    coeff = coeff.reshape(n,6,3)
    coeff[:,0] -= np.median(coeff[:,0],axis=0)
    return coeff


def maps(shape,coeff,scale):
    h,w = shape
    y,x = np.mgrid[0:h:100j,0:w:160j].astype(np.float32)
    pos = np.column_stack((x.ravel(),y.ravel()))
    gain = np.exp(np.clip(basis(pos,shape)@coeff,-1,1)).reshape(*x.shape,3)
    dist = np.minimum(np.minimum(x,w-x),np.minimum(y,h-y))
    t = np.clip((dist+10)/530,0,1)
    weight = t*t*(3-2*t)
    size = (w//scale,h//scale)
    return (cv.resize(gain.astype(np.float32),size,interpolation=cv.INTER_CUBIC),
            cv.resize(weight,size))


def preview(small,T,size,coeff,shape,out):
    dims = tuple(np.ceil(np.array(size)/8).astype(int))
    acc = np.zeros((dims[1],dims[0],4),np.float32)
    for im,m,c in zip(small,T,coeff):
        gain,wt = maps(shape,c,8)
        m = m.copy()
        m[:,2] /= 8
        tile = np.dstack((im*gain*wt[:,:,None],wt))
        acc += cv.warpAffine(tile,m,dims)
    rgb = acc[:,:,:3]/np.maximum(acc[:,:,3:],.0001)
    if out is not None:
        write_png(out/'preview.png',np.clip(rgb/256,0,255).astype(np.uint8))
    return rgb




def project(m,xy):
    return xy@m[:,:2].T+m[:,2]


def fit(files,small,shape,edges,out, draft=None):
    # A double exposure can match two incompatible groups of landmarks.
    rejected = []
    while True:
        T,size = register(edges,len(files),shape)
        errors = [[] for _ in files]
        for (i,j),p in edges.items():
            r = project(T[i],p[:,:2])-project(T[j],p[:,2:])
            for k in (i,j):
                errors[k].append(np.median(np.linalg.norm(r,axis=1)))
        scores = np.array([np.median(v) for v in errors])
        bad = scores.argmax()
        if scores[bad]<16:
            break
        if len(errors[bad])<3 or len(rejected)>=3:
            raise ValueError('Unreliable registration: '+str(files[bad]))
        print('Rejected',files[bad],scores[bad])
        rejected.append(files.pop(bad))
        small = np.delete(small,bad,axis=0)
        edges = {(i-int(i>bad),j-int(j>bad)):p for (i,j),p in edges.items()
                 if bad not in (i,j)}
    if np.max(np.abs(np.linalg.norm(T[:,:,0],axis=1)-1))>.04:
        raise ValueError('Implausible fitted scale')
    coeff = balance(small,T,shape)
    with (out/'registration.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['file','status','links','median_link_error_px','x','y','scale','angle_deg','B_gain','G_gain','R_gain'])
        for path,m,err,score,c in zip(files,T,errors,scores,coeff):
            writer.writerow([path.name,'used',len(err),score,*m[:,2],np.linalg.norm(m[:,0]),
                             np.degrees(np.arctan2(m[1,0],m[0,0])),*np.exp(c[0])])
        for path in rejected:
            writer.writerow([path.name,'inconsistent matches'])
    image = preview(small,T,size,coeff,shape,out)
    if draft is not None:
        draft.append(image)
    return T,size,coeff,edges


def refine(T,edges,shape):
    # Joint smooth displacement field for local seeing and lens distortion.
    ny,nx = 8,13
    nodes = np.arange(len(T)*ny*nx).reshape(len(T),ny,nx)
    rows,cols,data,target = [],[],[],[]
    count = 0
    for (i,j),p in edges.items():
        delta = project(T[j],p[:,2:])-project(T[i],p[:,:2])
        good = np.linalg.norm(delta,axis=1)<14
        delta,p = delta[good],p[good]
        target.append(delta)
        row = np.arange(len(p))+count
        count += len(p)
        for k,pos,sign in [(i,p[:,:2],1),(j,p[:,2:],-1)]:
            x,y = (pos/np.array(shape[::-1])*[nx-1,ny-1]).T
            u,v = x.astype(int),y.astype(int)
            for dx,wx in enumerate([1-x+u,x-u]):
                for dy,wy in enumerate([1-y+v,y-v]):
                    rows.append(row)
                    cols.append(nodes[k,v+dy,u+dx])
                    data.append(sign*wx*wy)
    for a,b in [(nodes[:,1:],nodes[:,:-1]),(nodes[:,:,1:],nodes[:,:,:-1])]:
        row = np.arange(a.size)+count
        count += a.size
        rows.extend([row,row])
        cols.extend([a.ravel(),b.ravel()])
        data.extend([np.ones(a.size),-np.ones(a.size)])
    A = coo_matrix((np.concatenate(data),(np.concatenate(rows),np.concatenate(cols))),
                   shape=(count,nodes.size)).tocsr()
    d = np.vstack(target)
    rhs = np.zeros((count,2))
    rhs[:len(d)] = d
    disp = np.column_stack([lsqr(A,b,damp=.3,iter_lim=150)[0] for b in rhs.T])
    print('Refined landmark errors (50/90/99 percentiles)',
          np.percentile(np.linalg.norm((A@disp)[:len(d)]-d,axis=1),[50,90,99]))
    return disp.reshape(len(T),ny,nx,2).astype(np.float32)


def render(files,T,size,coeff,disp,out,progress=None,field=None):
    width,height = map(int,size)
    acc = np.zeros((height,width,4),np.float32)
    coverage = np.zeros((height,width),np.uint8)
    for num,(path,m,c,d) in enumerate(zip(files,T,coeff,disp)):
        if progress:
            progress(num, path)
        print('Stacking',num+1,'/',len(files),path,flush=True)
        im = read(path)
        h,w = shape = im.shape[:2]
        bounds = project(m,np.array([[0,0],[0,h],[w,0],[w,h]]))
        x0,y0 = np.maximum(0,np.floor(bounds.min(0)).astype(int)-18)
        x1,y1 = np.minimum(size,np.ceil(bounds.max(0)).astype(int)+18)
        gain,wt = maps(shape,c,1)
        # Exclude sensor edge artifacts without trimming the overlap.
        wt[:3] = wt[-3:] = 0
        wt[:,:3] = wt[:,-3:] = 0
        gain *= im
        inv = cv.invertAffineTransform(m)
        for y in range(y0,y1,256):
            sl = np.s_[y:min(y+256,y1),x0:x1]
            yy,xx = np.mgrid[sl].astype(np.float32)
            sx = inv[0,0]*xx+inv[0,1]*yy+inv[0,2]
            sy = inv[1,0]*xx+inv[1,1]*yy+inv[1,2]
            shift = cv.remap(d,sx*((d.shape[1]-1)/w),sy*((d.shape[0]-1)/h),
                             cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
            sx -= inv[0,0]*shift[:,:,0]+inv[0,1]*shift[:,:,1]
            sy -= inv[1,0]*shift[:,:,0]+inv[1,1]*shift[:,:,1]
            weight = cv.remap(wt,sx,sy,cv.INTER_LINEAR)
            color = cv.remap(gain,sx,sy,cv.INTER_CUBIC)
            tile = acc[sl]
            tile[:,:,:3] += color*weight[:,:,None]
            tile[:,:,3] += weight
            coverage[sl] += (weight>0)
        del gain,im,wt
    if progress:
        progress(len(files), None)
    write_png(out/'coverage.png',coverage)
    result = tifffile.memmap(str(out/'moon.tif'),shape=(height,width,3),
                             dtype=np.uint16,photometric='rgb')
    clipped = 0
    for y in range(0,height,256):
        a = acc[y:y+256]
        rgb = a[:,:,2::-1]/np.maximum(a[:,:,3:],1e-10)
        if field is not None:
            from background import correct
            rgb = correct(rgb[:,:,::-1], field, y)[:,:,::-1]
        clipped += np.count_nonzero(rgb>=65535)
        result[y:y+256] = np.clip(rgb+.5,0,65535).astype(np.uint16)
    result.flush()
    del acc
    print('Size',width,height,'clipped channel samples',clipped)
    thumb = cv.resize(result,(width//6,height//6),interpolation=cv.INTER_AREA)
    write_png(out/'preview.png',(thumb[:,:,::-1]>>8).astype(np.uint8))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,default=Path('images'))
    parser.add_argument('--output',type=Path,default=Path('output'))
    parser.add_argument('--preview',action='store_true',help='Only make a reduced test mosaic')
    args = parser.parse_args()
    files = sorted(p for p in args.input.iterdir() if p.suffix.lower() in ('.tif','.tiff')
                   and 'stitch' not in p.stem.lower() and p.name.lower()!='moon.tif')
    if len(files)<2:
        parser.error('Need at least two overlapping 16-bit RGB TIFF files')
    out = args.output
    out.mkdir(exist_ok=True,parents=True)
    print('Extracting landmarks from',len(files),'frames',flush=True)
    points,descriptors,small,shape = features(files)
    edges = match(points,descriptors)
    T,size,coeff,edges = fit(files,small,shape,edges,out)
    if not args.preview:
        render(files,T,size,coeff,refine(T,edges,shape),out)
        from cosmetic import display
        display(out)
    print('Saved to',out.resolve())


if __name__ == '__main__':
    main()

