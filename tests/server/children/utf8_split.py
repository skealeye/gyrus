# Writes multi-byte UTF-8 one byte at a time, like a CLI that flushes mid-character.
import ctypes
import os
import time

ctypes.windll.kernel32.SetConsoleOutputCP(65001)
data = "⎿ ✓ \U0001f6f0".encode()
for i in range(len(data)):
    os.write(1, data[i:i + 1])
    time.sleep(0.01)
time.sleep(0.3)
