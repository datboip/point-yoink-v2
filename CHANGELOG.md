# Changelog

All notable changes to PointYoink.

## 2.0.14-preview.1

Everything in 2.0.13, plus:

- An INSPIRE 2 can be scanned with live. When its pictures arrive with no depth in them, it is sent its start settings again, up to three times.
- INSPIRE 2 folders from RevoScan 6 can be imported.

## 2.0.13

**New**
- Beds with dots inside broken rings work: the app reads the rings to tell which way the bed is turned. If you learned such a bed before, press **Learn bed** once more.
- A side waits until its bed is found before anything is built, and the page says what to do. Frames are saved meanwhile. **Freehand** scans without a bed.
- Things that stand still next to or under a turning bed, such as the box it stands on, stay out of the scan and no longer throw off the tracking.
- Learn a new bed counts the dots itself and says when they form a grid and whether any are missing.
- Orient: the first time a built model is shown, the app asks "Which way is up?". **Change it** opens a small card to set the front or the top.
- Test a scanner: **Record Revo Scan** saves the USB commands Revo Scan sends to a scanner PointYoink does not support yet, so support can be added.

**Better**
- Scanning is faster: a frame takes about a third less time on a MIRACO and a quarter less on a RANGE, and long sides no longer slow down as they grow.
- Deep Clean keeps finer detail, and Print matches it.
- The bed is found at a low IR gain, in an overexposed picture, from a low angle and on a tall base.
- When the bed is not found before a side, the page says what may help.
- When the scanner sends pictures with no depth in them, the hint line says so and what to do.
- A color camera that stops while depth goes on is restarted by itself.
- The app opens as soon as it is ready, and the start animation runs smoothly.
- Project cards show a picture of a big model too, instead of "Too big to preview".
- Dates follow your system's order of day, month and year, and times its 12 or 24 hour clock.
- Orient: **Use as front** and **Use as top** in the panel on the right do the same as the card. The pointer picks spots only after **Pick spots**.
- A part scanned on a learned bed starts with the bed as its bottom, in the view and in exports, until you set another side.
- The pointer shows when a 3D view is being turned or moved, and long lists fade at the edges.

**Fixed**
- A Range set by hand stays as set. With Auto range off, Start no longer widens it.
- Auto range measures in the middle of the picture on every scanner. On a RANGE it measured off-center.
- The bed status no longer says Auto while the bed is still being looked for.
- Learn a new bed counts only the dots on top. Dots on the bed's vertical side no longer make it come out too big.
- Learn a new bed warns when the dots do not line up well, which happens when the scanner is held by hand.
- A build no longer keeps the table under the turntable and drops the part.
- Pausing a side before its bed was found no longer deletes it.
- A model built from a scan without photos is no longer black.
- A side whose first frames have no depth still gets its distance and detail measured.
- Orient: the pick tool stays on once the model is drawn again.
- Replay plays each side at the size it was recorded at.
- A MetroX is no longer taken for a RANGE. The app says it is not supported yet.
- Problem reports stay small when the camera check runs for a long time.

