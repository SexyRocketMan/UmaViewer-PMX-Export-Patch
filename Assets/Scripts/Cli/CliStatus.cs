using UnityEngine;

/// <summary>
/// The only thing a command line run draws: one line saying what it is doing.
///
/// The viewer's own loading panel cannot serve this - `UmaCliBootstrap.MakeHeadless` disables every canvas so a run has
/// nothing to look at, which is why the window used to sit on the splash screen with no sign of life. This draws through
/// IMGUI instead, which needs no canvas, no camera and no font asset, and is therefore visible on top of a window whose
/// canvases are all off. It is drawn after every camera, so nothing the run renders into a texture (a screenshot, a
/// preview thumbnail) can contain it.
/// </summary>
public static class CliStatus
{
    /// <summary>What to draw. Empty hides the overlay.</summary>
    public static string Text = "";

    /// <summary>A progress fraction for the bar, 0 when the run has nothing to count.</summary>
    public static float Progress;

    /// <summary>Set by the driver whose `OnGUI` draws this.</summary>
    public static void Set(string text, float progress = 0f)
    {
        Text = text ?? "";
        Progress = Mathf.Clamp01(progress);
    }

    public static void Clear()
    {
        Text = "";
        Progress = 0f;
    }

    /// <summary>Draws the line, if there is one. Called from the driver's `OnGUI`.</summary>
    public static void Draw()
    {
        if (string.IsNullOrEmpty(Text)) return;
        const float width = 760f;
        var box = new Rect(12f, 12f, width, 58f);
        var previous = GUI.color;
        GUI.color = new Color(0f, 0f, 0f, 0.78f);
        GUI.DrawTexture(box, Texture2D.whiteTexture);
        GUI.color = previous;

        var style = new GUIStyle(GUI.skin.label)
        {
            fontSize = 15,
            alignment = TextAnchor.MiddleLeft,
            wordWrap = false,
            normal = { textColor = new Color(0.94f, 0.94f, 0.94f) }
        };
        GUI.Label(new Rect(box.x + 10f, box.y + 8f, box.width - 20f, 22f), Text, style);

        if (Progress > 0f)
        {
            var track = new Rect(box.x + 10f, box.y + 36f, box.width - 20f, 6f);
            GUI.color = new Color(1f, 1f, 1f, 0.22f);
            GUI.DrawTexture(track, Texture2D.whiteTexture);
            GUI.color = new Color(0.55f, 0.85f, 1f, 0.95f);
            GUI.DrawTexture(new Rect(track.x, track.y, track.width * Progress, track.height), Texture2D.whiteTexture);
            GUI.color = previous;
        }
    }
}
