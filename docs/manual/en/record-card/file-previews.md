<!-- covers: feature:file:step, feature:file:dxf -->
# File previews

Click an attached file to look at it inside the panel. You can turn 3D models and measure drawings without installing any program.

![A 3D model in the viewer with view buttons](../../../screenshots/feature-file-step.png)

![A 2D drawing in the viewer with measuring tools](../../../screenshots/feature-file-dxf.png)

## When to use it

- Someone needs to check a drawing or model and has no CAD program.
- You want to read a document without downloading it.

## Add it

There is nothing to set up. Store the file in an attachment field and click it. How files look on the card is set in the [field widget](field.md#attachment-fields).

![A photo opened from a card, with the other file at the side](../../../screenshots/card-file-preview-open.png)

## Main settings

**3D models (for example STEP)**
- Drag to rotate, scroll to zoom and right-drag to move.
- Views: **Front**, **Back**, **Left**, **Right**, **Top**, **Bottom** and **Iso**.
- **Measure distance**, **Section** (with **Flip side**), **Background**, **Show edges**, perspective on or off, and **Fit to view**.

**2D drawings (DXF)**
- **Measure distance**, **Fit to view** and **Layers**.
- A drawing scale, such as 1:30, can be set so that measurements come out right.

**Other files**
- Pictures, PDF, office documents, video, sound and text can be previewed too.
- In a text file, the magnifying glass searches the text.
- **Download** saves the file. **All** saves all files of the field.

More about working with files: [files](../daily/files.md).

## Good to know

- Office documents and large STEP files are converted on the server before you see them.
- A very large file may show **File too large to preview**.
- On a self-hosted installation, previews of Office files and of STEP files larger than 20 MB are optional services. When they are switched off, the panel says so and you download the file. Smaller STEP files always open. See [Office previews](../administration/integrations.md#office-previews).
- Of a text file larger than 2 MB, only the beginning is shown. **Download** gives you all of it.
- For file types that cannot be shown, you see **No preview available** and can download the file.
