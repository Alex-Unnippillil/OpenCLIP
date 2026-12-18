"""Run with the isolated gcm environment active."""

import sys

from game_clip_master.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["doctor", *sys.argv[1:]]))
