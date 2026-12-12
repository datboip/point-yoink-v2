# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build code that was edited without changing what a build makes.

Every build step is keyed by the contents of the code it runs, so that a real change to the build rebuilds the model. The
cost: any edit to those files, even a new log line, marked every existing project "5 to rebuild" after an update
(2026-12-03: "get it fixed"). A file listed here keeps the fingerprint of the earlier contents it stands for.

Each entry is exact: fingerprint of the file as it is now -> fingerprint it had in the release named beside it. Edit the
file again and its entry no longer matches, so it falls back to its real fingerprint (projects rebuild: the safe side)
until someone checks the outputs are still the same and writes the new pair. tests/test_code_same.py keeps this honest."""

SAME = {
    # 2.0.8 -> 2.0.7: damaged color pictures are skipped and counted, and a frame with nothing of the part left is left out
    # instead of stopping the build; a scan that built before builds byte-for-byte the same
    "d0e80678caeae84aa87c185d35c7070b": "caa6d5c56b1bce69bd1d5ddc783f2ab7",     # fuse.py (2.0.9: the Remove grid stripes switch, off by default: same output)
    "a39641467d7d17d612c77832e94f8b9b": "17cff531f4a68e825c3bffe7ceb2f96a",     # scanner/color_frames.py
    "d2621ba393c044ce03bd08234acea85b": "6ffad2570d4bae4db063b0ad64fb140b",     # scanner/stages/methods/fusion_events.py
    "84cced57f755acbd5c4acc0306859fb6": "e75af3cde01f1a3bb3db9dd1e026c64e",                               # scanner/stages/engine.py
    "24805a3c0b5cbfcf1a45d59d0d2b5cd8": "d4441b4ed9f5d74313b21005539be9e3",     # scanner/fusion_memory.py
    "070d4e08a71518fe3b23137435d95bb1": "6a3e3c523ed96e4e9b09afd521b26875",     # scanner/plus_memory.py
    # 2.0.9 -> 2.0.8: the Standard blend writes its progress into the build window; the model is the same
    "24797ef1c85cd3fa5a85735423d4a195": "88e7f50de436f23c8f9507b9bd3698f0",     # scanner/stages/methods/fuse_tsdf.py
}
