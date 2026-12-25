"""Smooth color and illumination correction, using a BGR draft at 1/8 scale."""
import cv2 as cv
import numpy as np


def estimate(image, radius, strength, brightness=0.):
    if strength <= 0 and brightness <= 0:
        return None
    h,w = image.shape[:2]
    lum = cv.cvtColor(image,cv.COLOR_BGR2GRAY)
    valid = ((lum>3500)&(image.max(2)<62000)).astype(np.float32)
    valid = cv.erode(valid,np.ones((7,7),np.uint8))
    if valid.sum()<100:
        raise ValueError('Too little illuminated area for background extraction.')
    size = (max(2,w//8),max(2,h//8))

    def smooth(samples):
        coarse = cv.resize(samples,size,interpolation=cv.INTER_AREA)
        return cv.GaussianBlur(coarse,(0,0),radius/64.,borderType=cv.BORDER_CONSTANT)

    # Normalize by illuminated area so black gaps and sky do not lower the mean.
    weight = smooth(valid)
    denom = np.maximum(.05,weight)
    field = np.zeros((h,w,4),np.float32)
    if strength>0:
        chroma = np.log(np.maximum(image,1)/np.maximum(lum[:,:,None],1))
        center = np.median(chroma[valid>0],axis=0)
        residual = np.clip(chroma-center,-.15,.15)
        bias = smooth(residual*valid[:,:,None])/denom[:,:,None]
        field[:,:,:3] = cv.resize(-strength*bias,(w,h),interpolation=cv.INTER_CUBIC)
    if brightness>0:
        # Estimate multiplicative illumination in log space. Limit corrections
        # on naturally dark terrain, near the terminator and in bright ejecta.
        log_lum = np.log(np.maximum(lum,1))
        center = np.median(log_lum[valid>0])
        residual = np.clip(log_lum-center,-.9,.9)
        bias = smooth(residual*valid)/denom
        if np.any(weight>.25):
            bias -= np.median(bias[weight>.25])*np.minimum(1,weight/.05)
        gain = cv.resize(-brightness*bias,(w,h),interpolation=cv.INTER_CUBIC)
        field[:,:,3] = np.clip(gain,-.48*brightness,.48*brightness)
    return field


def correct(image, field, y=0, scale=1, x=0):
    if field is None:
        return image
    h,w = image.shape[:2]
    if scale==8:
        loggain = field
    else:
        xs = (np.arange(x,x+w,dtype=np.float32)+.5)/8-.5
        ys = (np.arange(y,y+h,dtype=np.float32)+.5)/8-.5
        loggain = cv.remap(field,*np.meshgrid(xs,ys),cv.INTER_LINEAR,
                           borderMode=cv.BORDER_REPLICATE)
    lum = cv.cvtColor(image,cv.COLOR_BGR2GRAY)
    amount = np.clip((lum-1600)/3500,0,1)
    result = image*np.exp(loggain[:,:,:3]*amount[:,:,None])
    new = cv.cvtColor(result,cv.COLOR_BGR2GRAY)
    target = lum*np.exp(loggain[:,:,3]*amount)
    result *= (target/np.maximum(new,1e-6))[:,:,None]
    return result
