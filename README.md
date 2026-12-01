# Uma Viewer — Ultimate Agemasen Edition

A fork of [katboi01/UmaViewer](https://github.com/katboi01/UmaViewer) that focuses on **asset ripping with Blender (via mmd_tools) as the primary target**. Upstream can export models and animations, but the
results either need heavy postprocessing, or are lost on export. 



Maintained on a best-effort basis.

Latest tutorial video: https://www.youtube.com/watch?v=zbzfF3pubjQ
  
## Key differences from upstream / fixes

Jump to: [What each release fixed](#what-each-release-fixed) - [Fork vs og UmaViewer](#fork-vs-og-umaviewer) -
[Installation](#requirementsinstallation) - [Build it yourself](#for-developerscontributors) -
[Command line export](docs/CLI.md) - [Exported bone structure](../UmaViewer-DevTools/docs/BONE_STRUCTURE.md) -
[Audio transcripts](docs/TRANSCRIPTS.md) -
[Blender addon steps](../UmaViewer-DevTools/docs/UMA_ADDON_STEPS.md) -
[FBX export research](../UmaViewer-DevTools/docs/FBX_EXPORT.md) -
[Rigify controller, arm poles](../UmaViewer-DevTools/docs/MMR_CONTROLLER.md) -
[Rigify chains: start here](../UmaViewer-DevTools/docs/RIG_HANDOFF.md) -
[The animator's own rig, described](../UmaViewer-DevTools/docs/COOLCHOU_RIG.md) -
[How this workstream works](../UmaViewer-DevTools/docs/RIG_WORKFLOW.md)

### *Audio transcripts*

- **The sound page now says what you are hearing.** A character voice or a line of story dialogue shows its
  text above the progress bar and next to every clip in the list, and an mp3 exported from there carries the
  line in its ID3 tag - title = the line, artist = the speaker, album = the story, lyrics = the full text.
  That makes a ripped voice clip self-describing once it leaves the viewer.
- The text is the game's own: recorded character voices come from the master database
  (`character_system_text`), story dialogue from the episode's own timeline asset. Nothing extra is
  downloaded, and a clip the game has no line for is exported exactly as before, untagged.
- Story dialogue covers the whole story tree; a clip that one recorded take serves several lines of lists
  them all. [`docs/TRANSCRIPTS.md`](docs/TRANSCRIPTS.md) explains where the text lives, how a clip is joined
  to it, and what is not covered.

### *The Ultimate Agemasen Edition* (v3)

- **Naming scheme for models and motions reworked**: the new name schema contains both the mesh group and the romaji tag and fits in the VMD 15-byte limit. The naming schema can be selected from the model panel via a dropdown.  
  `Unified` is the default and recommended option (supports both seemless motion ripping and Rigify generation via the [Agemasen version](https://github.com/SexyRocketMan/uma_addon_agemasen) of the Uma Addon). Other options provide legacy compatibility (e.g. with the original Uma Addon).
- **Fixed some props and scenes rendering white**: environment texture sets are resolved from the asset database and can be switched from a row in the materials panel
- **Autorecord**: `Auto Record VMD` records a motion with a single click, from start to finish. Saves time on trimmming the clips in Blender. Both looped and one-shot animations supported.
- VMD saving now triggers a save dialog, with descriptive default names, last directory memory. Camera VMDs use the same name as the motion VMD with `_cam` tag.  
- Added an option to export the Uma models in A-pose (compatible with the ripped motions).  
- Bone orientations adjusted to match common mmd practices.  
- Added automatic database search in common locations (the directory list will be expanded as we go)
- Added a baseline for future CLI implementation (batch headless export).  
  
### *The Ultimate Agemasen Edition* (v2)
- **Short english names for exported bones and morphs**, selectable in the settings tab. The og naming for the morphs did not fit in the VMD format's 15-byte name field - morph tracks
  were discarded by mmd_tools on import. With both the options enabled, motions can be imported in blender without a custom translation dictionary (both bone and morph keyframes)
- Full Mini-uma motion export support.

### patch — *PMX Export Patch* (agemasen edition v1)
- Fixed broken geometry on models/scenes with more than 65535 vertices: the exporter wrote 2-byte vertex indices, causing an overflow and corrupting the exported model. Now 4-byte indices are used when needed. No character or prop hits the limit, but several scenes do.
- Fixed missing materials in exported models

# Original readme follows:
Unity application that makes it easy to view assets from Uma Musume: Pretty Derby.

| Version   | Supported |
|-----------|-----------|
| JP (DMM)  | ✅        |
| JP (Steam)| ✅        |
| KR        | ✅        |
| Global    | ✅        |

------------

## ⚠️ 🌍 EN/Global users ⚠️

In UmaViewer, set **WorkMode** to **Default** and **Region** to **Global** in the **'Other'** Settings tab.

Currently only the default work mode is supported - you need to download assets using the Download All button in the game's settings for the viewer to work.

------------

### Requirements/Installation
1. [Uma Musume: Pretty Derby](https://dmg.umamusume.jp/) with full data download is required to run the viewer.
2. Depending on your version and update status, the game stores its data in **different locations**
 - **DMM/Steam Older installations :** C:\Users\*your_username*\AppData\LocalLow\Cygames\umamusume(?)\
 - **DMM/Steam Fresh installations :** ...\*Umamusume installation directory*\Umamusume_Data\Persistent(?)\
 - In any case，confirm your file listing in target folder looks like this
   * Target Folder\
     * **meta**
     * master\
       * **master.mdb**
     * dat\
       - 2A\...
       - 2B\...
       - ...\...
3. Download the most recent UmaViewer.zip file from [Releases](https://github.com/katboi01/UmaViewer/releases/) tab.
4. Extract the archive anywhere, can be extracted over previous version.
5. Run the AgemaViewer.exe. 
6. UmaViewer will try to automatically detect the game data folder.  
   - If it fails or shows an error, go to **Settings → Other → Change DataPath** and manually select target folder.

------------

- For Developers/Contributors
1. [Unity Hub](https://unity3d.com/get-unity/download) with [Unity Engine Version 2022.3.62f1](https://unity.com/releases/editor/archive) is recommended. It should be possible to run it on newer 2022.3.X versions.
1. Clone or download and extract this repository.
1. Import and Open the project in Unity Hub, missing files should be automatically repaired.
1. Open the Assets/Scenes/Version2 scene.
   - note: If there are errors in the console, [JSON .NET For Unity](https://assetstore.unity.com/packages/tools/input-management/json-net-for-unity-11347) may be required

### Features

||||
| ------------ | ------------ | ------------ |
| ✓ - Working | / - Incomplete  | x - Unsupported  |

|||
| ------------ | ------------ |
| Viewing main character models/animations | ✓  |
| Swapping costumes/animations between characters | ✓  |
| Viewing chibi models/animations | ✓  |
| Viewing mob (NPC) models | ✓ |
| Playing facial animations, custom sliders | ✓  |
| Cloth/Hair physics | ✓  |
| Playing Live Audio with Lyrics | ✓  |
| Exporting animations to MMD | ✓  |
| Recording animations (.gif), screenshots | ✓  |
| Viewing Props, Scenery, Live scenes | /  |
| Exporting models | /  |


All characters and animations are supported

<img src="https://user-images.githubusercontent.com/59540382/222418271-a6e4ce82-b3a5-47ba-9fc9-4d85120218ec.png" height="350" />

Mobs / background characters as well

<img src="https://user-images.githubusercontent.com/32562737/219174232-7d0a0eec-8b1c-4571-9c08-8474e06dd3a8.png" height="350" />

Mixing outfits and animations

<img src="https://user-images.githubusercontent.com/59540382/222420757-609e1f77-d762-4b39-a7d0-d1fb2d3b79a3.png" height="350" />

Screenshot and .gif recording

<img src="https://user-images.githubusercontent.com/59540382/222421579-582be5db-5839-4f7c-bf1b-80efc812c4e0.gif" height="350" />

and more

<img src="https://user-images.githubusercontent.com/59540382/222422871-12e80e0b-778b-4f42-b581-5e4af5cd6df9.png" height="350" />

### Also check out:
[UmaChat by kagari](https://github.com/kagari-bi/UmaChat) - model viewer fork that lets you chat with Umas using AI + TTS

### Special Thank to:
MarshmallowAndroid: [UmaMusumeExplorer](https://github.com/MarshmallowAndroid/UmaMusumeExplorer) for acb/awb decoder.
