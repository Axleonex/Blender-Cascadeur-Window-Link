# Animation verification for 2.1.4

Windows tests used Cascadeur 2026.2.2 with separate local copies of the included
backflip sample. Each copy contained a 58-bone character and 124 frames at 30 fps.
The tests used the installed per-user commands with the default port of 48152.

| Host | Docked | Desktop + Preview |
| --- | --- | --- |
| Blender 5.2.2 LTS | Live Sync, Send and Pull passed | Live Sync, Send and Pull passed |
| Bforartists 5.2.0 | Live Sync, Send and Pull passed | Live Sync, Send and Pull passed |

## What was measured

1. Import the character and animation into the disposable host scene. Set **Ignore Leaf Bones** off and animation offset to zero.
2. Set Live Sync to **Blender leads**. Compare the world positions of the pelvis, right thigh, calf and foot with the original FBX animation at frames 10, 20 and 40. The largest difference was below 0.009 mm.
3. Return to Manual and shift the pelvis curve by 20 cm on a copy of the action. Send only the armature using **Animation**. Pull back onto the same rig and check frame 20. The largest difference from the edited positions was below 0.008 mm. The new action retained frames 0 through 123. The previous take was preserved, the object set stayed unchanged and the scene remained at 30 fps.
4. Repeat in the other window mode using the same editor session.

These measurements cover sampled positions on one rig. They do not certify other
rigs, continuous playback performance, constraints or retargeting. Separate background
tests cover one build of each Blender minor version from 4.0 through 4.5 and 5.0
through 5.3, plus Bforartists 5.2.0. Those tests use a simulated peer for sync.

## Reproduce with a disposable scene

Use a Windows machine with the connector installed. Close other Cascadeur sessions.
Make a copy of Cascadeur's Backflip_animation.casc sample named PorterBackflip.casc
under `tests/artifacts/workspace-2.1.4`. Open only the copy, then write its
Cascadeur process ID as ASCII digits to `pid.txt` beside it. Run the following
from the repository with Blender on PATH. The test edits the copy in memory and
closes the factory Blender session. Check the console for `CHARACTER PASS`.
Use a fresh copy before testing another host. Keep the sample and logs local.

**[PowerShell]**

```powershell
blender --factory-startup --python-exit-code 1 --python tools/character_smoke.py
```

## Known pitfalls

- Sending **Scene** to a scene that already contains the same rig can create duplicate object names and block export. Use **Animation** for updates.
- Cascadeur can occasionally miss a command while switching windows. The connector retries the launch notification up to three times if the launcher exited successfully and no connection was established. It never resends a transfer payload. If a transfer times out, check the open scene, restart Cascadeur and try again.
- The installer updates the current Windows user's Python search path and backs up changed settings. The optional commands folder uses the existing custom scripts workflow instead.
