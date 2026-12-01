using System;
using System.Collections;
using System.IO;
#if !UNITY_ANDROID || UNITY_EDITOR
using SFB;
#endif
using uGIF;
using UnityEngine;
using UnityEngine.Rendering.PostProcessing;
using Image = uGIF.Image;

public class Screenshot : MonoBehaviour
{
    public static Screenshot Instance;
    bool recording = false;

    static UISettingsAnimation AnimationSettings => UmaViewerUI.Instance.AnimationSettings;
    static UISettingsScreenshot ScreenshotSettings => UmaViewerUI.Instance.ScreenshotSettings;

    private void Awake()
    {
        Instance = this;
    }

    /// <summary>
    /// Where a recording coroutine runs.
    ///
    /// A coroutine dies with its GameObject, and these used to run on this component - which lives inside
    /// the UI tree that the **Hide UI** button switches off (it toggles the `UI` object above everything,
    /// its own ancestor). Hiding the UI mid-recording therefore stopped the loop where it stood: no more
    /// frames were written, `recording` stayed true and the button stayed disabled, so every later press
    /// returned immediately. That is the reported "Record PNG Sequence stops working after using Hide UI".
    /// `ViewerMain` is a root object that nothing hides.
    /// </summary>
    private MonoBehaviour Host => UmaViewerMain.Instance != null ? UmaViewerMain.Instance : this;

    public static void TakeScreenshot()
    {
        var camera = GetActiveCamera();
        int width = ScreenshotSettings.Width;
        int height = ScreenshotSettings.Height;
        width = width == -1 ? Screen.width : width;
        height = height == -1 ? Screen.height : height;
        var image = GrabFrame(camera, width, height, ScreenshotSettings.Transparent);

        // the same default folder the sequence recorder offers, so the two land side by side
        string fileDirectory = DefaultSequenceFolder() + "/";

        string fileName = fileDirectory + string.Format("UmaViewer_{0}", DateTime.Now.ToString("yyyy-MM-dd_HH-mm-ss-fff"));
        byte[] pngShot = ImageConversion.EncodeToPNG(image);
        Directory.CreateDirectory(fileDirectory);
        //fixes "/../" in path
        var fullpath = Path.GetFullPath($"{fileName}.png");
        File.WriteAllBytes(fullpath, pngShot);
        UmaViewerUI.Instance.ShowMessage($"Screenshot saved: {fullpath}", UIMessageType.Success);
        Destroy(image);
    }

    public void BeginRecordGif()
    {
        if (recording || UmaViewerBuilder.Instance.CurrentUMAContainer == null) return;
        recording = true;
        ScreenshotSettings.GifButton.interactable = false;
        Host.StartCoroutine(RecordGif(ScreenshotSettings.GifWidth, ScreenshotSettings.GifHeight, ScreenshotSettings.GifTransparent, 10)); //(int)UmaViewerUI.Instance.GifQuality.value));
    }

    private IEnumerator RecordGif(int width, int height, bool transparent, int quality)
    {
        var camera = GetActiveCamera();
        var ppLayer = camera.GetComponent<PostProcessLayer>();
        bool oldPpState = ppLayer.enabled;
        ppLayer.enabled = false;

        try
        {
            var uma = UmaViewerBuilder.Instance.CurrentUMAContainer;
            var animator = uma.UmaAnimator;
            if (animator == null) yield break;

            int frame = 0;
            var animeClip = uma.OverrideController["clip_2"];
            if (animeClip == null)
            {
                UmaViewerUI.Instance.ShowMessage("No motion is loaded, so there is no clip to record", UIMessageType.Warning);
                yield break;
            }
            var clipLength = animeClip.length;
            var frameRate = animeClip.frameRate;
            var clipFrameCount = Mathf.RoundToInt(clipLength * frameRate);

            Host.StartCoroutine(CaptureToGIFCustom.Instance.Encode(frameRate, quality));

            AnimationSettings.ChangeSpeed(0);
            AnimationSettings.ChangeProgress(0);
            yield return new WaitForSeconds(1); //wait for dynamicBone to settle;

            while (frame < clipFrameCount)
            {
                AnimationSettings.ChangeProgress((float)frame / clipFrameCount);
                yield return new WaitForEndOfFrame();
                var tex = GrabFrame(camera, width, height, transparent);
                CaptureToGIFCustom.Instance.Frames.Add(new Image(tex));
                Destroy(tex);
                frame++;
            }

            CaptureToGIFCustom.Instance.stop = true;
        }
        finally
        {
            // whatever happened - finished, cancelled, or a clip that turned out to be null - the recorder
            // has to end up usable again. `recording` left true makes every later press a no-op, which is
            // what "the button stopped working" looks like.
            recording = false;
            AnimationSettings.ChangeProgress(0);
            AnimationSettings.ChangeSpeed(1);
            ppLayer.enabled = oldPpState;
            ScreenshotSettings.GifButton.interactable = true;
        }
    }

