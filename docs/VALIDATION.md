# Animation verification

## Character checks and sidebar performance in 2.5.2

The packaged add-on passed 61 unit tests and six background checks on each of the
11 Windows builds listed below. Blender 5.2.2 and Bforartists 5.2.0 passed the
workspace, window mode and character panel checks at 100% and 150% scale.
Those two hosts and Blender 4.5.9 also passed all four installation scenarios
in isolated profiles. These covered a fresh install, reinstall after removing
2.4.2, upgrade from 2.5.1 and recovery from the 2.5.0 operator error.

Local timings on Blender 5.2.2 compare the two ZIPs after one warm-up.
Each row reports the median of five trials.

| Operation | 2.5.1 | 2.5.2 |
| --- | ---: | ---: |
| Check Character including temporary FBX export and import | 834 ms | 621 ms |
| Sidebar selection logic with just the rig selected | 0.471 ms | 0.016 ms |
| Sidebar selection logic with a mesh selected and two rigs present | 0.531 ms | 0.501 ms |

The mesh had 99,856 vertices, one weighted joint, three mask groups and an
omitted display control with no matching group. A mesh with a matching group
still requires weight inspection. Sidebar timings used 2,500 extra props and
100 calls per trial with drawing stubbed out. They measure selection work only.
These checks used local FBX files and simulated connector responses. Live
Cascadeur pairing still needs verification.

## Add-on installation and upgrades in 2.5.1

Bforartists 5.2.0 reproduced the missing `CBB_OT_select_character` error when
installing 2.5.0 after 2.4.2 in the same process. The host had replaced the files
on disk but retained the old FBX module in Python's import cache.

Using isolated profiles, the 2.5.1 ZIP passed fresh installation, replacement
of 2.5.0, and installation after removing 2.4.2 in the same process. These
checks ran on Bforartists 5.2.0, Blender 5.2.2 and Blender 4.5.9. Each check
enabled the add-on, inspected the character transfer operators, and verified
that disabling and re-enabling worked. Bforartists also enabled 2.5.1 in the
same process after reproducing the failed 2.5.0 upgrade.

## Guided character transfers in 2.5.0

Local verification used the installer ZIP with a disposable skinned character.
The 60 unit tests cover offline logic and simulated connector requests. Six
background scripts passed on each of 11 Windows builds, for 66 checks total.

| Host | Builds |
| --- | --- |
| Blender 4.x | 4.0.2, 4.1.1, 4.2.23, 4.3.2, 4.4.3, 4.5.9 |
| Blender 5.x | 5.0.1, 5.1.2, 5.2.2, 5.3.0 |
| Bforartists | 5.2.0 |

- Real FBX export kept the non-deforming parent of a deforming joint and dropped an independent control. An influence using the dropped control blocked the send. Unrelated groups did not block it.
- Two takes returned to the original rig. Across eight frames the largest absolute difference in any root or hip pose matrix entry was below 0.00000017. The fixture includes translation and rotation. This measures Blender FBX round trips, not Cascadeur accuracy.
- The tests rejected changed scenes, duplicate joints, unsupported constraints and a changed active rig. A simulated history failure restored the original action and slot. Detach cleared the pairing. Tests exercised both the legacy success reply and the new scene and joint identity response.
- On Blender 5.2.2 and Bforartists 5.2.0 the UI test drew ready and blocked states at 100% and 150% scale. It used a disposable Windows test window for Docked and Desktop + Preview. The sidebar measured 280 and 420 pixels in Blender and 220 and 330 in Bforartists.

