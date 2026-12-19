# Repeating the live pairing check on Windows

Run this only with a disposable Cascadeur session and isolated Blender or Bforartists preferences. The test creates unsaved Cascadeur tabs and quits the factory-startup host. Close other Cascadeur sessions first. Do not open other files in that editor during the test.

1. Build the ZIP with `python tools/build_release.py`. Install its per-user connector on port 48152 and close Cascadeur. Use a Cascadeur build with FBX export.
2. Create `tests/artifacts/pairing-252` under this repository. The directory name records the original failing release. Copy the bundled 58-joint Backflip sample there as `LinkBackflip.casc`. Use a fresh copy with frames 0–123 at 30 fps.
3. Copy [pairing_scene.py](pairing_scene.py) to `%LOCALAPPDATA%/CascadeurBlenderLink/python/cascadeur_bridge/verify_blendcas_252.py`. Stop if a file already exists there. In the copy, replace `__PAIRING_ARTIFACTS__` with the absolute path of the artifact directory, using forward slashes. This test command is outside the shipping package.
4. Start Cascadeur with the copied scene and wait until loading finishes. Write the single editor process ID to `pid.txt` in the artifact directory as ASCII. The test checks that ID and the source path. For a repeat run, make the source tab active again.
5. From the repository root, run the command below with the executable for the host being tested. Use empty temporary folders for `BLENDER_USER_CONFIG`, `BLENDER_USER_SCRIPTS` and `BLENDER_USER_EXTENSIONS`. On Bforartists 5.2.0, append `-- --bonecraft` to also enable the installed `boneforge` module from its 5.3 scripts directory.

**[PowerShell]**

```powershell
blender --factory-startup --python-exit-code 1 --python tools/pairing_smoke.py
```

Check for **PAIRING PASS** in stdout. A successful process exit alone is insufficient. The test checks both window modes, adds an independent control in the second pass and compares every frame with a separate full FBX import. Both passes must reject the same-named joints in the source scene and pull successfully after switching back. Only the test command repeats scene requests by request ID. If a transfer fails, inspect the active Cascadeur tab before retrying.

Close the disposable session after checking that every tab belongs to the test. Remove only the temporary command copy from the connector folder. Keep the log with the tested installer hash.
