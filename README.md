# Moon mosaic

Windows desktop tools for registering, stacking and blending overlapping 16-bit RGB lunar panels, with a standalone TIFF editor.

## Installation

Install 64-bit Python with Tkinter and Git, or download the repository as a ZIP and extract it. Open PowerShell in the project directory and run

```powershell
python -m pip install -r requirements.txt
```

Launch Moon_Mosaic_GUI.bat or Moon_Editor.bat. Bring your own overlapping lunar TIFFs. The images and output directories are excluded from Git.

## Standalone editor

Double-click **Moon_Editor.bat** and choose **Open TIFF**. You can also drop a 16-bit RGB TIFF onto this launcher. The main app opens the same editor with **3  Post-process**.

* **Undo** (Ctrl+Z) and **Redo** (Ctrl+Y or Ctrl+Shift+Z) cover sliders, framing, applied crops and Reset edits. Each slider drag is one edit. The editor keeps up to 100 steps per image for the current session. View changes and saved files are outside this history.
* **Zoom box** lets you drag around a region to magnify it. Repeat to zoom further, drag to pan, or select Fit to return. Zoom does not crop the export.
* Under **Frame**, click **Draw or edit crop**. Drag a rectangle, move it by dragging inside, or resize it by dragging an edge or corner. Drag outside to replace it. Choose **Apply crop** or press Enter to commit. Choose **Cancel** or press Esc to keep the previous framing. Reopen the crop tool to adjust an applied manual crop.

## Desktop app

Double-click **Moon_Mosaic_GUI.bat**. The original Run_mosaic.bat still runs the command-line version with its original processing defaults.

1. Click **+ Images** for individual 16-bit RGB TIFFs, or **+ Folder** for a directory. Folder import skips filenames containing "stitch" and exports named moon.tif or display.tif. Use Ctrl or Shift to select multiple rows for removal. A selected frame opens in the main viewer.
2. Click **Register**. First the app extracts features. The largest connected group appears as matches arrive. Its provisional layout can jump as groups join. The final pass solves the global layout, checks for inconsistent frames, balances overlaps and computes local alignment. Orange filenames indicate rejected frames. Inputs with insufficient overlap produce a message listing separate groups in row order, starting at 1.
3. Switch between **Balanced**, **Corrected**, **Color field** and **Brightness field** using the menu above the viewer. Use the wheel to zoom, drag to pan, and click Fit to reset. These views use downsampled images. The final render applies the local displacement grid at full resolution.
4. Choose the output folder and click **Create Mosaic**. This stitches and stacks the accepted frames with overlap balancing and your current gradient settings. Leave the optional gap-filled copy unchecked for measured data only. **Open results** opens the timestamped subfolder. Each export creates its own folder and includes settings.txt. Keep input files unchanged until export finishes. Adjusting the sliders and exporting again reuses registration.
5. Cancel stops at the next processing checkpoint. Large matching, solving and writing steps can take time to finish. Changing the file list clears the current registration.

### Background extraction

Color and Brightness have independent strengths and share a Gaussian radius in full-resolution pixels. The mosaic defaults are 60% color, 25% brightness and 640 px. Set either strength to zero to disable it. Zero for both leaves the usual overlap balancing in place. Larger radii target broader variations.

**Color** corrects channel ratios while preserving weighted grayscale brightness. **Brightness** estimates smooth variations in log luminance across the illuminated disk and applies the same gain to all channels. The estimate excludes sky, missing data and saturated highlights. Correction fades in deep shadows. The gain is limited to reduce excessive brightening and darkening. The two field views show the color cast and the brightness correction separately. In Brightness field, light gray indicates brightening and dark gray indicates dimming.

Compare Balanced and Corrected. The algorithm cannot reliably distinguish natural lunar shading and mineral colors from gradients caused by capture conditions. Strong settings or small radii can flatten real terrain. Use 15–30% brightness as a starting point. For an existing TIFF, use **Post-process → Gradient**. Both strengths start at zero there to avoid applying the same correction twice. The Scale px control is the same radius used for mosaic creation. The estimate is based on the full image and stays fixed when cropping or inspecting a detail.

Run python test_background.py for synthetic color, brightness, gap masking and tile-boundary tests.

## Import and post-processing

