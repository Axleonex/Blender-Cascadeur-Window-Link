# Blender Cascadeur Window Link

Blender Cascadeur Window Link adds a **built-in Cascadeur workspace tab** to Blender and Bforartists on Windows. Choose **+ → Cascadeur** beside your workspace tabs to dock the separately installed Cascadeur editor. Your main workspace stays intact.

**[Download the v2.5.3 installer](https://raw.githubusercontent.com/Axleonex/Blender-Cascadeur-Window-Link/main/dist/Blender-Cascadeur-Window-Link-2.5.3.zip)** · [Read the user manual](docs/USER-MANUAL.md) · [Printable PDF](docs/Blender-Cascadeur-Window-Link-Manual.pdf)

![Blender’s Cascadeur tab showing two stacked views of a character starting a backflip on the left and the docked Cascadeur editor and timeline on the right](docs/images/cascadeur-workspace.png)

*Live Sync preview in Blender 5.2.2 and Cascadeur 2026.2.2. Both Blender views show the same pose at frame 14 of Cascadeur’s Backflip sample. Choose **Pull** to save the take as a Blender action.*

## Get started

1. Install the [add-on ZIP](https://raw.githubusercontent.com/Axleonex/Blender-Cascadeur-Window-Link/main/dist/Blender-Cascadeur-Window-Link-2.5.3.zip) through **Edit > Preferences > Add-ons**. Leave the ZIP intact. GitHub's **Code > Download ZIP** contains the whole development project.
2. Open Cascadeur once and close it. Enable **Blender Cascadeur Window Link**, check **Cascadeur executable** and click **Install Connector**. Leave the optional commands folder blank for per-user Windows setup.
3. Click **+ > Cascadeur** beside the workspace tabs. Press **N** in a Blender 3D Viewport and choose **BlendCas** for the sidebar controls. If Cascadeur was already running during installation, restart it once first.
4. Follow the [first transfer walkthrough](docs/USER-MANUAL.md#bring-back-your-first-take) with a copy of your character. Save both projects independently.

## Workspace layout

Cascadeur and its timeline take up about 70% of the tab on the right. The two Blender views on the left split the height evenly. Use the upper view to check camera framing and the lower view to check foot contact from the side. Without a scene camera, the upper view starts in front orthographic view. Blender’s timeline and asset shelf are hidden on this tab. Drag the dividers to resize the panes.

## Choose where to edit

In the Cascadeur tab header choose **Docked** to edit directly inside Blender, or **Desktop + Preview** to edit in a resizable desktop window and see the same scene live in Blender. The preview is read-only. Restore the desktop window if minimizing it pauses updates.

If Cascadeur is stuck at the viewport size, click **Show Desktop Editor** in the **BlendCas** sidebar. This reuses your session. Send, Pull and sync stay connected in both modes. Use Live Sync to preview poses on the Blender rig.

## Send a character and review a take

After updating, run **Install Connector** again and restart Cascadeur. Use a copy of your project and an empty Cascadeur scene. Choose **Manual** in **BlendCas > Animation Sync**.

1. In Object Mode, select the bound meshes and select their armature last. Open **Character > Details > Check Character** to inspect a temporary FBX locally. **Send Character** also runs this check.
2. Click **Send Character** once. Only the selected rig and meshes are sent. Wait for the destination name, then animate in Cascadeur.
3. Keep the original rig active. Click **Pull Take** to add a new action. After a second pull, use **Compare Takes** to switch between A and B. **Cancel** restores the action active before comparison.

Direct return needs a verified scene and compatible joint transforms. If constraints, drivers or a changed skeleton block it, use **Import Scene** for a separate copy. **Send for Cascadeur Only** (**Send One Way** in a narrow sidebar) explicitly skips direct return. Detaching or reloading clears the pairing. **Transfer Options** contains the independent manual FBX, batch and GLB commands. The header **Send** and **Pull** use those manual settings.

## Animation exchange

For a character already in Cascadeur, choose **Animation**, select the original armature and send it with **Selected Objects** enabled. Sending the whole scene again can duplicate names and prevent FBX export. Use **Pull** to store the new take in Blender.

| Mode | When to use it | What gets saved |
| --- | --- | --- |
| Manual | Choose exactly when to send or pull | Pull adds an action and preserves the previous take |
| Auto Sync | Review your edits as you leave the Cascadeur tab | Each return can add a take, even without edits |
| Live Sync (experimental) | Preview Cascadeur poses while scrubbing from either app | Preview is temporary. Use Pull, Save Take or Bake Range to store motion |

A matching rig is required. The add-on does not retarget different skeletons. The dock follows its host and stays visible when another app gets focus. Switching tabs or minimizing Blender hides only the dock or preview.

## Review and capture

Run **Install Connector** after upgrading and restart Cascadeur. In Manual mode, use **Check Live Rig** before starting Live Sync. The sidebar shows the target, last confirmed frame and time since the last reply. Preview can retry three times on the same scene and rig. A dropped transfer is never automatically replayed.

- **Compare Takes** switches between A and B on the selected rig. Keep the preferred action or cancel to restore the original.
- **Record** collects confirmed poses. Stop and check gaps before saving. For every frame at matching FPS, use **Bake Range**.
- With **Blender leads**, use the linked playback and step buttons. With **Cascadeur leads**, control playback in Cascadeur. Pause before switching.
- **GLB models** can transfer selected geometry and skinning. Keep using FBX for animation.
- Preview a named Cascadeur camera in the upper view and pair a prop with a static Blender mesh or empty. These previews are temporary.

See [capture and preview instructions](docs/USER-MANUAL.md#compare-record-and-bake-takes) for limits and recovery.

## Compatibility and limits

- Windows is required for docking and sync. Install Cascadeur separately with FBX export available.
- Workspace, FBX and sync checks passed on one build per Blender minor version from 4.0 through 4.5 and 5.0 through 5.3, plus Bforartists 5.2.0.
- Guided pairing passed in Docked and Desktop + Preview with Cascadeur 2026.2.2, Blender 5.2.2 and Bforartists 5.2.0 with and without BoneCraft 9.2.19. After upgrading to 2.5.3, click **Install Connector** and restart Cascadeur. If you pull from the wrong tab, switch back to the sent scene and retry.
- Earlier Windows testing verified a real Cascadeur editor in Bforartists 5.2.0, including docking, live preview, resizing and detach. Live Sync and animation-only Send and Pull passed in both window modes on Blender 5.2.2 and Bforartists 5.2.0 with Cascadeur 2026.2.2. See [test results](docs/VALIDATION.md) for the tested rig and limits.

## Build and test

The installable package lives in [dist](dist). The [manifest](dist/Blender-Cascadeur-Window-Link-2.5.3.manifest.json) lists the ZIP and source hashes. Edit [src/cascadeur_bridge](src/cascadeur_bridge) and rebuild with Python 3.11 or newer.

**[PowerShell]** Run from the repository root with Blender on your PATH.

```powershell
python tools/build_release.py
python -m unittest discover -s tests -p "test_*.py"
blender --background --factory-startup --python-exit-code 1 --python tools/workspace_menu_smoke.py
blender --background --factory-startup --python-exit-code 1 --python tools/blender_smoke.py
blender --background --factory-startup --python-exit-code 1 --python tools/character_transfer_smoke.py
blender --background --factory-startup --python-exit-code 1 --python tools/blender_sync_smoke.py
blender --background --factory-startup --python-exit-code 1 --python tools/recording_smoke.py
blender --background --factory-startup --python-exit-code 1 --python tools/scene_smoke.py
blender --factory-startup --python-exit-code 1 --python tools/workspace_tab_smoke.py -- --window-modes --character-panel
```

The [Windows tab check](tools/workspace_tab_smoke.py) runs in a separate factory-startup UI session and closes that test process. Some tests require Windows or the installed Cascadeur event modules.

## Credits and license

Based on [Aron Nemeth's Cascadeur Bridge](https://github.com/arcsikex/cascadeur_bridge). LapArt added workspace docking, camera review, animation transfer safeguards and sync modes. The internal module ID stays `cascadeur_bridge` so existing installations can upgrade in place.

Distributed under the [GNU General Public License v3.0](LICENSE). Blender, Bforartists and Cascadeur are separate applications.
