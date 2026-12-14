# ArchiveGuard

Having three copies of a broken video doesn't make it any less broken.

ArchiveGuard decodes a video, checks the same path in your backup folders
if something isn't readable, and tells you which copies it could decode.
That's it.

Nothing gets repaired, moved, or overwritten. No account, no cloud, no UI
to get in the way.

## Run it

Python 3.10+ and FFmpeg on your PATH. No Python packages to install.

```sh
python3 archiveguard.py \
  --current /Volumes/Media/Archive \
  --backup /Volumes/Backup1/Archive \
  --backup /Volumes/Backup2/Archive \
  --relative "videos/clip.mp4"
```

Pass `--backup` as many times as you need. If the original decodes, the
backups aren't touched. Otherwise, each matching copy gets a test.

`--timeout 120` is the default timeout per decode. The output is JSON so
you can pipe it into whatever you use.

## What the results mean

- `decodable`: FFmpeg decoded the video and any mapped audio streams.
- `decode_failed`: the decode failed. Could be damage, an unsupported
  codec, encryption, or a file that has no video stream.
- `missing`: the path doesn't exist.
- `changed`, `timeout`, `unreadable`, `tool_error`: inconclusive.
- `unsafe_path`, `not_regular`, `unsupported_extension`: not checked.

Candidates are sorted by modification time. A decodable copy is just a
candidate. It isn't proof that it's the same video, that all content is
intact, or that it's safe to restore. Have a look before replacing anything.

The exit code is 0 when a report is produced; check the status fields.

## Try it without your files

```sh
python3 demo.py
python3 -m unittest -v test_archiveguard
```

The demo makes three temporary videos, truncates two, and finds the
readable one. It cleans up after itself. See [the example report](example-report.json).

## Limits

MP4 and MOV, one relative path at a time. Tested on Linux. macOS still
needs a run; Windows isn't supported by this implementation.

Uses no-follow file descriptors, rejects symlinks and special files,
and checks if the file changed during decoding. FFmpeg runs without a shell,
network protocols, or external media references. This isn't a sandbox for
hostile files or an atomic snapshot. Reads can change access times.

No recursive scan yet. No magic recovery button, either.
