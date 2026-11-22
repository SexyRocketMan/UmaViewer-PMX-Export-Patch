using UnityEditor;
using UnityEditor.Events;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.UI;
using TMPro;

/// <summary>
/// Adds the "outline normal set" row to the Model tab's export options, by cloning the wet/dirt row beside it, and makes
/// sure the row's call actually passes the switch's own state.
///
/// The C# side of this setting has existed since 3.6-dev.3 - `UISettingsModel._outlineNormals`, `EnableOutlineNormals`,
/// and the `ApplySettings` read-back - but no control was ever placed in `Version2.unity`, and an unassigned field is
/// a no-op by design, so the option was reachable only from the command line and the editor menu.
///
/// The argument is the part that is easy to get wrong: `UnityEventTools.AddBoolPersistentListener` registers a
/// **constant** - the handler is called with the value baked in here, whatever the switch is set to - while every other
/// row in this scene uses `PersistentListenerMode.EventDefined` (`m_Mode: 0`), which passes the toggle's own state.
/// Run this script against a scene that already has the row and it rewires that call in place.
///
/// Run it in batch mode: `Unity.exe -batchmode -quit -projectPath . -executeMethod WireOutlineNormalsRow.Run`.
/// It is idempotent: a second run rewires the same call and changes nothing else.
/// </summary>
public static class WireOutlineNormalsRow
{
    private const string ScenePath = "Assets/Scenes/Version2.unity";
    private const string TemplateMethod = "EnablePmxTextureVariants";
    private const string RowLabel = "Outline normal set";

    public static void Run()
    {
        var scene = EditorSceneManager.OpenScene(ScenePath, OpenSceneMode.Single);
        var model = Object.FindFirstObjectByType<UISettingsModel>(FindObjectsInactive.Include);
        if (model == null)
        {
            Debug.LogError("[wire] no UISettingsModel in " + ScenePath);
            EditorApplication.Exit(1);
            return;
        }
        var modelObject = new SerializedObject(model);
        var field = modelObject.FindProperty("_outlineNormals");
        if (field == null)
        {
            Debug.LogError("[wire] UISettingsModel has no _outlineNormals field");
            EditorApplication.Exit(1);
            return;
        }

        var toggle = field.objectReferenceValue as Toggle;
        if (toggle == null)
        {
            toggle = BuildRow();
            if (toggle == null)
            {
                EditorApplication.Exit(1);
                return;
            }
            field.objectReferenceValue = toggle;
            Debug.Log("[wire] added " + toggle.name + ", assigned to UISettingsModel._outlineNormals");
        }
        else
        {
            Debug.Log("[wire] the row is already there (" + toggle.name + "); rewriting its call");
        }

        // Every listener goes, then one dynamic one goes on: the handler must receive the switch's own state, not a
        // constant this script happened to know.
        for (int index = toggle.onValueChanged.GetPersistentEventCount() - 1; index >= 0; index--)
        {
            UnityEventTools.RemovePersistentListener(toggle.onValueChanged, index);
        }
        UnityEventTools.AddPersistentListener(toggle.onValueChanged, model.EnableOutlineNormals);
        var wanted = Config.Instance == null || Config.Instance.PmxOutlineNormals;
        toggle.SetIsOnWithoutNotify(wanted);
        var call = new SerializedObject(toggle).FindProperty("onValueChanged.m_PersistentCalls.m_Calls");
        var mode = call.arraySize == 1
            ? call.GetArrayElementAtIndex(0).FindPropertyRelative("m_Mode").intValue
            : -1;
        if (mode != 0)
        {
            Debug.LogError("[wire] the call is not event-defined (m_Mode " + mode + "): the switch would do nothing");
            EditorApplication.Exit(1);
            return;
        }

        modelObject.ApplyModifiedPropertiesWithoutUndo();
        EditorSceneManager.MarkSceneDirty(scene);
        EditorSceneManager.SaveScene(scene);
        Debug.Log("[wire] " + toggle.name + " calls EnableOutlineNormals with its own state (m_Mode 0, starts "
                  + (wanted ? "on" : "off") + ")");
        EditorApplication.Exit(0);
    }

    /// <summary>The row itself: a copy of the toggle whose onValueChanged calls the wet/dirt handler.</summary>
    private static Toggle BuildRow()
    {
        var template = FindTemplate();
        if (template == null)
        {
            Debug.LogError("[wire] no toggle in the scene calls " + TemplateMethod);
            return null;
        }
        var clone = Object.Instantiate(template.gameObject, template.transform.parent);
        clone.name = template.gameObject.name + " (outline normals)";
        clone.transform.SetSiblingIndex(template.transform.GetSiblingIndex() + 1);
        var toggle = clone.GetComponent<Toggle>();
        for (int index = toggle.onValueChanged.GetPersistentEventCount() - 1; index >= 0; index--)
        {
            UnityEventTools.RemovePersistentListener(toggle.onValueChanged, index);
        }
        var label = clone.GetComponentInChildren<TMP_Text>(true);
        if (label != null)
        {
            label.text = RowLabel;
        }
        else
        {
            Debug.LogWarning("[wire] the cloned row carries no TMP_Text, so its label is unchanged");
        }
        return toggle;
    }

    /// <summary>The toggle whose onValueChanged calls the wet/dirt handler - the row this one sits beside.</summary>
    private static Toggle FindTemplate()
    {
        foreach (var toggle in Object.FindObjectsByType<Toggle>(FindObjectsInactive.Include, FindObjectsSortMode.None))
        {
            var value = new SerializedObject(toggle).FindProperty("onValueChanged.m_PersistentCalls.m_Calls");
            for (int index = 0; index < value.arraySize; index++)
            {
                if (value.GetArrayElementAtIndex(index).FindPropertyRelative("m_MethodName").stringValue == TemplateMethod)
                {
                    return toggle;
                }
            }
        }
        return null;
    }
}
