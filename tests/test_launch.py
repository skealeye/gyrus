import pytest
import json
from pathlib import Path

from gyrus import launch


def _run(tmp_path, argv, info=None, answers=True):
    instance = tmp_path / "Gyrus" / "instance.json"
    if info is not None:
        instance.parent.mkdir(parents=True)
        instance.write_text(json.dumps(info), encoding="utf-8")
    handed, started = [], []
    code = launch.run(argv, instance_file=instance, app_exe=tmp_path / "Gyrus.exe",
                      hand_off=lambda i, folder: handed.append((i, folder)) or answers,
                      start=lambda args: started.append(args))
    return code, handed, started


def test_hands_folder_to_running_app(tmp_path):
    info = {"port": 1, "token": "t", "pid": 5}
    code, handed, started = _run(tmp_path, ["launch", str(tmp_path / "proj")], info)
    assert code == 0 and handed == [(info, str(tmp_path / "proj"))] and started == []


def test_no_arg_brings_running_app_forward(tmp_path):
    info = {"port": 1, "token": "t", "pid": 5}
    code, handed, started = _run(tmp_path, ["launch"], info)
    assert handed == [(info, None)] and started == []


def test_starts_app_when_none_running_or_it_does_not_answer(tmp_path):
    code, handed, started = _run(tmp_path, ["launch", str(tmp_path / "proj")])
    assert handed == [] and started == [[str(tmp_path / "Gyrus.exe"), str(tmp_path / "proj")]]
    code, handed, started = _run(tmp_path, ["launch"], {"port": 1, "token": "t", "pid": 5}, answers=False)
    assert started == [[str(tmp_path / "Gyrus.exe")]]


def test_never_creates_the_data_folder(tmp_path):
    # a Gyrus folder made before the first real start would stop the one-time Gyrus migration
    _run(tmp_path, ["launch"])
    assert not (tmp_path / "Gyrus").exists()


def test_relative_folder_is_made_absolute(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, handed, started = _run(tmp_path, ["launch", "proj"])
    assert started[0][1] == str(Path("proj").absolute())


def test_no_arg_folder_decision(tmp_path):
    kw = dict(profile=r"C:\Users\Me", system32=r"C:\Windows\System32", app_dir=r"C:\Apps\Gyrus",
              bin_dir=r"C:\Apps\Gyrus\bin")
    assert launch.no_arg_folder(r"D:\work\proj", **kw) == r"D:\work\proj"  # Explorer's address bar / cmd
    for bare in (r"C:\Users\Me", r"c:\users\me\\", r"C:\WINDOWS\system32", r"C:\Apps\Gyrus",
                 r"C:\Apps\Gyrus\bin", r"C:\Apps\Gyrus\_internal"):  # Win+R and friends: just the window
        assert launch.no_arg_folder(bare, **kw) is None, bare
    assert launch.no_arg_folder(r"C:\Users\Me\proj", **kw) == r"C:\Users\Me\proj"  # below the profile is a project
    assert launch.no_arg_folder("", **kw) is None


@pytest.mark.parametrize("raw, want", [
    ('C:"', "C:\\"),  # "%V" for a drive root: the closing backslash-quote ate the backslash
    ('D:"', "D:\\"),
    (r'\\server\share"', r"\\server\share" + "\\"),
    (r'C:\Users\A B\R&D', r'C:\Users\A B\R&D'),
    (r'C:\proj', r'C:\proj'),
    ("E:\\", "E:\\"),
])
def test_fix_arg_restores_root_folders(raw, want):
    assert launch.fix_arg(raw) == want


def test_run_uses_fixed_arg(tmp_path):
    instance = tmp_path / "Gyrus" / "instance.json"
    started = []
    launch.run(["launch", 'C:"'], instance_file=instance, app_exe=tmp_path / "Gyrus.exe",
               hand_off=lambda i, f: False, start=lambda a: started.append(a))
    assert started == [[str(tmp_path / "Gyrus.exe"), "C:\\"]]


def test_no_arg_uses_default_folder(tmp_path):
    instance = tmp_path / "Gyrus" / "instance.json"
    handed = []
    launch.run(["launch"], instance_file=instance, app_exe=tmp_path / "Gyrus.exe",
               hand_off=lambda i, f: handed.append(f) or True, start=lambda a: handed.append(a),
               default_folder=lambda: str(tmp_path / "cwd"))
    assert handed == [[str(tmp_path / "Gyrus.exe"), str(tmp_path / "cwd")]]


def test_find_app_exe_never_picks_itself():
    install = Path(r"C:\Apps\Gyrus")
    files = {str(install / "Gyrus.exe"), str(install / "bin" / "gyrus.exe")}
    has = lambda p: str(p) in files
    # the launcher in the install folder
    assert launch.find_app_exe(install, str(install / "gyrus-launch.exe"), has) == install / "Gyrus.exe"
    # the copy in bin\ (file names ignore case: bin\gyrus.exe is not the app)
    assert launch.find_app_exe(install / "bin", str(install / "bin" / "gyrus.exe"), has) == install / "Gyrus.exe"
