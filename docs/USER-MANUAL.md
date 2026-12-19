# Blender Cascadeur Window Link

**User manual · Version 2.5.3 · Windows**

[Installer ZIP](../dist/Blender-Cascadeur-Window-Link-2.5.3.zip) · [Print edition](Blender-Cascadeur-Window-Link-Manual.pdf) · [Project home](../README.md)

[Installation](#install-blender-cascadeur-window-link) · [First transfer](#bring-back-your-first-take) · [Workspace](#work-in-the-cascadeur-tab) · [Sync](#choose-a-sync-mode) · [Capture](#compare-record-and-bake-takes) · [Troubleshooting](#resolve-common-problems)

## Install Blender Cascadeur Window Link

Enable **Blender Cascadeur Window Link** in Preferences. In the 3D Viewport, press **N** and choose **BlendCas**. You can customize the tab under **N Panel Name**.

### What you need

Use Windows for docking and sync. Install Cascadeur and Blender or Bforartists on the same PC. Run both as the same Windows user. Check that your Cascadeur license permits FBX export before relying on a round trip.

The workspace and transfer tests covered Blender **4.0 through 4.5**, **5.0 through 5.3** and **Bforartists 5.2.0**. Live Sync is experimental. Use a copy of your project for the first test.

### Set up both applications

1. Download **Blender-Cascadeur-Window-Link-2.5.3.zip** from the project's dist folder. Leave it zipped. GitHub's green Code button downloads the entire repository, which Blender cannot install as this add-on.
2. In Blender, open **Edit > Preferences > Add-ons**. Disable any previous version first. Choose **Install** in Blender 4.0 or 4.1, or **Install from Disk** in the menu on newer versions. Select the ZIP and enable the add-on.
3. Expand the add-on preferences. Check **Cascadeur executable**. The default Windows location is `C:\Program Files\Cascadeur\cascadeur.exe`. Browse to the file if you use another installation.
4. Open Cascadeur once and close it. Leave **Cascadeur commands folder** blank and click **Install Connector** in the add-on preferences. Windows setup installs for your account. Restart Cascadeur if it was open.
5. Click **+** beside the workspace tabs and choose **Cascadeur**. If several windows are open, use **Attach Window** to select the intended scene window.

### Choose where to edit

In the Cascadeur tab header, choose **Docked** to edit inside Blender or **Desktop + Preview** for a resizable desktop editor. The right pane shows a live, read-only view of the same scene. Both modes keep Send, Pull and sync connected.

> **Ready to work** — Look for the Cascadeur tab at the right end of the tab row and the Send and Pull controls in its header. Save your Blender and Cascadeur projects separately.

## Bring back your first take

Use a project copy. After upgrading, run **Install Connector** again and restart Cascadeur. Choose **Manual** under **BlendCas > Animation Sync**.

### Check and send

1. In Object Mode, select the bound meshes and their armature last. Open **Character > Details > Check Character**. This checks a temporary FBX locally, including the joints that survived export.
2. Open an empty scene in Cascadeur. Click **Send Character** once. It sends the selected model at rest and restores your pose. Wait for the scene name. If the reply times out, check Cascadeur before retrying.
3. Animate a clear change in Cascadeur, such as raising one arm over 24 frames. Save the Cascadeur scene.

### Return and compare

4. Keep the original rig active in Blender. Click **Pull Take** to add the animation as a new action on that rig. The bridge checks scene identity, joint names, parents and the rest pose.
5. Pull again after another edit. Open **Compare Takes** and switch between A and B. **Cancel** restores the action active before comparison. Save the Blender file to keep your takes.

### When direct return is unavailable

If you pulled from the wrong scene, switch back to the one you sent and retry. If a weighted joint is missing, check **Only Deform Bones** and repeat the check. Constrained rigs, drivers and incompatible transforms can prevent direct return. **Send for Cascadeur Only** (**Send One Way** in a narrow sidebar) sends the model without pairing. **Import Scene** brings the result back separately.

> **Session limits** — Detaching or reopening clears the pairing. Use **Transfer Options** for existing projects, manual FBX transfers, batches and GLB. Header Send and Pull use the manual settings.

## Work in the Cascadeur tab

The tab contains Cascadeur on the right (70%). The left side splits evenly between the scene camera above and right orthographic view below. Without a camera, the top view starts in front orthographic mode. Drag the dividers to resize.

### Header controls

- **Send** exports Blender objects and animation according to the current FBX settings. To send animation to an existing matching model, select the **Animation** import method in **Transfer Options**.
- **Pull** imports an action onto the active matching armature. **Pull & Camera** also returns you to the previous workspace for camera review.
- **Camera** returns without an explicit pull. In Auto Sync, leaving the tab can still trigger a transfer. Choose Manual first if you want to leave without importing.
- **Settings** opens the sidebar. When Blender has focus, **N** toggles it and **Ctrl+Shift+F10** returns to the camera. When Cascadeur has focus, its own shortcuts apply.
- **Detach** leaves Cascadeur open on the desktop. **Attach** reconnects in the selected mode.

### Manage windows and takes

In **BlendCas**, choose **Show Desktop Editor** to free a window stuck at pane size. Move it to another monitor or resize it. Switching tabs hides the dock or preview and leaves the desktop editor alone. Restore a minimized editor if the preview pauses.

In **Transfer Options**, use **Import Scene** to bring in objects. **Import All Actions** processes the open Cascadeur scenes as takes for the selected rig. **Import All Scenes** brings in their objects. Save a copy before running a batch.

> **Timing** — FBX imports retain the Blender scene frame rate. The add-on adjusts incoming key times to preserve duration. Fractional keys can be expected when the rates differ.

## Choose a sync mode

Window preview shows Cascadeur itself. To update the Blender rig, select its armature in Object Mode and open **BlendCas > Animation Sync**. Start with Manual.

### Manual

Click **Send** or **Pull** when you want to transfer animation. Choose this mode when comparing takes or changing characters. Switching tabs leaves the current action alone.

### Auto Sync

Leave the Cascadeur tab to pull the current take once. Keep the same Blender scene and armature selected until the transfer finishes. **Pull & Camera** skips the duplicate request. An unchanged scene can still produce another take.

### Live Sync (Preview)

In Manual, click **Check Live Rig**. Use unique matching joints, a fixed rig and parents, default FBX axes and matching FPS. Disable Apply Transform. Avoid constraints, drivers and active NLA tracks.

1. Pause before switching leaders. With **Cascadeur leads**, play or scrub in Cascadeur. With **Blender leads**, scrub or use the **BlendCas** menu to play, pause or step.
2. Set **Frame offset** to the Blender frame that corresponds to Cascadeur frame zero. For example, use 1 to align Cascadeur frame 0 with Blender frame 1.
3. Scrub within the animation range. **Pull** stores the take as a Blender action. Choose **Manual** to discard the temporary pose. Stop preview before editing the rig or rendering.

### Check the connection

The sidebar shows the rig, last frame and reply age. A stalled preview can retry three times on the same scene and rig. If it stops, check the target and reattach. Confirm any interrupted transfer before trying it again.

> **Experimental** — Poses travel from Cascadeur to Blender. Use Send for the reverse direction. Preview samples up to ten times per second during idle events and may pause during edits. It does not stream scale or create keyframes. Saving, transferring, detaching or changing targets ends preview.

## Compare, record and bake takes

Open **Settings** in the Cascadeur tab for the full controls. The header’s **BlendCas** menu gives quick access to common actions.

### Compare two actions

In Manual, select the receiving armature. In **Compare Takes**, use the menus to choose two saved actions. Click **A** and **B** at the same frame. Choose **Keep** to use the displayed action or **Cancel** to restore the original. Save the Blender file to retain the history.

### Capture motion in Live Sync

1. Match the frame rates. For a quick pass, click **Record**, then play or scrub. Click **Stop** and inspect the sample and gap counts. Revisiting a frame replaces its earlier sample.
2. Choose **Save Take** to create a new action or **Discard** to abandon the pass. Saving the Blender file stops recording. The pass stays in memory only. Save the take before detaching or closing.
3. For every frame, pause playback. Set the inclusive Cascadeur range and click **Bake Range**. With offset 1, frames 0 through 123 become 1 through 124. A missing frame or cancellation leaves your action intact.

### Preview a camera or prop

Before Live Sync, enter the exact Cascadeur **Camera** name. The upper view uses a temporary camera. Match the render aspect ratio and check lens warnings. The production camera and output settings stay unchanged.

Send a reference mesh with **Selected Objects**. Enter its exact Cascadeur name under **Prop** and choose a static local mesh or empty in **Preview on**. Use unique names. Stop Live Sync to release the preview. Record and Bake capture the rig only.

> **GLB models** — Select a mesh and its armature in Object Mode. Use **Send GLB Model** or **Import GLB Model** with glTF 2.0 enabled. If unavailable, use FBX. Keep using FBX for animation.

## Resolve common problems

Start with **Manual** mode and one character. Read the status in **BlendCas** after each attempt. A successful launch confirms only that the executable works.

### The tab opens but the window is missing

Check the executable in add-on preferences. Open Cascadeur on the same Windows desktop, then choose **Attach Window**. If the dock disappeared after minimizing the host or switching tabs, return to the Cascadeur tab.

### Connector setup or transfer fails

Choose **Install Connector** in preferences or the **BlendCas** sidebar. The installer verifies the files and port. On Windows it adds a search path under **%LOCALAPPDATA%\CascadeurBlenderLink** and backs up changed files there.

Restart Cascadeur once. Check that a scene is open and FBX export is available. Only set a custom commands folder if Cascadeur already loads that python/commands directory. Then use **Commands > Reload scripts**.

### Pull is disabled or the rig does not match

Stop playback. Select the original armature in Object Mode. Check for duplicate skeletons and missing bones. If a real end bone disappeared, retry on a copy with **Ignore Leaf Bones** off. Use the same rig in both applications.

### The live pose looks wrong or stops updating

Switch to Manual to restore the pose. Check bone names, axes, constraints, frame offset and matching frame rates. Test a normal Pull. The 58-bone backflip sample passed at 30 fps. Check your rig separately.

### Upgrade or remove the add-on

Save both projects and detach. Disable the old add-on, install the new ZIP and run **Install Connector** again. If you see a missing operator after upgrading, restart the host before enabling. Removing the add-on leaves the connector in place.

> **Support** — Report the host version, Cascadeur build, add-on version, sync mode and exact status message. Reproduce with a small test rig before sharing any project files.