On Windows, drag one or more TIFF files, folders, or both from Explorer onto the frame list. Folder import reads the top level and skips previous stitches and standard output names. Duplicate paths are ignored. Wait until the current job finishes before dropping more files.

Click **3  Post-process** after creating a mosaic. To edit an existing result without repeating registration, click **3  Post-process** at startup and choose **Open TIFF**. The editor accepts 16-bit RGB TIFF files.

* **Processed images** lists the original mosaic, its cosmetic copy when available, and TIFFs you export during the session. Select an entry to work from that file. Returning to an earlier source restores its slider settings and crop for this session. Switching directly between an original and its cosmetic version keeps the current settings for comparison.
* **Cosmetic correction** uses moon.tif and its matching coverage.png in the same folder. It creates a separate display.tif or selects it if already present. The list labels this copy **Cosmetic corrected**. It interpolates narrow vertical gaps and smooths nearby color differences. The original measurements remain in moon.tif. Use the original for measurement. Other TIFFs can be edited without a coverage map.
* **Light** adjusts exposure in stops, contrast, highlights, shadows and clarity. **Color** adjusts warmth, tint and saturation. These controls operate on rendered TIFF data and cannot recover clipped raw sensor detail.
* **Detail** applies Richardson–Lucy deconvolution to luminance. Start with a radius of 1.5 pixels and 3 iterations. Zero iterations disables it. Double-click a crater to inspect at 1:1, then drag to pan. Fit is a reduced preview and may omit fine sharpening. Check **Before** to compare without adjustments. Higher iterations can amplify noise and produce halos.
* **Frame** offers Original, Square, Proportional and Manual. Square centers the bounding box of the detected illuminated region on a 1:1 canvas. Proportional preserves the visible region's approximate aspect ratio for crescents. Margin adds space on each side as a percentage of the longest detected dimension. These operations crop or pad in black without stretching. Inspect dark limbs and incomplete panels before export. Draw a manual rectangle if automatic framing misses part of the Moon.
* **Export TIFF** saves the selected version with all adjustments at full resolution. It always applies edits, even while Before is checked. Select a new file name. Allow space for a temporary file as large as the finished image. Large mosaics may take several minutes. The exported image is selected automatically with the controls reset to neutral so adjustments are not applied twice.


## Command line

Double-click Run_mosaic.bat in this folder, or run the following in PowerShell.

    python moon.py

Allow several minutes, roughly 3 GB of available memory and at least 1.2 GB free disk for a 38-frame, 92-megapixel mosaic. Close existing output TIFFs before rerunning. Output files are replaced.

Place overlapping 16-bit RGB TIFF frames of the same dimensions and similar orientation and image scale in images. Files with stitch in their name and moon.tif are ignored. Keep other exports outside the input directory. No original is modified.

    python moon.py --input images --output trial --preview

This quicker check produces a reduced preliminary mosaic and registration.csv without local refinement or the full TIFFs. Use a separate output folder to avoid mixing previews with older results.

## Output

* moon.tif is the 16-bit RGB weighted stack. Black gaps are left unfilled. preview.png shows it at reduced scale.
* coverage.png is an 8-bit grayscale count of contributing frames per pixel. Zero means no coverage. It looks nearly black at normal display levels. Stretch its levels to view it.
* display.tif and display.png are cosmetic versions. Vertical gaps up to 40 pixels across with enough data above and below are interpolated. The program smooths edge noise and fades a color correction into nearby rows. Interpolated detail is not observational data.
* registration.csv lists accepted and rejected images. Coordinates refer to the transformed top-left corner before local refinement. Gains are constant terms of the per-channel correction. Errors are medians of pairwise median residuals before refinement.

## Method and limitations

SIFT landmarks and RANSAC identify overlaps. A robust global least-squares fit aligns translation, rotation and uniform scale. Frames with severe disagreement across several links are excluded. A regularized displacement grid refines local alignment. Smooth per-channel quadratic log gains fitted on illuminated overlaps reduce brightness and color differences. Each source is resampled with cubic interpolation and stacked with weights that taper toward the frame edges.

This is a photographic blend. The gains change measured intensities, highlights can clip, and residual seeing blur and color differences may remain. No sharpening or absolute photometric calibration is applied.
