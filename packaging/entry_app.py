"""Gyrus.exe (windowed): the app. Same as python -m gyrus [folder]. `Gyrus.exe --splash ...` is the startup splash
(gyrus/splash.py) the app starts as its own child, so it shows before the app's imports are done."""

import sys

if sys.argv[1:2] == ["--splash"]:
    from gyrus.splash import child_main
    sys.exit(child_main(sys.argv[2:]))

from gyrus import app, preload, splash

app.claim_instance(sys.argv)  # first: the one-instance gate, so two quick launches can't both be first
splash.start_early(sys.argv)  # before the heavy imports in gyrus.__main__
preload.start(sys.argv)  # the WinForms backend loads on a thread meanwhile

from gyrus.__main__ import main  # noqa: E402

sys.exit(main())
