# Your first model

The ribbon reads **Projects, Import, Scan, Build, Edit, Export**. Build, Edit and Export stay grayed out until a project is open. You can go back to any step. No scanner yet? **Import** a project scanned on the MIRACO and build it here.

The app works with the MIRACO and the RANGE. Steps that are different for the RANGE say so.

## 1. Set up the camera, once

The MIRACO is calibrated at the factory. The app only needs a copy of its calibration files, once per camera.

1. On the scanner itself, not PC mode, scan anything in **Near** mode and save it. A few seconds is enough.
2. Do the same in **Far** mode.
3. Plug in USB, pick **File Transfer** on the scanner, open **Import** and click **Get calibration files**.

**Settings → Camera setup** on the Scan page shows which camera is set up.

**RANGE:** skip this step. Plug it in over USB and it is ready.

Another scanner, or not sure yours is seen? **Help → Test a scanner** checks what the app can see of it and changes nothing on it.

If PointYoink does not support your scanner yet and Revo Scan runs on this computer (for example with Wine), click **Record Revo Scan** in the same window. It records the commands Revo Scan sends, so support can be added. Close Revo Scan first, start the recording, then scan for about 10 seconds. It asks for your computer's password, because Linux only lets an administrator watch USB. The pictures are left out and the serial number is replaced with X where it is found, but the file can hold your scanner's calibration: send it as a private share link, never in a public post.

## 2. Open or name a project

**Projects** in the top bar lists your projects with a picture, side count and size. **Open** opens one. The open project is marked **Open now** and has a **Close** button. The trash icon at the card's left edge deletes a project, after asking; close the open one first. Under the list, **Browse...** opens one project from any folder, **Import from scanner...** copies scans off the scanner and **Show workspace** shows the workspace, the folder your projects are kept in.

**File → New scan** starts a new one. With a project open it asks whether to save it, discard it (the folder is deleted) or cancel. Name the new one in the header and press Enter. The name is for the app, the folder keeps its scan number.

## 3. Scan the part

**Help → First scan steps** walks these steps one at a time on the Scan page.

1. Plug in USB and pick **PC mode** on the scanner. The RANGE has no screen: plug it in and it shows up by itself.
2. **Learn bed.** With table dots, take the part off and let the empty table make a full turn. **Learn a new bed...** in the Bed card's list asks the bed's name and counts the dots itself. The result says how many it learned and, when they form a grid, its size and whether places in it have no dot. On a bed with dots inside broken rings the app reads the rings too, so it knows which way the bed is turned. The last entry, **Freehand (no bed)**, scans with no bed at all: nothing is cut and the part or the scanner can move freely. With a learned bed, a side waits until the bed is found before it builds anything. If it keeps waiting, show more of the dots, hold the scanner still for a moment, or lower **IR gain** when the dots look washed out.
3. **Place the part** in the middle of the bed. Hold the scanner so the distance bar reads **Best**. Keep **Range** and **IR gain** on Auto to start. With the RANGE, pick the **Surface** that matches the part (Normal, Dark, Shiny or Sprayed) and stay about 430 to 530 mm away; the line under the view says when there is almost no depth. Use one scanner on a part at a time: two disturb each other. If the bed dots in view do not match the bed you picked, the hint line says so before you start: pick the right bed or press **Learn bed**.
4. **Start side.** Turn the part or move the scanner slowly. The arrow on the Start button starts the side after a 10 to 60 s countdown, so you have time to get in place; **Shift+Space** repeats the last time picked. **Pause** stops adding frames and saves in the background, so **Continue** is there at once. **Back 30 / 10 / 5 / 1** drops the last frames if tracking went wrong.
5. **Flip the part** and click **+ New side.** Keep some of the same shape in view so the sides can line up.
6. **Build combined model** when the sides cover the part. On a long first build the app asks whether to build every side or only the first one, and says about how long each takes.

**Touch up** scans a built model again only where it needs it: red is a hole, purple is rough. Aim at them until they turn green, or at any area you want better.

No NVIDIA graphics card? Scanning runs on the CPU instead. It works the same, only slower, so move the scanner slowly.

**Fill LED** is the scanner's light. After five minutes the app asks whether you still need it.

The **SCANNER** tile at the top right opens the scanner window. **Status** shows the scanner, its link and the frame rate. **Motion** shows how the scanner is turned over Wi-Fi: it connects by itself when it can find the scanner and asks for its address when it can't. Calibrate it in two steps (stand the scanner on its base, then lay it on its front face), and **Reset heading to 0** calls the way it points now 0.