**Pending live verification.** The new pairing protocol has only been exercised
with simulated Cascadeur responses. The 2.4.0 live results below are historical.
Before publishing, reinstall the connector, restart Cascadeur and repeat the
[guided workflow](USER-MANUAL.md#bring-back-your-first-take) with a disposable
character in both window modes. Verify that a different scene with identical
joint names is rejected. Repeat with the sample character and an independent
control. Check the root, hips, hands and feet against a manual FBX reference.
Repeat on Bforartists with BoneCraft enabled and test the recovery path with
a first-time user. Use separate imports when direct return is unavailable.

## Live animation verification for 2.4.0

Windows tests used Cascadeur 2026.2.2 with separate local copies of the included
backflip sample. Each copy contained a 58-bone character and 124 frames at 30 fps.
The tests used the installed per-user commands with the default port of 48152.

| Host | Docked | Desktop + Preview |
| --- | --- | --- |
| Blender 5.2.2 LTS | Live Sync, Send and Pull passed | Live Sync, Send and Pull passed |
| Bforartists 5.2.0 | Live Sync, Send and Pull passed | Live Sync, Send and Pull passed |

## Coverage of the roadmap

| Capability | Observed result | Boundary |
| --- | --- | --- |
| Take history and A/B | Two pulls, comparison, action and slot restoration, rename, save and reopen passed in disposable host scenes. | History follows the receiving armature. |
| Rig check, connection status and reconnect | A forced preview disconnect reconnected to the same Backflip session. Automated checks rejected a changed session, constrained bones, moving parent and invalid ranges. Three failed reconnect attempts ended in Manual. | Preview only. No automatic replay of an interrupted Send or Pull. |
| Linked playback and recording | Blender-led playback advanced the linked frame. Recording produced an independent action. Repeated frames replace the previous sample. Tests preserved a stopped buffer on save and a failed commit. | Playback skipped frames. Cascadeur-led updates depend on idle callbacks. Pause in the leading application before switching. |
| Range bake | Cancel left the existing action intact. Frames 0–123 produced 124 samples at Blender frames 1–124 with offset +1. Sampled position differences were below 0.009 mm. Simulated dropped, repeated and reordered frames produced no take. | Matching FPS and fixed rig space required. Limit of 250,000 bone samples per pass. |
| GLB models | Blender 5.2.2 sent and reimported a two-bone skinned fixture through Cascadeur. Bounds, hierarchy, weights and material color passed. | Models only. Use FBX for animation. |
| Camera and prop | Live camera and prop previews connected and restored on both hosts. Replayed real Cascadeur camera and mesh packets from frames 0, 61 and 123. Checked three projected landmarks, the 17.5 mm lens, camera restoration and prop location. Synthetic tests exercised parent transforms, scale, edited components and changed source identities. | Temporary review only. The stock camera uses a 35 mm sensor. Unsupported lens settings raise a warning. |

The 50 unit tests and 55 background checks passed. Each host ran the menu, transfer, sync, capture and scene tests. The builds were Blender 4.0.2, 4.1.1, 4.2.23, 4.3.2, 4.4.3, 4.5.9, 5.0.1, 5.1.2, 5.2.2 and 5.3.0 plus Bforartists 5.2.0. These checks use a simulated sync peer. Only the two hosts in the table above ran the full character test against Cascadeur.

Both UI hosts also passed the workspace tab and window mode tests. On all eleven builds a simulated disconnect during Pull preserved the old action, object set and take count. The next manual Pull succeeded exactly once. An isolated connector upgrade from the 2.1.4 archive detected stale commands, backed them up and retained the custom port and search paths. The test did not replace an existing host preferences file.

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
Make a copy of Cascadeur's Backflip_animation.casc sample named LinkBackflip.casc
under `tests/artifacts/workspace-VERSION` (use the installed package version). Open only the copy, then write its
Cascadeur process ID as ASCII digits to `pid.txt` beside it. Run the following
from the repository with Blender on PATH. The test edits the copy in memory and
closes the factory Blender session. Check the console for `CHARACTER PASS`.
Use a fresh copy before testing another host. Keep the sample and logs local.

**[PowerShell]**

```powershell
blender --factory-startup --python-exit-code 1 --python tools/character_smoke.py
```

Run the same command with `tools/glb_smoke.py` in a fresh session for GLB. To verify camera and prop preview, add the standard Camera(0) to the disposable Backflip scene, keep MeshObject(0) and run `tools/character_smoke.py -- --scene-channels`. Look for `CHARACTER CHANNELS PASS`.

**[PowerShell]** Run the package and background checks from the repository root.

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
python -B tools/build_release.py
foreach ($test in 'workspace_menu_smoke','blender_smoke','blender_sync_smoke','recording_smoke','scene_smoke','character_transfer_smoke') {
    blender --background --factory-startup --python-exit-code 1 --python "tools/$test.py"
    if ($LASTEXITCODE) { throw "Failed $test" }
}
blender --factory-startup --python-exit-code 1 --python tools/workspace_tab_smoke.py -- --window-modes --character-panel
blender --factory-startup --python-exit-code 1 --python tools/workspace_tab_smoke.py -- --window-modes --character-panel --large
```

## Known pitfalls

- Sending **Scene** to a scene that already contains the same rig can create duplicate object names and block export. Use **Animation** for updates.
- Cascadeur can occasionally miss a command while switching windows. The connector retries the launch notification up to three times if the launcher exited successfully and no connection was established. It never resends a transfer payload. If a transfer times out, check the open scene, restart Cascadeur and try again.
- The installer updates the current Windows user's Python search path and backs up changed settings. The optional commands folder uses the existing custom scripts workflow instead.
