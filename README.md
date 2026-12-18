# Blender Cascadeur Porter

Open Cascadeur in its own Blender or Bforartists workspace. Send a rig, animate it in Cascadeur, then bring the take back to the original armature for camera review.

**[Download the v2.1.3 installer](https://github.com/Axleonex/Blender-Cascadeur-Porter/raw/refs/heads/main/dist/cascadeur_bridge-workspace-2.1.3.zip)** · [Read the user manual](docs/USER-MANUAL.md) · [Printable PDF](docs/Blender-Cascadeur-Porter-Manual.pdf)

## Get started

1. Install the [add-on ZIP](dist/cascadeur_bridge-workspace-2.1.3.zip) through **Edit > Preferences > Add-ons**. Leave the ZIP intact. GitHub's **Code > Download ZIP** contains the whole development project.
2. Enable **Cascadeur Bridge for Blender**. Check **Cascadeur executable** in its preferences and click **Install Requirements**.
3. Choose **Commands > Reload scripts** in Cascadeur. In Blender, click **+ > Cascadeur** beside the workspace tabs.
4. Follow the [first transfer walkthrough](docs/USER-MANUAL.md#bring-back-your-first-take) with a copy of your character. Save both projects independently.

## Workspace layout

Cascadeur occupies the right 70% of the tab. Check framing in the upper left camera view and foot contact in the lower left right-orthographic view. Files without a camera start with a front view. The Blender timeline and asset shelf stay out of the way on this tab. You can resize the panes after setup.

## Choose where to edit

In the Cascadeur tab header choose **Docked** to edit directly inside Blender, or **Desktop + Preview** to edit in a resizable desktop window and see the same scene live in Blender. The preview is read-only. Restore the desktop window if minimizing it pauses updates.

If Cascadeur is stuck at the viewport size, click **Show Desktop Editor** in the CSC Bridge sidebar. This reuses your session. Send, Pull and sync stay connected in both modes. Use Live Sync to preview poses on the Blender rig.

## Animation exchange

| Mode | When to use it | What gets saved |
| --- | --- | --- |
| Manual | Choose exactly when to send or pull | Pull adds an action and preserves the previous take |
| Auto Sync | Review your edits as you leave the Cascadeur tab | Each return can add a take, even without edits |
| Live Sync (experimental) | Preview Cascadeur poses while scrubbing from either app | Preview is temporary. Use Pull to store the take |

A matching rig is required. The bridge does not retarget different skeletons. The dock follows its host and stays visible when another app gets focus. Switching tabs or minimizing Blender hides only the dock or preview.

## Compatibility and limits

- Windows is required for docking and sync. Install Cascadeur separately with FBX export available.
- Workspace, FBX and sync checks passed on one build per Blender minor version from 4.0 through 4.5 and 5.0 through 5.3, plus Bforartists 5.2.0.
- Windows testing verified a real Cascadeur editor in Bforartists 5.2.0, including docking, live preview, resizing and detach. Sync checks used a simulated peer. Live pose alignment and timing still need verification on a production rig.

## Build and test

The installable package lives in [dist](dist). The [manifest](dist/cascadeur_bridge-workspace-2.1.3.manifest.json) lists the ZIP and source hashes. Edit [src/cascadeur_bridge](src/cascadeur_bridge) and rebuild with Python 3.11 or newer.

**[PowerShell]** Run from the repository root with Blender on your PATH.

```powershell
python tools/build_release.py
python -m unittest discover -s tests -p "test_*.py"
blender --background --factory-startup --python-exit-code 1 --python tools/workspace_menu_smoke.py
blender --background --factory-startup --python-exit-code 1 --python tools/blender_smoke.py
blender --background --factory-startup --python-exit-code 1 --python tools/blender_sync_smoke.py
blender --factory-startup --python-exit-code 1 --python tools/workspace_tab_smoke.py -- --window-modes
```

The [Windows tab check](tools/workspace_tab_smoke.py) runs in a separate factory-startup UI session and closes that test process. Some tests require Windows or the installed Cascadeur event modules.

## Credits and license

Based on [Aron Nemeth's Cascadeur Bridge](https://github.com/arcsikex/cascadeur_bridge). LapArt added workspace docking, camera review, animation transfer safeguards and sync modes. The name **Blender Cascadeur Porter** identifies this fork. The installed add-on keeps the original bridge name for compatibility.

Distributed under the [GNU General Public License v3.0](LICENSE). Blender, Bforartists and Cascadeur are separate applications.
