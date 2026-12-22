# Reencode 0.2.1

[Français](fr/README.md)

## Installation

Install Reencode from the [NewLouwa catalog](https://newlouwa.github.io/Stash-Plugins/index.yml) under Settings → Plugins or follow the manual instructions below. Use only on a trusted instance. Open the Reencode tile or visit `/reencode`. With Custom Links, look under Plugins or the group assigned by your administrator. Personal layouts take priority.

As an alternative to `/reencode-output`, pre-create `/localtmp/reencode-output` on a persistent volume outside scan roots. The first path takes priority. Allow the source file size plus 2 GiB free per full encode. This preflight estimate cannot guarantee space for unusually large outputs. Keep this folder private and manage retention yourself. No automatic deletion of originals, no library import.

Stash plugin for Linux. On the server, provide python3 (3.10+) and ffmpeg 8 with libx265, mjpeg and ssim on PATH. Mount a dedicated, private writable directory at /reencode-output outside all library paths. Keep media read-only. Copy reencode.yml, reencode.js and worker.py together into plugins/reencode and reload plugins. The worker uses the Stash session on loopback. No API key required.

Open Reencode in the category menu. Analyze the library, filter, select up to 20 scenes and compare a central video-only sample before requesting full copies. Changing filters clears selection. English is the default. The language switch and latest batch reference persist in this browser.

The first file of each scene supplies bitrate by resolution. The target is the upper median of at least five HEVC/AV1 references or half the upper median of all files. Space hogs require 10 references, at least 1 GB and over 2.5 times the median. Re-encode tags filter the candidate pool. Estimates are independent of CRF and can differ from filtered Insights views.

Lower CRF generally means higher quality and larger files. Check SSIM (1 means identical on compared frames), midpoint previews and playback. Timing differences can affect SSIM. Full MKVs request all streams with the first video reencoded. Unsupported tracks can fail. Check duration, sync, HDR, chapters and subtitles manually. Originals remain untouched. Budget space for copies and review partial files manually after failures. Reports contain private preview images. Dismissing a report leaves the task running. Check the Stash queue after interruption.

Local tests use node test.js, node test_ui.js (React 18 and react-test-renderer 18) and python test_worker.py (imageio-ffmpeg and PyYAML). Validated with isolated Stash 0.32.1 and FFmpeg 8.0.1. Run test_stash.py only in a disposable offline environment with Playwright, Chromium and a clean Stash on loopback port 9999. It submits real encoding jobs. Use exactly two synthetic H.264 testsrc2 scenes (320x180 at 24 fps for 12 seconds at CRF 14 with two AAC tracks, and 256x144 at 25 fps for 3 seconds at default CRF without sound). The test checks both savings and expansion.

## Savings and quality

Manual CRF 23 is the default. Only checking Auto CRF enables automatic selection. This preference, the SSIM target and the savings threshold persist in this browser. Uncheck Auto CRF for manual control. Nothing starts until you request a comparison or confirm full copies.

Leave minimum savings empty for no limit. Enter a whole percentage from 0 to 99. Zero rejects larger copies. Equality passes. The check uses exact bytes including audio and other streams, after encoding. Allow working space for the temporary MKV. Insights predictions do not prevent selection. Samples ignore the savings limit.

Auto tests the central ten seconds (or the shorter clip) at CRF 30, 28, 26, 24, 22, 20 and 18 in order, stopping at the first SSIM at or above the target (0.990 initially, range 0.900–1). Each file is evaluated separately. Full jobs repeat sampling and check SSIM again across the full encode. If no sample qualifies or a final check fails, the report explains why and the temporary copy is discarded. Inspect the previews as SSIM does not guarantee perceived quality.
