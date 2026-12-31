# Reencode 0.6.0

[Français](fr/README.md)

## Installation

Install Reencode from the [NewLouwa catalog](https://newlouwa.github.io/Stash-Plugins/index.yml) under Settings → Plugins or follow the manual instructions below. Use only on a trusted instance. Open the Reencode tile or visit `/reencode`. With Custom Links, look under Plugins or the group assigned by your administrator. Personal layouts take priority.

As an alternative to `/reencode-output`, pre-create `/localtmp/reencode-output` on a persistent volume outside scan roots. The first path takes priority. During encoding Reencode checks free space every second. At 2 GiB or less it stops the attempt and discards the temporary output. Keep this folder private and manage retention yourself. Replacement requires the optional review service.

Stash plugin for Linux. On the server, provide python3 (3.10+) and ffmpeg 8 with libx265, mjpeg and ssim on PATH. Mount a dedicated, private writable directory at /reencode-output outside all library paths. Keep media read-only. Copy reencode.yml, reencode.js and worker.py together into plugins/reencode and reload plugins. The worker uses the Stash session on loopback. No API key required.

Open Reencode in the category menu. Analyze the library, filter, select up to 20 scenes and compare a central video-only sample before requesting full copies. Changing filters clears selection. English is the default. The language switch and latest batch reference persist in this browser.

The first file of each scene supplies bitrate by resolution. The target is the upper median of at least five HEVC/AV1 references or half the upper median of all files. Space hogs require 10 references, at least 1 GB and over 2.5 times the median. Re-encode tags filter the candidate pool. Estimates are independent of CRF and can differ from filtered Insights views.

Lower CRF generally means higher quality and larger files. Check SSIM (1 means identical on compared frames), midpoint previews and playback. Timing differences can affect SSIM. Full MKVs request all streams with the first video reencoded. Unsupported tracks can fail. Check duration, sync, HDR, chapters and subtitles manually. Encoding alone keeps originals. Budget space for copies and review partial files manually after failures. Reports contain private preview images. Dismissing a report leaves the task running. Check the Stash queue after interruption.

Local tests use node test.js, node test_ui.js (React 18 and react-test-renderer 18) and python test_worker.py (imageio-ffmpeg and PyYAML). Validated with isolated Stash 0.32.1 and FFmpeg 8.0.1. Run test_stash.py only in a disposable offline environment with Playwright, Chromium and a clean Stash on loopback port 9999. It submits real encoding jobs. Use exactly two synthetic H.264 testsrc2 scenes (320x180 at 24 fps for 12 seconds at CRF 14 with two AAC tracks, and 256x144 at 25 fps for 3 seconds at default CRF without sound). The test checks both savings and expansion.

## Savings and quality

Manual CRF 23 is the default. Only checking Auto CRF enables automatic selection. This preference, the SSIM target and the savings threshold persist in this browser. Uncheck Auto CRF for manual control. Nothing starts until you request a comparison or confirm full copies.

Leave minimum savings empty for no limit. Enter a whole percentage from 0 to 99. Zero rejects larger copies. Equality passes. The check uses exact bytes including audio and other streams, after encoding. Allow working space for the temporary MKV. Insights predictions do not prevent selection. Samples ignore the savings limit.

Auto tests the central ten seconds (or the shorter clip) at CRF 30, 28, 26, 24, 22, 20 and 18 in order, stopping at the first SSIM at or above the target (0.990 initially, range 0.900–1). Each file is evaluated separately. Full jobs repeat sampling and check SSIM again across the full encode. If no sample qualifies or a final check fails, the report explains why and the temporary copy is discarded. Inspect the previews as SSIM does not guarantee perceived quality.

## Container progress

The page checks for external batches every 20 seconds. An optional Linux observer reads the latest Matroska cluster timestamp or approximates progress from input bytes when needed. SSIM verification is a separate stage. Estimates use average throughput and the number of pixels and frames. They exclude future verification passes. Stale data is flagged after 90 seconds.

For trusted Docker hosts only. Run monitor.py on the host using a timer every 20 seconds with --jobs (parent of job directories), --output (host path of the worker output volume) and --feed (host path of containers.json inside the Stash output directory). Do not expose the Docker socket to Stash. The observer needs Docker access and permission to read FFmpeg process information. Keep the feed private and readable by Stash. No observer is needed for ordinary Stash jobs.

The observer expects sequential manual full jobs named reencode- followed by the first eight hex characters of the batch token. Mount the job directory at /job and outputs at /reencode-output. The batch.json file contains a two-element array of worker arguments and a map of scene IDs to file metadata including the in-container input path, size, duration, width, height and optional frame_rate (default 30). Optional frame_rates.json maps scene IDs to overrides. It does not discover arbitrary FFmpeg containers.

## Review and restore

Review is optional and requires a separate private Linux service. With it, full copies appear in **To review** after completion. Compare silent, scaled eight-second clips side by side at 10%, 50% or 90%. Previews are compressed and cannot certify quality. Reject permanently deletes only the selected copy. Accept switches the primary file on the same scene, using a distinct MKV filename and a new file ID. External paths and saved direct file links can change.

Originals go to private trash for 7 days by default (1–365). Restore returns the original to its old path and the HEVC copy to review. After expiry the service permanently deletes the original only if the active replacement still matches. Retention changes apply to later replacements. Back up the library and database independently.

Automatic replacement is off by default and independent of automatic CRF. Saving the server-wide opt-in with both thresholds applies only to new batches, never existing or restored copies. Single-file scenes only. A busy Stash queue can postpone a switch. On an interrupted switch, inspect the service journal, records and both files before manual recovery.

**Administrator setup.** Only use on a private trusted instance. Anyone with plugin access can request changes. The catalog does not install this host service. Install Python 3, PyYAML, ffmpeg and ffprobe on Linux. Run a single supervised `python3 review_service.py /private/review.json` with private, persistent state and read/write access to the configured library, outputs and trash. Keep the service, config and state outside all scan roots and inaccessible to clients. Use the same host filesystem for media and trash. The service uses the local Stash config API key. Never send this key to a browser. Update the host script separately. Example configuration follows.

```json
{
  "url": "http://127.0.0.1:9999/graphql",
  "config": "/private/stash/config.yml",
  "media": "/storage/library",
  "stash": "/data",
  "local": "/storage/reencode-output",
  "external": ["/storage/other-outputs"],
  "trash": "/storage/private-trash",
  "state": "/private/review-state"
}
```

## Replacement progress and history

Update both the plugin and the separate review service to 0.6.0. While a replacement or restoration runs, the review card shows the current step, elapsed time and, during file copies, bytes, speed and estimated transfer time. Hard links can finish immediately. Indexing uses an indeterminate indicator and the Stash job ID. Reopen the page to see an ongoing operation. A success message provides immediate restore after replacement.

History persists across restarts. Earlier records without a known replacement time are labeled as such. Savings pending purge are separate from net size reductions after purge. Restoring cancels that entry's savings. These figures compare file sizes and do not measure free space on a filesystem with snapshots or other hard links.

**Empty trash** permanently deletes originals in the confirmed list before expiry. Each active HEVC copy and its original are checked. Unverified entries stay in trash. Only purged and restored entries appear in the archive.