## 4. Build a solid model

**Build combined model** uses the current settings. **YOLO Yoink** picks a recipe first: **Classic** for everyday, **Sharp** for fine detail from many sides, **Quick Peek** for a fast look, **Detail** or **Deep Clean** for a smooth new surface, **Print** for a small closed model.

The stages: **Side** builds each view and cuts the table under it, **Line-up** fits the views together, **Fused** joins them, **Meshed** makes the surface, **Coverage** shows in red where to scan more.

**To check** lists what is worth a look after a build, with **Show me** to go there. One row says when part of a side is missing from the combined model: thin walls can cancel out when sides are combined. Lower **Blend width** in Combine or pick **Points**, and build again.

If a build fails, a card says what happened in plain words. **Copy details** copies the log with your folder names taken out, and **Send report** opens pointyoink.com/send.html in your browser. Nothing is sent from the app.

Each tool tab shows what it will change before **Apply**: **Fill holes** outlines the holes it closes in blue and the ones it leaves in red. **Detect** tools show the affected area in red first.

**Compare** shows the model side by side with an earlier one. The **Before** button says which: the last tool, all tools, or a dated version.

## 5. Look at the model

Along the bottom of the view: **Look** has two buttons. **Shaded** flips to **Scan color**, **Flat facets** flips to **Points**. **Overlay** colors the model by **What is left** to scan, **Frame support** or **Capture distance**. **Home view** and **View** sit above the corner cube. Click a face of the cube to look straight at that side. While scanning, a dragged view keeps riding along with the scanner from your angle; Home view snaps back to the scanner's own view.

**View → Perspective** or **Orthographic**. **Set this view as Front** or **Top** saves the direction with the project without rotating the mesh. The sides you name are used everywhere: **Home view** looks from above the front right corner (Top, Right and Front on the cube), and exports come out standing that way. Right-click the corner cube for the same two choices.

The first time a built model is shown, the app asks **Which way is up?** **Looks right** keeps the bed as the bottom and where the scanner started as the front. **Change it** opens a small card in the view: turn the model until you are looking at its front and press **Set as Front**, look down on it and press **Set as Top**, then **Done**. **Orient for export** in Meshed has the same two choices as **Use as front** and **Use as top**. For an exact bottom, press **Pick spots** there, click three spots on the face that sits on the bed and press **Set bottom from spots**.

## 6. Edit the shape

**Edit** in the top bar. **Rectangle**, **Lasso** and **Brush** select faces. **Grow**, **Shrink**, **Connected piece** and **Magic** widen a selection. **Through** also takes what is hidden behind. **Delete** removes the selection, **Undo** brings it back.

Shape tools pick a spot on the surface, then show red **X, Y, Z arrows** on it, like a slicer. Drag an arrow to slide the spot along one axis, Shift for whole millimeters.

- **Cut shape** removes a cylinder, box or sphere. Click again to move it.
- **Add fin** needs a closed mesh: two spots set its ends, a third which way it faces.
- **Cut gap** removes a narrow slot between two spots.
- **Smooth area** and **Fill gap** work on one spot. **Clone** copies one spot onto another, and **Mirror** fills a symmetric part from a mirrored copy.
- **Fill holes**, **Slivers** and **Simplify** work on the whole model with no clicking.

Red is always what Apply will change. Inspect it first.

## 7. Save for printing

**Finish for print** in Build sets the triangle count, smoothness and hole filling. **File → Export STL** saves it, **File → Export more formats...** offers OBJ, PLY and 3MF. The Export window shows the model the way the file is written, standing on the bed, and its size measured that way. It also says whether the model is closed. Check scale, thin parts and intended holes in your slicer.

The switch under the Export window's title goes to **Scan timelapse**, which makes a GIF or MP4 of the model growing as you scanned it. **File → Export scan timelapse...** opens it too.

## 8. Import from the scanner

**Import** in the top bar. **USB File Transfer** or **Wi-Fi Share to PC**. Tick projects, then **Import selected projects**. Already imported ones say so. **Done** releases the scanner, then switch it back to PC mode.

**Screenshots** and **Screen recordings** tabs copy the scanner's own captures to the folder set in **Preferences**.

## Find help

The **?** buttons explain nearby tools. **Help → Keyboard shortcuts** lists the keys. **Help → Report a problem...** gathers the log for a report. The website, with more help pages and a place to send a scan or a log, is pointyoink.com.
