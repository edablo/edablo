<!-- covers:  -->
<!-- settings: components/AttachmentModal.jsx, components/FilePreviewModal.jsx, widgets/CadViewer/DxfView.jsx, widgets/CadViewer/StepView.jsx, widgets/CadViewer/measure.js, widgets/CadViewer/stdViews.jsx, widgets/CadViewer/stepDerivative.js, widgets/CadViewer/stepMeasure.js -->
# Files

A file field holds photos, documents and drawings of a record. You can look at most files in the browser, without other programs. This also works for technical drawings and 3D models.

## Add files

You can add files in four ways:

- Drop files from your computer onto the cell or the window.
- Copy a picture and paste it with **Ctrl+V** into the window. A pasted screenshot gets a name with the date and time.
- Click **Add attachment** and choose files from your device. On a phone you can take a photo.
- Click **Add attachment**. In the window that opens, type a web address under "Add from URL" and click Add. edablo copies the file.

| Limit | Value |
|---|---|
| Size of one file | 600 MB, unless the person who runs your server set another limit |
| Number of files in a cell | As set in the [field](../database/field-types.md#file). The window shows, for example, "3 / 5 files". If you add more, only the first ones are taken, and a message says so. |
| Size per file, and of all files in a cell | As set in the field, if at all. A file that does not fit is named and not uploaded. |

A record takes only files of your own company: a file you have just added, a file that is already in the cell, or a file from a record you can open. If you see "This file cannot be attached here", add the file again.

## The files of a record

Click the cell to open the window with all files.

![Window with all photos of one machine](../../../screenshots/daily-files-window.png)

| Control | What it does |
|---|---|
| **Thumbnails**, **List view** | Shows small pictures, or a list with names. Thumbnails are the default. |
| **Sort** | Orders the files by **Name**, **Size**, **Date** or **Type**. Click the same one again for the other direction. **Clear sort** returns the order in which they were added. |
| Click a file | Opens the preview. |
| **Download** | Saves one file on your device. |
| **Download all** | Saves all files, after a question. **Cancel** stops it. |
| **Delete** | Removes one file. |
| **Delete all** | Removes all files. Click twice. |
| **Add attachment** | Adds files. |

The address of a file works for at most 1 hour, and only for a person who is signed in to your company. An open page gets new addresses by itself, so you can leave it open.

You can change the size of the window in its corner. **Ctrl+Z** brings back a deleted file.

## Look at a file

![Preview of a photo with the other files on the left](../../../screenshots/daily-files-preview.png)

| Kind of file | What you can do |
|---|---|
| Pictures | Zoom from 100 % to 600 % and move the picture |
| PDF | Turn pages, zoom, fit to the width or the page, rotate, search, print, use the full screen |
| Word, Excel, PowerPoint, OpenDocument, RTF | Read it. edablo shows it as a PDF. On a self-hosted installation this is an [optional service](../administration/integrations.md#office-previews). |
| Video and sound | Play it |
| Text, CSV, JSON, XML, program code | Read it and search in it |
| Drawing DXF | Read, measure, hide layers. See [2D drawings](#2d-drawings). |
| 3D model STEP, STP, STL, OBJ, PLY, FBX, 3MF, DAE, GLTF, GLB | Turn, cut and measure. See [3D models](#3d-models). |
| Others | "No preview available". Download the file. |

| Control | What it does |
|---|---|
| Arrow keys, or the arrows at the sides | Go to the next or the previous file. |
| Small pictures on the left | Jump to a file. |
| **Zoom in**, **Zoom out** | Change the size of a picture. The mouse wheel, two fingers and the slider do the same. |
| **Reset zoom** | Returns to the normal size. A double click does the same. |
| **Search (Ctrl+F)** | Searches in a text file. **Next match** (**Enter**) and **Previous match** (**Shift+Enter**) jump between the places. |
| **Download** | Saves this file. |
| **Open PDF** | Opens the document in a new tab. |
| **Download all files** | Saves **All** files of the field. The button in the question is called **Download all**. |
| **Close** or **Esc** | Closes the preview. |

The bar at the bottom shows the name, the size and the date of the file.

## 2D drawings

A DXF file opens as a drawing. You do not need a CAD program.

![A drawing with measurements](../../../screenshots/feature-file-dxf.png)

Turn the wheel to zoom, and drag to move the drawing.

The AutoCAD signs in texts and dimensions, such as diameter (%%c), degree (%%d) and plus-minus (%%p), are shown as signs.

| Button | What it does |
|---|---|
| **Measure distance** | Starts measuring. A bar with more settings opens. |
| **Fit to view** | Shows the whole drawing. |
| **Layers** | Lists the layers of the drawing. Click one to hide or show it. |

### Measure in a drawing

1. Click **Measure distance**.
2. Click two points. The distance appears between them. You can measure again and again.
3. **Esc** cancels the measurement you have started. Pressed again, it removes all measurements. A click on the button ends measuring.

| Setting | What it does |
|---|---|
| Snap | The points that attract the mouse: **Endpoint** (end of a line), **Midpoint** (middle of a line), **Centre** (middle of a circle) and **Quadrant** (top, bottom, left and right of a circle). Click one to switch it on or off. |
| **Scale** | The scale of the drawing, as printed on it: 1:30, 2:1 or one number. Distances are multiplied by it. edablo tries to read it from the drawing; then you see the mark "auto". Check it before you trust a number. |
| **Clear** | Removes all measurements. |

Distances have the unit of the file, for example mm. If the file has no unit, you see only the number.

If loading takes more than 30 seconds or the file is damaged, you see "Can't preview this DXF". Download the file.

## 3D models

STEP files and other 3D models open as a model that you can turn.

![A 3D model in the browser](../../../screenshots/feature-file-step.png)

| You want to | Mouse | Touch screen |
|---|---|---|
| Turn the model | Drag | Drag with one finger |
| Zoom | Wheel | Two fingers apart or together |
| Move | Drag with the right button | Drag with two fingers |

| Button | What it does | Default |
|---|---|---|
| **Measure distance** | Measures between two points. | Off |
| **Section** | Cuts the model, so that you see the inside. | Off |
| **Background** | Colour behind the model: Dark, Graphite, Light or White. | Dark |
| **Show edges** | Draws the edges as lines. | On |
| **Orthographic projection (click for perspective)** | The model is drawn without depth, as in a technical drawing. A click changes to perspective. | Off |
| **Perspective projection (click for orthographic)** | The model is drawn as the eye sees it. A click changes to orthographic. | On |
| **Fit to view** | Shows the whole model. | |
| **Front**, **Back**, **Left**, **Right**, **Top**, **Bottom** | Turns the model to this side. | |
| **Iso** | Shows the model from a corner. | |

### Measure in a model

1. Click **Measure distance**.
2. Click two points on the model. The distance appears.
3. **Clear** removes the measurements. **Esc** cancels a measurement you have started.

The points attract the mouse. Switch each kind on or off under Snap: **Vertex** (corner), **Midpoint** (middle of an edge), **Centre** (middle of a hole or a round edge) and **Edge** (any point on an edge).

### Cut a model

![3D model cut open with the section tool](../../../screenshots/daily-files-section.png)

1. Click **Section**.
2. Choose the direction: x, y or z.
3. Move the slider until you see the part you need.
4. Click **Flip** (**Flip side**) to see the other half.

Each part that is cut shows a flat face in its own colour, a little lighter, with a dark line around it. Holes and hollow spaces stay open. In a very large model the faces appear when you stop moving the slider. In an STL file with gaps in its surface the cut can stay open.

Only what you see attracts the mouse: to measure a hole on the far side, turn the model first. While the model is cut, you measure what is left of it, the cut faces and their edges included. The points of the part that is cut away do not attract the mouse.

### Large STEP files

On a self-hosted installation the server part is an [optional service](../administration/integrations.md#large-3d-models). When it is off, files up to 20 MB open and larger ones show **Large 3D models are switched off in this installation**: download the file.

| Size of the STEP file | What happens |
|---|---|
| Up to 20 MB | Your browser opens it directly. |
| 20 MB to 600 MB | The server prepares a lighter copy once. You see "Preparing 3D preview…". |
| More than 600 MB | **File too large to preview**. Use the button to download the file. |

The person who runs your server can set another upper limit.

While the server works, a line shows the step: **reading the file**, **reading the model**, **building the geometry**, **meshing** (making the surfaces), **writing the preview**, **compressing** and **finishing**. Big models take several minutes. You can close the window and come back later. The next person gets the model at once.

**The preview of this model could not be prepared** means that the server failed, for example because the model needs more memory than the server allows. It tries again the next day.

**The converter of large 3D models does not answer** means that this service is not running on your server at the moment. Try again in a few minutes. If it stays, tell the person who runs the server.

## Good to know

- Only people who may see the field can open its files.
- A file you remove from a record disappears from the record at once, but it stays stored: undo, the trash, the history and snapshots can bring it back. edablo does not delete stored files by itself. If you run your own server, you can remove files that nothing has used for 12 months, as long as the history is kept: see "Files no record uses" in the README of the installation files.
- If you look at a drawing or a model for the first time, edablo saves a small picture of it for cards and lists.
- Which previews a record card shows is set by the designer. See [File previews](../record-card/file-previews.md).
