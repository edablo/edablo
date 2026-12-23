<!-- covers: widget:image -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/ImageAppearanceCfg.jsx -->
# Image

The Image widget shows a picture or a logo. You can upload a file or use a link to a picture on the web.

![Image widget showing a company logo](../../../screenshots/widget-image.png)

## When to use it

- To put a logo or a banner on a page.
- To show a plan, a diagram or a photo next to your data.

## Add it

1. Add **Image** to the page. See [Designer](../designer.md).
2. Under **Data Source**, choose **Upload** or **Link**.
3. Drop a file into the box, or type the **Image URL**.

## Settings

![A linked picture that cannot be loaded, with the button Copy into edablo](../../../screenshots/setup-image-data.png)

**Data Source**

| Setting | What it does | Default |
|---|---|---|
| **Source** | **Upload** takes a file from your computer. **Link** uses the address of a picture on the web. | **Upload** |
| **Image URL** | The address of the picture. Only for **Link**. | empty |
| **Copy into edablo** | Saves the linked picture in edablo. A picture from another website shows only after this step. | |
| **Remove image** | Takes the picture out of the widget. | |
| **Alt text** | A short description of the picture. Screen readers read it aloud. An uploaded file puts its file name here. Replace it with a real description. | empty |

![The Display tab of a picture](../../../screenshots/setup-image-display.png)

**Display**

| Setting | What it does | Default |
|---|---|---|
| **Fit** > **Contain** | Shows the whole picture. There can be empty space next to it. | chosen |
| **Fit** > **Cover** | Fills the whole widget and may crop the picture. | |
| **Align** | Left, centre or right. With **Cover** it decides which part of the picture stays visible. | centre |

**Interactions** > **Link (open on click)** opens a web address in a new tab. Leave it empty if the picture should not be clickable.

**Title & frame**, **Access** and **Visible** work as in other widgets. See [widgets](../designer/widgets.md) and [visibility](../designer/visibility.md).

## Good to know

- edablo blocks pictures from other websites. The widget then says "This image could not be loaded." Use **Copy into edablo** or upload the file.
- The picture is the same for every record and every person. To show pictures from records, use a [gallery](../views/gallery.md) or a [field on a card](../record-card/field.md#attachment-fields).
