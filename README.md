# PointYoink

[![Release](https://img.shields.io/github/v/release/datboip/point-yoink-v2?color=4aa3ff)](https://github.com/datboip/point-yoink-v2/releases)
[![Downloads](https://img.shields.io/github/downloads/datboip/point-yoink-v2/total?color=3ecf8e)](https://github.com/datboip/point-yoink-v2/releases)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Linux-informational)

[Website](https://pointyoink.com) · [Download](https://github.com/datboip/point-yoink-v2/releases) · [Install](#install) · [Send a scan or a log](https://pointyoink.com/send.html) · [Report a bug](https://github.com/datboip/point-yoink-v2/issues/new) · [Request a feature](https://github.com/datboip/point-yoink-v2/issues/new)

**A full app for 3D scanners on Linux: scan, build the model on your own PC, clean it up and export it for printing.**

PointYoink takes you from scanner to finished 3D model on your own PC. Scan live with the scanner plugged in, or bring in projects you already made on the scanner over USB or Wi-Fi. Then build the model, clean it up, and export it as STL, OBJ, PLY or 3MF for printing, CAD or anything else that takes a mesh. Your scans stay on your computer. The scanner's files are only copied, never changed. Today it works with the Revopoint MIRACO and the Revopoint RANGE; more scanners can follow.

The website is [pointyoink.com](https://pointyoink.com).

> **Work in progress, and it works.** PointYoink is a new app, built from scratch in Qt, that scans, builds, edits and exports end to end. It is tested on two scanners (a MIRACO Pro and a RANGE) and one PC so far, so expect rough edges. Bug reports help a lot: **Help → Report a problem** in the app collects the log for you.

> **Use at your own risk.** PointYoink talks to your scanner directly over USB while it is in PC mode, and it is not made, approved or supported by Revopoint. It comes with no warranty (see [LICENSE](LICENSE)). It could hang your scanner, and using it may void the manufacturer's warranty. Stop a scan with **Finish** before you unplug the scanner, and do not leave a scan running unattended.

> Unofficial. Not affiliated with or endorsed by Revopoint. "Revopoint", "MIRACO" and "RANGE" are trademarks of their respective owners. PointYoink contains none of Revopoint's software.

![A saved scan building up from its depth frames, then the cleaned-up model](docs/img/v2/hero.gif)

A saved scan replayed from its depth frames, about 3,900 of them. Red is surface that is barely seen, yellow is getting there, green is well covered, and covered surface settles to gray. Then the build's clean-up takes over and the finished model turns. This clip is 852 x 480 at 12 fps and 9.1 MB.

## Works with

MIRACO Pro (tested, this is the scanner it was built on) · RANGE (tested, live scanning over USB) · MIRACO and MIRACO Plus (same design, should work, reports welcome).

Have another scanner? **Help → Test a scanner** checks what the app can see of it, without changing anything on it, and writes a report you can send. It also shows the camera firmware version.

More scanners can be added if I get hold of them to test.

## What you need

| | Minimum | Tested on |
|---|---|---|
| System | 64-bit Linux, Python 3.11 or newer | Ubuntu 24.04, Python 3.12 |
| Memory | 16 GB RAM (8 GB can run out on bigger scans) | 64 GB |
| Graphics | Any OpenGL 3.3 card for the 3D views | NVIDIA RTX 3080, 10 GB |
| Live scanning | Any 64-bit CPU; an NVIDIA GPU with CUDA is faster | RTX 3080 (CUDA), MIRACO Pro in PC mode, RANGE over USB |
| Disk | About 2.5 GB for the app's parts, plus about 1 GB per scanned side (a 12-side project with every recipe built took 22 GB) | NVMe SSD, 1.8 TB |

Without an NVIDIA card everything still works: live scanning, importing, building, editing and exporting. Scanning and building run on the CPU and take longer, so move the scanner slowly while scanning.

PointYoink runs each build step under a RAM and CPU limit through systemd, so a big build cannot freeze your desktop. On a system without a systemd user session, builds still run, without those limits, and the app says so.

## Install

### Debian / Ubuntu

Download the latest `.deb` from [Releases](https://github.com/datboip/point-yoink-v2/releases) and install it:

```bash
sudo apt install ./point-yoink_*_amd64.deb
```

The `.deb` itself is only about 2 MB: the big parts are **downloaded on the first launch**, so that first start needs an internet connection. With the NVIDIA build of the 3D engine it is about 840 MB to download and about 2.4 GB on disk; the CPU build is about 490 MB to download. It happens once, and the setup window shows the sizes before you press Install.

Open **PointYoink** from your application menu, or run `point-yoink`. The first launch opens a setup window that lists each part 2.0 runs on (the Qt window, the Open3D 3D engine, the PyMeshLab mesh tools, OpenCV for the cameras), how big it is and why it is needed. Pick the NVIDIA or the CPU build of the engine, and it downloads them into a private folder (`~/.local/share/pointyoink` unless you press Change folder). Nothing big is installed system-wide. Run `point-yoink --setup` later to add or change parts.

The live camera views need `v4l-utils`. The `.deb` installs it; from source, it is in the `apt install` line below.

### From source

```bash
sudo apt install python3-venv python3-tk jmtpfs rsync fuse3 v4l-utils
git clone https://github.com/datboip/point-yoink-v2
cd point-yoink-v2
python3 -m venv venv
./venv/bin/pip install -r packaging/requirements.txt
./venv/bin/python -m app2
```

No NVIDIA card: replace `open3d` with `open3d-cpu` in `packaging/requirements.txt` first. `ffmpeg` is optional; with it, timelapse export can also write MP4.

## What it does

The ribbon across the top reads **Projects, Import, Scan, Build, Edit, Export**. Projects, Import and Scan work with nothing open. **Build, Edit and Export stay grayed out until a project is open**, so start by opening a saved project, importing one from the scanner, or scanning a new one. At the top right, the **SCANNER, CPU, GPU and RAM** tiles show live use, and the **Advanced** button opens the app's settings. **Help → Getting started** in the app walks through it step by step, and the same guide is in [app2/GETTING_STARTED.md](app2/GETTING_STARTED.md).

### Projects

Open a saved project and continue where you left off. **Projects** lists them with a picture, the number of sides and the size on disk. The open one is marked **Open now** and has a **Close** button. Opening one lands on Build when it has sides, or on Scan when it has none. Other folders in the library are listed under the projects with their size, so you can see what is using the disk.

![The Projects page with two saved projects](docs/img/v2/projects.png)

### Scan

Plug the MIRACO in over USB and pick **PC mode** on its screen. The live view shows the part filling in as you turn it. Scan one side, pause, flip the part, press **+ New side**, and keep going. Sides are lined up for you. Optional color capture uses the scanner's fill light, and the **Fill LED** button turns that light on and off.

**RANGE:** plug it in over USB and it shows up by itself. Pick the **Surface** that matches the part (Normal, Dark, Shiny or Sprayed) and keep the scanner about 430 to 530 mm from it; the distance line under the view says when you are too close or too far. Scan one part with one scanner at a time: two scanners pointed at the same part disturb each other's infrared pattern.

Once per MIRACO, the app needs a copy of its calibration files: scan anything in Near mode and in Far mode on the scanner itself, then plug in USB in File Transfer mode, open **Import** and click **Get calibration files** (**Settings → Camera setup** on the Scan page shows which cameras are set up). If you scan on a turntable with dots, **Learn bed** teaches the app your bed first.

Click the **SCANNER** tile at the top right for the scanner window. Its **Use and limits** tab shows the scanner's frame rate and limits. Its **Motion** tab shows how the scanner is turned, from its motion stream over Wi-Fi, which connects by itself when it can find the scanner and asks for the address when it can't. The two-step calibration there makes the horizon follow how you hold it.

![The Scan page: IR, depth and color from the scanner, the model view with the distance bar, and the sides so far](docs/img/v2/scan-page.png)

![Scanning a side: the model fills in as the part turns, colored by distance from the scanner](docs/img/v2/scan-live.png)

### Import

Already scanned on the scanner? Open **Import** and choose **USB File Transfer** or **Wi-Fi Share to PC** (type the code the app shows into the scanner). Each project shows its scans with their settings and a preview, and arrives with its raw frames, so it can be rebuilt here.

![The Import page: the scanner's projects with their sizes, one opened to show its sides](docs/img/v2/import.png)

### Build

**Build** turns the frames into a model: each side is fused and its turntable cut away, the sides are lined up, joined and meshed. Each step is saved, so changing one setting only redoes what depends on it, and going back to an earlier setting is instant.

![Build page: the finished 250k-triangle model, ready for print](docs/img/v2/build-finished.png)

![The Raw frames step: the part on the turntable, with each side and its camera path](docs/img/v2/build-raw-frames.png)

![A build running: each step is saved, so a rebuild only redoes what changed](docs/img/v2/build-progress.png)

The first time you set which way is up and which side is the front (the view cube asks once), that choice is used everywhere: **Home view** looks at the model from above its front right corner, and exports come out standing the same way.

If a build fails, a card says what happened in plain words. **Copy details** copies the log with your folder names taken out, and **Send report** opens [pointyoink.com/send.html](https://pointyoink.com/send.html) in your browser.

**YOLO Yoink** builds everything start to finish with a recipe. The chip under it shows which recipe **Build** uses. Each recipe suits a different kind of part:

![The YOLO Yoink dialog: each recipe with an example of its result](docs/img/v2/yolo.png)

| Recipe | Good for |
|---|---|
| **Auto Yoink** | Picks the right recipe for your scanner |
| **Classic Yoink** | Keeps fine detail and true depth, like raised text |
| **Detail Yoink** | A very smooth new surface; fine text softens |
| **Deep Clean** | Like Detail with more clean-up; the biggest file |
| **Sharp Yoink** | Closest to the scanner's own model; smooth on many sides |
| **Quick Peek** | A fast check, low detail; can leave holes |
| **Print Yoink** | A small closed file ready to slice; fine text softens |

The **Advanced** tab sets the recipe's parts yourself: the build method, the detail size, how many loose pieces to remove, how many smoothing passes, and whether to finish for print after building. Name your settings and **Save preset** to reuse them.

![The Advanced tab of the YOLO Yoink dialog](docs/img/v2/yolo-advanced.png)

Not sure? **Ultra Yoink** builds several recipes one after another (it shows the time and disk space first), then lets you flip between the results.

Build's side rail also has **Cut bed**, **Smooth**, **Simplify** and **Line-up** as steps of their own. The build is a row of stages (Side, Line-up, Fused, Meshed, Coverage), each with tools that preview their change before you press Apply.

### Edit

Select faces with rectangle, lasso or brush, grow or shrink the selection, take a whole connected piece or use the Magic tool, then delete. Then click spots on the model for **Cut shape** (a cylinder, box or sphere), **Add fin**, **Cut gap**, **Fill gap**, **Smooth area**, **Clone** or **Mirror**, or run a whole-model tool: **Fill holes**, **Slivers** or **Simplify**. Every edit has a preview first, shows up in the stage's **Applied** list, and can be undone, turned off later, or compared with the model before it.

![The Edit page: the selection tools on the left, the model in the middle](docs/img/v2/edit.png)

### Touch up and the scan guide

The Coverage view marks in red what was never scanned and in purple what came out rough. **Touch up** goes back to the scanner with those spots on screen and turns them green as you cover them. The scan guide suggests where to put the scanner, at what height and tilt, to reach what is left, including spots the part itself hides.

![What is left: green means done, red would mark holes and purple rough spots](docs/img/v2/touch-up.png)

On this part nothing is left to cover, so it is all green. When something is, those spots show in red and purple on the model.

Live guidance needs a connected scanner.

### Export

**File → Export STL** (Ctrl+E) saves the model for your slicer. **Export** in the ribbon, or **File → Export more formats...**, opens a sheet with the format (STL, OBJ, PLY or 3MF), a picture of the model the way the file is written (this way up, standing on the bed), its size in millimeters measured that same way, and an option to include the scan data as a ZIP for a backup. The switch under the title goes to **Scan timelapse**, which saves a short clip of the model growing as you scanned it, as MP4 or GIF. **Finish for print** in Build reduces triangles, softens scan noise and closes small holes before you export, and **View → Set this view as Front** or **Top** saves which way the model faces with the project.

![The Export window: the file type, the model as the file is written, its size and whether it is closed](docs/img/v2/export.png)

![The Scan timelapse window: sides, size, length and file type, with a sketch of a frame](docs/img/v2/timelapse.png)

![An orbit of the finished model](docs/img/v2/orbit.gif)

The finished-model orbit is 852 x 480 at 12 fps. These are saved-project examples. Live scanning and importing from a MIRACO still need a connected scanner.

## Details

<details>
<summary><b>How it works</b></summary>

A MIRACO scan is thousands of depth frames, each with a pose. Build fuses them per side in a TSDF volume ([Open3D](https://www.open3d.org/), on the GPU when there is one), cuts the turntable off, lines the sides up, joins them and meshes the result. Every step's result is stored under a key made from its inputs, settings and code, so nothing is rebuilt unless something it depends on changed. Heavy steps run as child processes, one at a time, under the RAM, CPU and GPU limits shown on the resource tiles at the top right of the window (click a tile to see live use or set your own limits).

</details>

<details>
<summary><b>Where files go</b></summary>

Everything the app saves goes under one home folder, `~/PointYoink`, unless you moved it in **File → Preferences**: `Scans` is the project library, `Exports` holds exported models, and `Screenshots` and `Recordings` hold files copied off the scanner. Each of those four can be moved on its own. An older install that saved into `~/revopoint-scans-models` keeps using that folder until you pick a new one.

Each project is a folder in the library. `model.ply` is the finished model, `data/` holds the frames, and `stages/` holds the saved results of each build step.

Elsewhere: the app's downloaded parts are in `~/.local/share/pointyoink` (or the folder you chose in setup), and its settings, the bed map and the camera calibrations are in `~/.config/pointyoink`. Deleting a project only removes its folder in the library. The scanner's own files are never changed.

</details>

<details>
<summary><b>Troubleshooting</b></summary>

- **Scanner not found for live scanning:** pick PC mode on the scanner's screen, then use a USB cable that carries data (some only charge).
- **Scanner not found for USB import:** tap File Transfer on the scanner. If the prompt does not appear, unplug, wait about ten seconds, and plug in again.
- **Wi-Fi import never starts:** the scanner and the PC must be on the same network.
- **MIRACO will not join Wi-Fi (shows "!"):** check the date, time and time zone on the scanner. When they are wrong, it may not connect.
- **Live view stays black or shows 0 frames:** install `v4l-utils` (`sudo apt install v4l-utils`), then unplug and plug the scanner back in.
- **Use a USB 3 port:** plug the scanner straight into a USB 3 port (often blue) with a data cable. On USB 2 or a hub, frames drop or never arrive.
- **"No NVIDIA GPU found, so scanning runs on the CPU":** this PC has no CUDA. Scanning still works, slower: move the scanner slowly.
- **A build stops with an out-of-memory note:** click the RAM tile and lower the limit, or close other heavy apps.
- **The app does not open:** run `point-yoink` in a terminal and read what it prints. If it stops at a missing part, run `point-yoink --setup` to repair or add parts. Then report it with the last lines.
- **The Motion tab says it could not find the scanner:** the scanner and the PC must be on the same Wi-Fi. Type the address shown in the scanner's Wi-Fi settings into the Motion tab and press Connect. The app remembers it.
- **RANGE loses tracking or shows almost no depth:** move it to about 430 to 530 mm from the part, pick the Surface that matches it, and make sure no other scanner is pointed at the same part. A very dark or shiny part may need scanning spray.
- **Anything else:** **Help → Report a problem**, then open an issue with it, or send the file through [pointyoink.com/send.html](https://pointyoink.com/send.html).

</details>

## Privacy

Everything happens on your machine, over USB or your local network. The app uploads nothing. **Send report** only opens [pointyoink.com/send.html](https://pointyoink.com/send.html) in your browser, and you choose what to send there. The website's own privacy page is at [pointyoink.com/privacy.html](https://pointyoink.com/privacy.html).

## Contributing

Bug reports, test results and ideas are welcome, especially from MIRACO, MIRACO Plus and RANGE owners and from PCs other than mine. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Like it?

If PointYoink helped you and you have a second, a star on the [GitHub page](https://github.com/datboip/point-yoink-v2) would be really appreciated. It helps the app get found by more people. Thank you.

## License

GNU Affero General Public License v3.0 or later. See [LICENSE](LICENSE). You can use, change and share it; if you distribute it, or run a changed version as a service, you must share your source under the same license.

Questions about licensing: [@datboip on X](https://x.com/datboip).

## Thanks

Testing and reports make PointYoink better, and you do not need to write code to help. Thank you to:

- [ghost_iq_0](https://forum.revopoint3d.com/u/ghost_iq_0) (Revopoint forum): testing and information
- [bernieke](https://github.com/bernieke) (GitHub): reports and sample scans that led to MIRACO Plus import and color scan fixes

## Credits

Full license notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Built with Qt (PySide6) for the window, Open3D for fusion and line-up, PyMeshLab for the mesh tools, OpenCV for the camera views, NumPy and SciPy, PyOpenGL for the 3D views, trimesh for export, and `jmtpfs` and `rsync` for USB transfer.
