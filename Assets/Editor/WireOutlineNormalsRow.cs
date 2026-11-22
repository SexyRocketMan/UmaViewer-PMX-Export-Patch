using UnityEditor;
using UnityEditor.Events;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.UI;
using TMPro;

/// <summary>
/// Adds the "outline normal set" row to the Model tab's export options, by cloning the wet/dirt row beside it.
///
/// The C# side of this setting has existed since 3.6-dev.3 - `UISettingsModel._outlineNormals`, `EnableOutlineNormals`,
/// and the `ApplySettings` read-back - but no control was ever placed in `Version2.unity`, and an unassigned field is
/// a no-op by design, so the option was reachable only from the command line and the editor menu.
///
/// Run it in batch mode: `Unity.exe -batchmode -quit -projectPath . -executeMethod WireOutlineNormalsRow.Run`.
/// It is idempotent: with the field already assigned it says so and changes nothing.
/// </summary>
public static class WireOutlineNormalsRow
{
    private const string ScenePath = "Assets/Scenes/Version2.unity";
    private const string TemplateMethod = "EnablePmxTextureVariants";
    private const string RowLabel = "Outline normal set (UV4)";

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
        if (field.objectReferenceValue != null)
        {
            Debug.Log("[wire] already wired to " + field.objectReferenceValue.name + "; nothing to do");
            EditorApplication.Exit(0);
            return;
        }

        var template = FindTemplate();
        if (template == null)
        {
            Debug.LogError("[wire] no toggle in the scene calls " + TemplateMethod);
            EditorApplication.Exit(1);
            return;
        }

        var clone = Object.Instantiate(template.gameObject, template.transform.parent);
        clone.name = template.gameObject.name + " (outline normals)";
        clone.transform.SetSiblingIndex(template.transform.GetSiblingIndex() + 1);
        var toggle = clone.GetComponent<Toggle>();
        for (int index = toggle.onValueChanged.GetPersistentEventCount() - 1; index >= 0; index--)
        {
            UnityEventTools.RemovePersistentListener(toggle.onValueChanged, index);
        }
        UnityEventTools.AddBoolPersistentListener(toggle.onValueChanged, model.EnableOutlineNormals,
                                                  Config.Instance != null && Config.Instance.PmxOutlineNormals);
        toggle.SetIsOnWithoutNotify(Config.Instance != null && Config.Instance.PmxOutlineNormals);
        var label = clone.GetComponentInChildren<TMP_Text>(true);
        if (label != null)
        {
            label.text = RowLabel;
        }
        else
        {
            Debug.LogWarning("[wire] the cloned row carries no TMP_Text, so its label is unchanged");
        }

        field.objectReferenceValue = toggle;
        modelObject.ApplyModifiedPropertiesWithoutUndo();
        EditorSceneManager.MarkSceneDirty(scene);
        EditorSceneManager.SaveScene(scene);
        Debug.Log("[wire] added " + clone.name + " calling EnableOutlineNormals, assigned to UISettingsModel._outlineNormals");
        EditorApplication.Exit(0);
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
