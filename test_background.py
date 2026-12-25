"""Regression tests for the color and brightness background adjustment."""
import unittest
import cv2 as cv
import numpy as np
from background import correct, estimate


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        y,x = np.mgrid[-1:1:384j,-1:1:512j].astype(np.float32)
        terrain = 18000+4000*y+1200*np.cos(80*x)
        terrain[x*x+y*y>.84] = 0
        self.image = terrain[:,:,None]*np.dstack((1+.12*x,1+0*x,1-.10*x))
        self.luma = cv.cvtColor(self.image,cv.COLOR_BGR2GRAY)

    def test_reduces_color_gradient_preserving_brightness(self):
        field = estimate(self.image,384,1.)
        adjusted = correct(self.image,field,scale=8)
        valid = self.luma>3500
        def spread(im):
            return np.std(np.log(im[:,:,0][valid]/im[:,:,2][valid]))
        self.assertLess(spread(adjusted),.4*spread(self.image))
        np.testing.assert_allclose(cv.cvtColor(adjusted,cv.COLOR_BGR2GRAY),self.luma,atol=.01)
        self.assertFalse(adjusted[~valid].any())

    def test_zero_strength(self):
        field = estimate(self.image,384,0.)
        np.testing.assert_array_equal(correct(self.image,field),self.image)

    def test_brightness_only(self):
        field = estimate(self.image,384,0,1.)
        adjusted = correct(self.image,field,scale=8)
        valid = self.luma>3500
        new = cv.cvtColor(adjusted,cv.COLOR_BGR2GRAY)
        self.assertLess(new[valid].std(),.65*self.luma[valid].std())
        np.testing.assert_allclose(adjusted[valid]/new[valid,None],
                                   self.image[valid]/self.luma[valid,None],rtol=1e-5)
        self.assertFalse(adjusted[~valid].any())

    def test_uniform_disk_and_gaps(self):
        image = np.full_like(self.image,20000)
        image[self.luma==0] = 0
        image[140:150] = 0
        corrected = correct(image,estimate(image,640,.6,.75),scale=8)
        np.testing.assert_allclose(corrected,image,atol=.01)

    def test_combined_adjustments_across_tiles(self):
        field = estimate(self.image,384,.6,.5)
        output = correct(self.image,field)
        part = correct(self.image[97:,111:],field,x=111,y=97)
        np.testing.assert_allclose(output[97:,111:],part,atol=.01)
        color = correct(self.image,estimate(self.image,384,.6),scale=8)
        both = correct(self.image,field,scale=8)
        self.assertGreater(np.max(np.abs(both-color)),100)

    def test_strip_boundaries(self):
        field = estimate(self.image,384,.6)
        image = self.image[:120]
        whole = correct(image,field)
        joined = np.vstack((correct(image[:71],field),correct(image[71:],field,y=71)))
        np.testing.assert_allclose(whole,joined,atol=.01)


if __name__=='__main__':
    unittest.main()
