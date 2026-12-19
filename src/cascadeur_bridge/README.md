# Blender Cascadeur Window Link 2.5.3

A local GPL-3.0 fork of [Aron Nemeth's Cascadeur Bridge](https://github.com/arcsikex/cascadeur_bridge).

Use the real Cascadeur interface in a dedicated Blender workspace. Its viewport,
rigging/animation tools, menus and timeline remain native Cascadeur controls.
Compact Blender header buttons provide animation exchange and a return to the
camera. The N sidebar stays closed by default to give Cascadeur more space.

## Install

1. In Blender 4.0 or newer, disable the previous version if enabled.
2. Open **Edit > Preferences > Add-ons**, choose **Install...** (Blender 4.0/4.1)
   or **Install from Disk** in its menu (newer versions), and select
   `Blender-Cascadeur-Window-Link-2.5.3.zip`. Enable **Blender Cascadeur Window Link**.
3. In its preferences, set the Cascadeur executable. The standard Windows path
   `C:\Program Files\Cascadeur\cascadeur.exe` is detected automatically.
4. Start Cascadeur once, close it, then click **Install Connector** in preferences.
   On Windows leave the commands folder blank for per-user setup.
5. Click **+** beside Blender's workspace tabs, then click **Cascadeur** at the
   bottom of the regular menu. This immediately creates/reopens the workspace
   and starts or attaches Cascadeur. **N > BlendCas > Cascadeur Workspace > Open Workspace**
   provides the same action.

The regular Blender workspace categories remain available. No Cascadeur submenu
or application template is installed. Upgrading removes the unchanged template
owned by version 2.0.2; user-customized copies are preserved. Disabling the add-on
restores Blender's original workspace + action.

Window docking and the optional sync modes require Windows.
Compatibility checks cover one patch release per minor series: registration,
workspace creation/reuse, the direct + menu, real animated FBX export/import,
legacy/slotted action assignment, FPS conversion and cleanup. Live docking and
Cascadeur command exchange have separate recorded coverage in the project
validation report. Future Blender releases require renewed checks.
The existing FBX bridge remains available on other systems; live docking does not.

## Connector setup

On Windows, **Install Connector** adds `%LOCALAPPDATA%\CascadeurBlenderLink\python`
to Cascadeur's per-user `Python.Path`. It checks the command files and port,
preserves existing paths and `ScriptsDir`, and stores backups under
`%LOCALAPPDATA%\CascadeurBlenderLink`. A missing or outdated connector also
shows the setup button under **+** and in **BlendCas**. Restart Cascadeur if
it was running during installation. Tested with Cascadeur 2026.2.2.

If you already use custom scripts, **Cascadeur commands folder** can point to
the active `python/commands` directory. This overrides per-user setup. Select
**Commands > Reload scripts** in Cascadeur for this type of installation.
To undo per-user setup, close Cascadeur and remove the `CascadeurBlenderLink\python` entry from
`Python.Path` in `%LOCALAPPDATA%\Nekki Limited\Cascadeur\settings.json`.
The command package lives in the CascadeurBlenderLink folder under `python\cascadeur_bridge`.

## Send a character and review a take

After updating, run **Install Connector** again and restart Cascadeur. Use a copy of your project and an empty Cascadeur scene. Choose **Manual** in **BlendCas > Animation Sync**.

1. In Object Mode, select the bound meshes and select their armature last. Open **Character > Details > Check Character** to inspect a temporary FBX locally. **Send Character** also runs this check.
2. Click **Send Character** once. Only the selected rig and meshes are sent. Wait for the destination name, then animate in Cascadeur.
3. Keep the original rig active. Click **Pull Take** to add a new action. After a second pull, use **Compare Takes** to switch between A and B. **Cancel** restores the action active before comparison.

Direct return needs a verified scene and compatible joint transforms. If constraints, drivers or a changed skeleton block it, use **Import Scene** for a separate copy. **Send for Cascadeur Only** (**Send One Way** in a narrow sidebar) explicitly skips direct return. If you pulled from the wrong tab, switch back to the sent scene and retry. Detaching or reloading clears the pairing. **Transfer Options** contains the independent manual FBX, batch and GLB commands. The header **Send** and **Pull** use those manual settings.

## Choose where to edit

Use the Cascadeur tab header or **N > BlendCas** to change modes on Windows.
The add-on preferences also let you choose a mode before opening the tab.

- **Docked** (default) puts the editable window in Blender. It follows the pane
  size even if you use the Windows taskbar to open Cascadeur again.
- **Desktop + Preview** restores the resizable editor. Move it to another monitor
  or resize it alongside Blender. The right pane shows a live, read-only view of
  the same Cascadeur window. Edit in the desktop window. Switching tabs hides only
  the preview. Minimized windows may stop updating until restored.
- **Show Desktop Editor** switches an attached session to Desktop + Preview and
  brings the same editor forward. Switch back to **Docked** to edit inside Blender.
  Detaching from preview leaves the desktop window where you put it.

Both modes keep Send, Pull and the selected sync mode connected. Window preview
uses Windows Desktop Window Manager and shows the main window only. To see poses
on the Blender rig itself, use Live Sync or Pull. Save each project's files separately.

## Animate and review

On first opening or attaching, the add-on arranges the Cascadeur tab into three
views. Cascadeur gets the right 70% at full height, including its own timeline.
The upper left shows the scene camera with overlays and camera locking off.
Without a scene camera, this pane starts in front orthographic view. The lower
left uses right orthographic view to check silhouettes and foot placement.

The layout replaces the old editors on the Cascadeur tab only. Blender's
timeline, asset shelf, Outliner and Properties remain available in Main or
Layout. Drag the dividers to resize the views. The add-on keeps your changes
on subsequent opens. Save the blend file with its UI layout to retain them.
Use **+ > Cascadeur** to initialize the layout on a previously saved workspace tab.
For changing poses in the two Blender views, use Pull or enable Live Sync.

- In Docked mode click inside Cascadeur to use its mouse controls, shortcuts and tools.
- **+ > Cascadeur** adds a dedicated tab at the right end of the workspace row.
  Your Main or Layout tab keeps its own viewport. Opening Cascadeur again reuses
  its tab and attached session. The first open moves an older workspace tab to the end.
- Click another app to keep working beside Cascadeur. The dock stays visible wherever
  Blender or Bforartists is visible. Other windows can cover it normally.
- Switch to another workspace or minimize the host to hide the dock. Return to
  the **Cascadeur** tab to bring it back.
- Use the header's **Send**, **Pull**, **Pull & Camera**, and **Camera** buttons
  without opening the N sidebar. They appear before Blender's usual controls.
- **Settings** toggles the N sidebar for transfer options, scene import, and batch
  import. Closing it gives that space back to Cascadeur. The Blender toolbar and
  tool settings strip also start hidden in this workspace.
- If Cascadeur has focus, click **Settings** in Blender's header to toggle the
  sidebar; pressing N inside Cascadeur belongs to Cascadeur's own shortcuts.
- **Pull & Camera** applies animation to the selected Blender armature
  and returns to the previous workspace in camera view.
- **Blender Camera** returns without transferring. In Blender, the same
  action is available with **Ctrl+Shift+F10**. Cascadeur keeps its own shortcuts
  while its interface has focus; this is not a system-wide hotkey.
- **Detach** restores Cascadeur's ordinary desktop window and leaves its scene open.

For a matching-rig workflow, send the Blender character/armature to Cascadeur,
animate it there, select that same Blender armature, and import its action.
An unrelated skeleton requires retargeting. The add-on rejects an ambiguous or
missing matching rig rather than assigning animation to an arbitrary armature.
Previous takes and all successfully imported batch takes remain saved actions.
For characters already in Cascadeur, select **Animation** and send the armature
only. Sending the whole scene again can create duplicate names and block export.

Imports keep Blender's camera scene FPS and convert incoming key times to preserve
seconds. The default additional animation offset is zero. Different frame rates
can produce fractional key times; the original animation is not overwritten.

## Animation sync

Run **Install Connector** after upgrading and restart Cascadeur.
Select the matching Blender armature in Object Mode. Attach the
Cascadeur window and choose **BlendCas > Animation Sync**. The choice
lasts for the current attachment. Use **N > BlendCas** in other 3D views.

| Mode | What happens |
| --- | --- |
| Manual (default) | Use Send and Pull for individual FBX transfers. |
| Auto Sync | Leaving the Cascadeur workspace requests one action from the current Cascadeur scene. The previous action stays saved. Pull & Camera skips the duplicate request. |
| Live Sync (Preview) | Cascadeur streams joint positions and rotations to Blender. Choose which playhead leads. Use Pull to store the take or Manual to discard the temporary pose. |

Auto Sync pulls even if nothing changed. It needs the same selected rig and
Blender scene throughout the transfer. A busy transfer or changed target can
stop sync. Check the sidebar for a reason before re-enabling it.

Live Sync is experimental. Use a scratch scene, matching frame rates, the default
FBX axes and an unconstrained deform rig with unique matching joint names. Set
**Frame offset** to the Blender frame corresponding to Cascadeur frame zero.
Scrub within the animation range. The preview requests up to ten samples per
second while Cascadeur processes idle events. It can pause during interaction.
It does not stream scale, retarget animation or edit Cascadeur poses. Send
remains explicit. Stop the preview before editing the rig or rendering. Saving,
starting a transfer, detaching or changing targets ends the preview. Save the
Cascadeur project independently.

Live Sync and Send / Pull were exercised on a 58-bone character in Cascadeur
2026.2.2 at 30 fps. Verify your own rig before production use.

## Take review and capture

Run Check Live Rig in Manual mode. The rig needs a fixed object transform and
static parents for Live Sync. Pause playback before switching the timeline leader.
Use the linked buttons when Blender leads. Live preview retries an interrupted
connection up to three times on the same scene and rig.

Use Record, Stop and Save Take for sampled poses. Gaps can occur during playback.
Use Bake Range at matching FPS for every frame. Save Take before detaching or
closing the file. In Manual, Compare Takes lets you switch A/B and Keep or Cancel.
GLB exchanges models only. Optional named camera and prop previews are temporary
and excluded from recorded actions. Use FBX to send animation.

## How the workspace works

Cascadeur remains a separate running application. In Docked mode, the add-on removes
its outer window frame and positions its live interface over the workspace's
main viewport. Blender's tabs, header, sidebar and other editors remain accessible.
Window placement follows layout changes and monitor scaling. The dock sits just
above its host window. Floating Cascadeur tools and dialogs can still open separately.

The applications share the desktop through window docking. Scene contents and
camera settings remain independent. Cascadeur must run locally in the same desktop
session. Save animation edits in Cascadeur separately from the Blender `.blend`.

While docked, a small local recovery process runs using Blender's bundled Python.
It restores Cascadeur's frame and window placement if Blender exits unexpectedly,
then stops. It does not use the network, close Cascadeur, or run when detached.
The original archive and the pre-workspace source backup remain in this project.

## Troubleshooting

- **No window found:** open Cascadeur, confirm its executable path, then use
  **Attach Window**. With several Cascadeur windows, select the intended main window.
- **Transfer does not start:** click **Install Connector** and restart Cascadeur.
  A custom commands path must match Cascadeur's active scripts directory.
- **Transfer stalls:** use **Cancel Transfer**. The Blender-side exchange has a
  configurable timeout and never waits synchronously for socket input.
- **Rig does not match:** send the same source rig to Cascadeur first or retarget
  the animation before import.
- **Another window/dialog is in front:** finish that dialog or return to Blender.
  Use **Detach** for a completely ordinary Cascadeur desktop window.
- **Very small workspace:** enlarge the main viewport or collapse other editors.
  Cascadeur's own minimum interface size still applies.

See the [Blender Cascadeur Window Link manual](https://github.com/Axleonex/Blender-Cascadeur-Window-Link/blob/main/docs/USER-MANUAL.md) for setup and troubleshooting.
The original project's documentation is preserved in `UPSTREAM_README.md`.