Thanks to [ghost_iq_0](https://forum.revopoint3d.com/u/ghost_iq_0) for testing and information that led to the Range, no-depth and bed status fixes.

## 2.0.12

- Live scanning works without an NVIDIA graphics card. It runs on the CPU, slower, and the hint line says so.
- The live view needs v4l-utils: the .deb now installs it, and without it the Scan page says how to install it instead of waiting for frames.
- Start timer: the arrow on the Start button starts the side after a 10 to 60 s countdown. Shift+Space starts one with the last time picked.
- Before a side, the hint line says when the bed dots in view do not match the bed you picked, with Learn bed.
- When the color camera cannot start (a USB port with no room left for it) or stops, the Scan page says so and what to do, instead of an empty view.
- Changing Object (Up close or Distance scan) on a side that has frames keeps that side and starts a new one, instead of being locked.
- To check says when part of a side is missing from the combined model (thin walls can cancel out), with Show me.
- Classic builds of Distance scans no longer leave the turntable edge as rings.
- Line-up keeps the earlier fit when adjusting all sides together would leave them further apart, and says so.
- Scans made without a bed no longer fill To check, and Cut bed says it was skipped.
- The time left keeps counting down after the frames are blended.
- Orient: picking stops after Set bottom, and the hint says what comes next.
- Projects: the folder that holds your projects is called the workspace (Open workspace, Show workspace), Browse... opens one project from anywhere, and the list is open at start.
- Wi-Fi import: the receiver stays on between projects, each project lands as it finishes, and the side pictures no longer flash while frames arrive.
- Import: naming a project that was already received renames it in your projects too.
- Import: a scanner project with few sides shows bigger side pictures.
- Project cards show where a project is kept and its size on their own line, so nothing is cut off.
- A models-only copy that later gets its frames is a full project again.
- Clearer words for what a build will remove, and an easier to read note on imported models.

Thanks to [ghost_iq_0](https://forum.revopoint3d.com/u/ghost_iq_0) for testing and information that led to the no-NVIDIA scanning, v4l-utils and Orient fixes.

## 2.0.11

- MIRACO Plus scans import: Prepare reads their frames, and a Near+Far scan becomes two sides. Thanks to [bernieke](https://github.com/bernieke).
- Scan color shows the scanner's photo texture when the scan has one, so printed text and small detail stay sharp.
- Test a scanner keeps your answers when the scanner drops off USB or the window closes. Thanks to [ghost_iq_0](https://forum.revopoint3d.com/u/ghost_iq_0).
- Prepare refuses a scan folder that contains links.

## 2.0.10

- Organize sides: pick sides from any of your projects and copy or move them into a new project or another one. Each project keeps a short history of sides that came in or left.
- Import: tick single sides of a scanner project to import just those.
- Import leaves out empty sides (scan starts with no frames) and says how many.
- The Import list starts sorted by date scanned, newest first, and remembers the sort you pick.
- The Import list no longer jumps while the scanner is read.
- Imported folders lose the "project" the MIRACO puts in front of a typed name ("projectjudo trophy" is now "judo trophy"). Thanks to [bernieke](https://github.com/bernieke).
- Scanner models with color open in color, and Projects cards and the model panel say when a scan has color. Thanks to [bernieke](https://github.com/bernieke).
- Export as OBJ includes the scanner's photo texture when the scan has one.
- Scans whose frames this version can't read say so, instead of opening an empty Build.
- Export... is now More formats...
- Text on the YOLO cards and help cards no longer gets cut off on some screens.

## 2.0.9

- USB import works when the desktop has already opened the scanner.
- Import page redone: the scanner sits in a strip at the top, the project list gets the full width, sides show as picture cards, and the list from last time shows at once while the scanner is read again.
- Import has Get calibration files: one click copies both cameras' calibration from projects on the scanner.
- Import has Disconnect USB and Stop reading, and connects by itself when File Transfer is already on.
- The Camera setup window is simpler, with plain steps.
- The app says bed everywhere: Cut bed, Remove bed, Keep the bed.
- Build: Remove grid stripes clears the faint stripes on flat faces (Standard and Plus, off by default).
- RANGE scans build at 0.6 mm by default.
- The view stays where it was after a rebuild.
- The build window says what the Standard blend is working on.
- The aim mark stays put when the part is lost for a moment.
- Cut shape has tilt rings.
- The Motion tab fits without a scroll bar.
- Closing the app from the Import page works every time.
- Other cameras (webcams, other scanners) are left alone, and the MIRACO is found even when another camera was plugged in first.
- Test a scanner starts on a device that has cameras.
- The open project's card says Go to.

## 2.0.8

- Clicks on the model land where you click (Cut shape and Visible only selection were off on some graphics cards).
- Fixed a crash that could follow closing the Scanner window.
- Thin sheet parts keep their walls when sides are lined up.
- A frame with nothing of the part in it is skipped instead of failing the build.
- Projects built with 2.0.7 no longer ask to be rebuilt after the update.
- The app says which scanner a project was made with, and offers New scan when a different one is plugged in.
- Scanner window: says what is plugged in and how to connect, with a button to the Scan page.
- MIRACO motion: one Start button for calibration, a heading that holds when you tip the scanner, and Record motion saves a file you can send in.
- Scan page: the aim mark shows before the bed is found, and the distance number matches its bars.
- Test a scanner gives one verdict per scanner and shows the camera firmware.
- Home view looks from the front right corner, and the sides named on the view cube are used for export too.
- Export: model file and timelapse are one switch in one window.
- Projects page: Open now, Close and Other folders.
- One scroll bar style everywhere, and panels that no longer jump or repeat themselves.

## 2.0.7

- Revopoint RANGE support: scanning, calibration and builds.
- MIRACO: faster PC mode (7 to 11 fps). Small part and Large part are now Up close and Distance scan.
- Distance scans: no wobble, fewer lost frames, cleaner models.
- Each mode keeps its own Range.
- To check now covers deletes that went wrong and loose bits.
- Builds retry when they run out of memory.
- Many small fixes: frozen windows, jumping panels, cut-off text.

## 2.0.6

- Update notice: once a day at start, PointYoink looks on GitHub for a newer release and says so once, with a Download button. Preferences > General can turn it off.
- YOLO Yoink has a Compare tab: your own part as each recipe built it, side by side, newest first, with Use this recipe on each card.
- Import: the progress bar shows only while copying, not while reading the scanner's project list.
- Scan page: the Advanced settings column is no longer cut off at the right.
- A Revopoint RANGE plugged in is recognized and left alone.

## 2.0.5

- Fixed: the Points / Poisson build (the Revo-style recipes) cut every depth frame at 60 cm, even for Far scans and big parts, so anything farther was lost. It now uses each side's own depth limit, the same as the side build.
- Fixed: USB import could not connect while the desktop (GNOME) had opened the scanner by itself. The app now lets go of that connection and tries again, and the message no longer blames file manager windows.
- Fixed: Ctrl+C or a kill during an import left the app open. It now stops the transfer, releases USB and closes.
- Fixed: a Projects folder changed in Preferences did not reach the Import page.
- Import: clicking anywhere on a project row ticks it (Models), a second click clears it.
- The window fits smaller screens when it opens.
- The rebuild question no longer says "rebuilds 0 later edits".
- Third-party notices list every package the setup installs, with the tested versions.

## 2.0.4

- Help > Check for updates asks GitHub for the newest release when you choose it (nothing runs on its own).
- YOLO Yoink: every finished build and every Ultra Yoink step saves a picture of your own part under its recipe, and the cards and the big preview show it ("Your part, built ..."). A recipe with no picture yet shows a "No picture yet" tile. Card text is no longer cut off. The Advanced tab has Frames per side, Surface quality (Points only) and Smooth strength; Name and Save preset moved under the dropdown; Custom comes last. Ultra Yoink is a real button, hidden on Advanced.
- Ultra Yoink window: picture cards with readable text, a facts box on each card and one height for all cards.
- Simplify can keep the surface within a distance you set (Most the surface may move, in mm). It measures both ways, raises the kept share and tries again if the limit is missed, and reports "x% within y mm, farthest z mm".
- The What is left overlay says each thing once and draws the scan number beside each ghost scanner. Scanner spots and Frame all are off, with the reason in their tooltip, when the line-up is not saved. Turntable and Handheld have tooltips. The STL size estimate has its own line and is no longer cut off.
- View > Use this view as the project picture. The project picture is not saved while an overlay is on.
- Edit: Find loose pieces selects every floating piece (up to a size you set) so one Delete takes them. Grow and Shrink move by a distance in mm. The selection mode starts on New. Remove from an empty selection says so. Edit has its own Rebuild button when stages are out of date, and a rebuild that applies waiting deletes no longer leaves "1 delete waiting" behind. After a delete the faces hide at once, and the one rebuild starts by itself after four quiet seconds (not while faces are selected), or sooner with Rebuild. A delete no longer shows a loading card of its own; the rebuild after it does.
- When the scanner is on Wi-Fi but its USB side stopped answering, the app says "Scanner not on USB" and to turn the scanner off and on, instead of "connect the USB cable".
- Fixed: choosing a received project crashed with KeyError: 'mesh'. Own-part pictures of big models were skipped by a size limit that was too low. The memory limit no longer stops the Simplify distance check on large scans.

## 2.0.3

- Fixed: two program files were missing from every package so far, so Simplify, Fill holes, Slivers and Ball pivoting did not work in 2.0.0 to 2.0.2. They are in now. If you use those tools, install this version.
- While "What is left" or the quality check runs, only the progress card in the view shows it. The second line and bar in the side panel and the top banner are gone.
- The scan guide's two modes are called Turntable and Handheld, with a "Next scan" label. The ghost scanners button is "Scanner spots", Frame everything is "Frame all", and the orange "can't suggest" messages say what is missing in plain words.
- README and Getting started corrected: the real ribbon (Projects, Import, Scan, Build, Edit, Export, with Build, Edit and Export off until a project is open), where the resource tiles are, the Export sheet, the Edit tools, where files and settings go, the first-launch download, and the SCANNER window. The internal design notes in docs/ are gone from the repo.

## 2.0.2

- The 2.0.1 package left out three files, so it would not start. Fixed.
- The setup window says which graphics card it found ("GPU detected: ...") or that there is none, and has a Change folder button for choosing where the downloaded parts go. The choice is remembered.
- The motion stream only looks for the scanner on home and office network addresses, and only remembers an address of that kind.

## 2.0.1

- One scanner panel: click the SCANNER tile and it has two tabs, Use and limits and Motion. View > Scanner motion opens the same panel on the Motion tab. The old floating Motion box and header button are gone.
- The motion stream connects by itself once the scanner is live over USB: it tries the address it remembers, then the neighbors and the rest of the Wi-Fi network, and checks that something there really sends motion data. If nothing answers it asks for the scanner's IP address once. The address is also remembered when the Wi-Fi transfer sees the scanner. Disconnect stops it from reconnecting.
- The Motion tab shows the scanner's tilt as a horizon with a heading notch, plus a ten-second trace of heading, pitch and roll. Two steps with pictures calibrate it (stand the scanner on its base, then lay it on its front face) so pitch, roll and heading follow how you actually hold the scanner; it is remembered between runs and Clear undoes it. Set heading to here calls the way it points now 0 without touching pitch and roll. The scanner window is larger so the Motion tab does not scroll on a big screen. The scanner graph is scaled to its real frame rate.
- Plain, Coverage and Distance now recolor the live surface right away, also while a scan is paused (they only changed the dots before).
- The scanner's fill light control is part of the app now, so the LED button works on a fresh install.

## 2.0.0

- Workspace home: one ribbon (Projects, Import, Scan, Build, Edit, Export) on every page, with Cut base, Smooth, Simplify and Line-up next to Build. Build, Edit and Export stay off until a project is open.
- Your projects: project cards with date, side count and size on disk, plus the total space all projects use. Show all past 20 projects. Open project from folder uses a real folder picker.
- Opening a project lands on Build when it has sides, on Scan when it has none. Reopening the project already open keeps its session.
- Saved projects open, build, edit and export with no scanner connected. The scanner status reads "Scanner not connected" until frames arrive.
- Import from scanner: whole projects over USB File Transfer or Wi-Fi Share to PC, through hidden staging with duplicate-safe names. Projects already on the PC are marked and asked about before importing again. Wi-Fi import no longer stops the camera.
- Export turns on as soon as a built model exists, reports on any page, and warns when the model on disk is older than the current settings.
- Scan: IR, Depth and Color feeds together, with a movable, resizable camera window. Scan and Build logs can be moved and resized.
- Usage readout at the top right: CPU, GPU and memory while scanning and building.
- Plainer words: "Coverage" for the where-to-scan-more stage, one name per tool (Line-up, Cut base), short hints for the fusion and mesh settings.
- Fixes: the YOLO Yoink sheet closes when you change pages, clicks that did nothing now say why, "1 side" instead of "1 sides".
- Scan: Pause comes back at once, the voxel cache and live model are written in the background. A dragged live view keeps riding with the scanner from your angle; Home view snaps back. The turntable orbit lock now engages at the table's real turn rate in Small part mode too. The bed rim on the IR picture follows the newest dot fix and re-finds the table when the fixes disagree with it. The hint line says when the dots match none of the picked bed's, when the picked bed is not learned, and when the bed has left the picture. Learn a new bed asks how many dots it has and reports whether it found them; the map being built shows big while learning. Freehand (no bed) at the end of the bed list scans with no bed logic at all. The distance bars show the item in the middle of the picture, not the room behind it. The depth dots on the color picture stay with the picture they came with.
- Build and projects: the Look row is two pair buttons (Shaded / Scan color, Flat facets / Points) with Overlay and View beside them, popups open upward, the info block shows the project's size on disk and the model file's size. The Before menu names dated versions. Project cards get a trash icon with a confirm. New project asks Save / Discard / Cancel. Camera setup is in Settings with the device steps spelled out; no launch flags. Menus get separators; Help has First scan steps; Preferences gets a General tab; Getting started rewritten; About links to GitHub.