    public void BeginRecordImageSequence()
    {
        if (recording || UmaViewerBuilder.Instance.CurrentUMAContainer == null) return;

        string parent = PickSequenceFolder();
        if (string.IsNullOrEmpty(parent)) return; // cancelled in the dialog

        recording = true;
        var label = SequenceLabel;
        if (label != null) label.text = "Recording...";
        ScreenshotSettings.SequenceButton.interactable = false;
        Host.StartCoroutine(RecordSequence(parent, ScreenshotSettings.GifWidth, ScreenshotSettings.GifHeight, ScreenshotSettings.GifTransparent, 10, ScreenshotSettings.GifFPS)); //(int)UmaViewerUI.Instance.GifQuality.value));
    }

    /// <summary>
    /// The button's caption. The lookup includes inactive objects on purpose: this button lives inside the
    /// UI tree that "Hide UI" switches off, and `GetComponentInChildren` skips inactive children by default -
    /// so a plain lookup returned null mid-recording, the label write threw, and the coroutine died there.
    /// </summary>
    private static TMPro.TextMeshProUGUI SequenceLabel =>
        ScreenshotSettings.SequenceButton.GetComponentInChildren<TMPro.TextMeshProUGUI>(true);

    /// <summary>
    /// Where the frames go by default: the Screenshots folder beside the app, as before.
    /// </summary>
    private static string DefaultSequenceFolder()
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        return Path.Combine(Application.persistentDataPath, "Screenshots");
#else
        return Path.GetFullPath(Path.Combine(Application.dataPath, "..", "Screenshots"));
#endif
    }

    /// <summary>
    /// Asks which folder the sequence should go in, the way the VMD button asks where the motion should go,
    /// and remembers the answer for the next run (`Config.LastSequenceFolder`). Returns "" when the dialog
    /// was cancelled, which is not a failure.
    /// </summary>
    private static string PickSequenceFolder()
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        return DefaultSequenceFolder(); // no folder browser on device; keep writing beside the app
#else
        var picked = StandaloneFileBrowser.OpenFolderPanel("Save the PNG sequence in",
            Config.Instance.SequenceSaveFolder(DefaultSequenceFolder()), false);
        if (picked == null || picked.Length == 0 || string.IsNullOrEmpty(picked[0]))
        {
            UmaViewerUI.Instance.ShowMessage("PNG sequence cancelled", UIMessageType.Warning);
            return "";
        }
        Config.Instance.RememberSequenceFolder(picked[0]);
        return picked[0];
