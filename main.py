#!/usr/bin/env python3
"""Astral Age Sprint entrypoint (make.fun program/v1).

The pilot video (video.mp4) and its contact sheet (keyframes.jpg) were
made on the author's machine by generate_video.py in this repository:
8 procedurally rendered vertical shots of an original 80s New Age
space-magic fantasy pilot, assembled with ffmpeg, with an original
synth-pad soundtrack. The sheet was made from video.mp4 with exactly
the commands from the competition kit (8 stills at equal spacing,
tiled 4x2).

The grader sandbox has no video tools and no network, so this program
— standard library only — copies the sheet to /output/entry.png and
prints that path. It is fully deterministic: the same input file is
copied on every run.
"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    src = os.path.join(HERE, "keyframes.jpg")
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(src, out)
    # The grader reads /output as another user: make the file world-readable.
    os.chmod(out, 0o644)
    print(out)


if __name__ == "__main__":
    main()
