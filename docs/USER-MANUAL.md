# Blender Cascadeur Window Link

**User manual · Version 2.4.2 · Windows**

[Installer ZIP](../dist/Blender-Cascadeur-Window-Link-2.4.2.zip) · [Print edition](Blender-Cascadeur-Window-Link-Manual.pdf) · [Project home](../README.md)

[Installation](#install-blender-cascadeur-window-link) · [First transfer](#bring-back-your-first-take) · [Workspace](#work-in-the-cascadeur-tab) · [Sync](#choose-a-sync-mode) · [Capture](#compare-record-and-bake-takes) · [Troubleshooting](#resolve-common-problems)

## Install Blender Cascadeur Window Link

Enable **Blender Cascadeur Window Link** in Preferences. In the 3D Viewport, press **N** and choose **BlendCas**. You can customize the tab under **N Panel Name**.

### What you need

Use Windows for docking and sync. Install Cascadeur and Blender or Bforartists on the same PC. Run both as the same Windows user. Check that your Cascadeur license permits FBX export before relying on a round trip.

The workspace and transfer tests covered Blender **4.0 through 4.5**, **5.0 through 5.3** and **Bforartists 5.2.0**. Live Sync is experimental. Use a copy of your project for the first test.

### Set up both applications

1. Download **Blender-Cascadeur-Window-Link-2.4.2.zip** from the project's dist folder. Leave it zipped. GitHub's green Code button downloads the entire repository, which Blender cannot install as this add-on.
2. In Blender, open **Edit > Preferences > Add-ons**. Disable any previous version first. Choose **Install** in Blender 4.0 or 4.1, or **Install from Disk** in the menu on newer versions. Select the ZIP and enable the add-on.
3. Expand the add-on preferences. Check **Cascadeur executable**. The default Windows location is `C:\Program Files\Cascadeur\cascadeur.exe`. Browse to the file if you use another installation.
4. Open Cascadeur once and close it. Leave **Cascadeur commands folder** blank and click **Install Connector** in the add-on preferences. Windows setup installs for your account. Restart Cascadeur if it was open.
5. Click **+** beside the workspace tabs and choose **Cascadeur**. If several windows are open, use **Attach Window** to select the intended scene window.

### Choose where to edit

In the Cascadeur tab header, choose **Docked** to edit inside Blender or **Desktop + Preview** for a resizable desktop editor. The right pane shows a live, read-only view of the same scene. Both modes keep Send, Pull and sync connected.

> **Ready to work** — Look for the Cascadeur tab at the right end of the tab row and the Send and Pull controls in its header. Save your Blender and Cascadeur projects separately.

## Bring back your first take

Try a short motion in a copy of your project. Start in **Manual** mode with a single character, a skinned mesh and its armature. Use the same frame rate in both applications for this exercise.

### Send the character

1. In Blender Object Mode, select the mesh and its armature. Select the armature last so it is active. In **Settings > Blender Export Settings**, turn on **Selected Objects** to keep unrelated objects out of the FBX.
2. Open a disposable scene in Cascadeur. In the **Blender > Cascadeur** section of the **BlendCas** sidebar, choose **Model** for the first transfer. Click **Send** once and wait for the character to appear.
3. Animate a clear change, such as a raised arm over 24 frames. Scrub in Cascadeur to confirm the movement. Save the Cascadeur scene.

### Apply an action in Blender

4. In Blender, make the original armature active again. Under **Cascadeur > Blender**, choose **Export All Objects** for this single-character test. Check that **Blender Import Settings > Import Animation** is enabled.
5. Click **Pull**. The add-on assigns the new action to the matching armature. To review through your scene camera instead, use **Pull & Camera**.
6. Scrub through the motion. Open **Compare Takes** in the sidebar after pulling a second action. The add-on keeps previous takes on this rig.

### Keep only the intended take

Leave **NLA Strips** and **All Actions** off for a single take. To update a character already in Cascadeur, choose **Animation**, select only the armature and click **Send**. Sending the whole scene again can duplicate object names and block export. Save both files separately.

> **Check the result** — The original rig should move without a second character appearing. Pull requires a unique matching animated skeleton. A different skeleton needs retargeting first.

## Work in the Cascadeur tab

The tab contains Cascadeur on the right (70%). The left side splits evenly between the scene camera above and right orthographic view below. Without a camera, the top view starts in front orthographic mode. Drag the dividers to resize.

### Header controls

- **Send** exports Blender objects and animation according to the current FBX settings. To send animation to an existing matching model, select the **Animation** import method in the Blender to Cascadeur section.
- **Pull** imports an action onto the active matching armature. **Pull & Camera** also returns you to the previous workspace for camera review.
- **Camera** returns without an explicit pull. In Auto Sync, leaving the tab can still trigger a transfer. Choose Manual first if you want to leave without importing.
- **Settings** opens the sidebar. When Blender has focus, **N** toggles it and **Ctrl+Shift+F10** returns to the camera. When Cascadeur has focus, its own shortcuts apply.
- **Detach** leaves Cascadeur open on the desktop. **Attach** reconnects in the selected mode.

### Manage windows and takes

In **BlendCas**, choose **Show Desktop Editor** to free a window stuck at pane size. Move it to another monitor or resize it. Switching tabs hides the dock or preview and leaves the desktop editor alone. Restore a minimized editor if the preview pauses.

Use **Import Scene** to bring in scene objects. **Import All Actions** processes the open Cascadeur scenes as takes for the selected rig. **Import All Scenes** brings in their objects. Save a copy before running a batch.

> **Timing** — FBX imports retain the Blender scene frame rate. The add-on adjusts incoming key times to preserve duration. Fractional keys can be expected when the rates differ.

## Choose a sync mode

Window preview shows Cascadeur itself. To update the Blender rig, select its armature in Object Mode and open **Settings > Cascadeur Workspace > Sync**. Start with Manual.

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

Save both projects and detach. Disable the old add-on, install the new ZIP and run **Install Connector** again. Removing the add-on leaves the connector in place. See the packaged README for removal steps.

> **Support** — Report the host version, Cascadeur build, add-on version, sync mode and exact status message. Reproduce with a small test rig before sharing any project files.