#endif
    }

    private IEnumerator RecordSequence(string parentFolder, int width, int height, bool transparent, int quality, int frameRateOverride = -1)
    {
        // a folder of its own inside the one that was picked, so a second recording never overwrites the
        // first and the frames of one take stay together
        string folderName = string.Format("UmaViewer_{0}", DateTime.Now.ToString("yyyy-MM-dd_HH-mm-ss-fff"));
        string fileDirectory = Path.Combine(parentFolder, folderName);
        Directory.CreateDirectory(fileDirectory);

        var camera = GetActiveCamera();
        var ppLayer = camera.GetComponent<PostProcessLayer>();
        bool oldPpState = ppLayer.enabled;
        ppLayer.enabled = false;

        string saved = null;
        try
        {
            var uma = UmaViewerBuilder.Instance.CurrentUMAContainer;
            var animator = uma.UmaAnimator;
            if (animator == null) yield break;

            var animeClip = uma.OverrideController["clip_2"];
            if (animeClip == null)
            {
                UmaViewerUI.Instance.ShowMessage("No motion is loaded, so there is no clip to record", UIMessageType.Warning);
                yield break;
            }

            var clipLength = animeClip.length;
            var frameRate = animeClip.frameRate;
            var clipFrameCount = Mathf.RoundToInt(clipLength * (frameRateOverride == -1 ? frameRate : frameRateOverride));
            var maxNameLength = clipFrameCount.ToString().Length + 1;

            AnimationSettings.ChangeSpeed(0);
            AnimationSettings.ChangeProgress(0);
            yield return new WaitForSeconds(1); //wait for dynamicBone to settle;

            int frame = 0;
            while (frame < clipFrameCount)
            {
                AnimationSettings.ChangeProgress((float)frame / clipFrameCount);
                yield return new WaitForEndOfFrame();
                var tex = GrabFrame(camera, width, height, transparent);
                var bytes = tex.EncodeToPNG();

                var fileName = $"{fileDirectory}/{frame.ToString().PadLeft(maxNameLength, '0')}.png";
                File.WriteAllBytes(fileName, bytes);

                Destroy(tex);
                frame++;
            }

            saved = fileDirectory;
        }
        finally
        {
            recording = false;
            AnimationSettings.ChangeProgress(0);
            AnimationSettings.ChangeSpeed(1);
            ppLayer.enabled = oldPpState;
            ScreenshotSettings.SequenceButton.interactable = true;
            var label = SequenceLabel;
            if (label != null) label.text = "Record PNG Sequence";
        }

        if (!string.IsNullOrEmpty(saved))
        {
            UmaViewerUI.Instance.ShowMessage($"PNG Sequence saved: {saved}", UIMessageType.Success);
        }
    }

    public static Texture2D GrabFrame(Camera cam, int width, int height, bool transparent = true)
    {
        var dimensions = GetResolution(width, height);
        width = dimensions.x;
        height = dimensions.y;

        int oldMask = cam.cullingMask;
        var oldClearFlags = cam.clearFlags;
        Color oldBG = cam.backgroundColor;

        cam.cullingMask = ~LayerMask.GetMask("UI");
        if (transparent)
        {
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color32(0, 0, 0, 0);
        }

        var tex_color = new Texture2D(width, height, TextureFormat.ARGB32, false);
        int aaLevel = QualitySettings.antiAliasing == 0? 1 : QualitySettings.antiAliasing; //RT uses '1' for no antialiasing
        var render_texture = RenderTexture.GetTemporary(width, height, 24, RenderTextureFormat.ARGB32,RenderTextureReadWrite.Default, aaLevel);
        var grab_area = new Rect(0, 0, width, height);

        RenderTexture.active = render_texture;
        cam.targetTexture = render_texture;

        cam.Render();
        tex_color.ReadPixels(grab_area, 0, 0);
        tex_color.Apply();

        cam.clearFlags = oldClearFlags;
        cam.cullingMask = oldMask;
        cam.backgroundColor = oldBG;
        cam.targetTexture = null;
        RenderTexture.active = null;
        RenderTexture.ReleaseTemporary(render_texture);

        return tex_color;
    }

    private static Camera GetActiveCamera()
    {
        //sometimes animation camera gameobject is enabled even when camera component is disabled
        return UmaViewerBuilder.Instance.AnimationCamera.isActiveAndEnabled ? UmaViewerBuilder.Instance.AnimationCamera : Camera.main;
    }

    public static Vector2Int GetResolution(int width, int height)
    {
        if (width == 0 && height == 0)
        {
            width = Screen.width;
            height = Screen.height;
        }
        else if (width == 0)
        {
            float ratio = (float)Screen.width / (float)Screen.height;
            width = Mathf.RoundToInt((float)height * ratio);
        }
        else if (height == 0)
        {
            float ratio = (float)Screen.height / (float)Screen.width;
            height = Mathf.RoundToInt((float)width * ratio);
        }
        return new Vector2Int(width, height);
    }
}