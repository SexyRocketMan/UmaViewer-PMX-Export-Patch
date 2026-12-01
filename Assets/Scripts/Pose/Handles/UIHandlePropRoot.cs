using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// The handle that moves a loaded prop as one object: it targets the container the prefab was instantiated
/// under, so a drag moves the prop and everything it is made of.
///
/// It exists because the transform gizmo has no notion of what a poseable thing is - <see cref="UIHandle"/>
/// is the only thing it can select (the camera's `selectionMask` is the `UIHandle` layer and nothing else).
/// A character has had these since pose mode shipped (<see cref="UIHandleCharacterRoot"/>); a prop never got
/// one, so pose mode had nothing to grab.
///
/// Unlike the character root, this handle lives at the scene root, so it carries no line renderer: that
/// draws towards `Target.parent`, and a prop container has no parent.
/// </summary>
public class UIHandlePropRoot : UIHandle
{
    /// <summary> The handles of the prop's own bones, so "Reset All Parts" can put them back. </summary>
    public List<UIHandle> ChildHandles = new List<UIHandle>();

    public static UIHandlePropRoot CreateAsChild(UmaContainerProp owner)
    {
        var handle = new GameObject(owner.name + "_Handle").AddComponent<UIHandlePropRoot>();
        handle.transform.parent = owner.transform;
        handle.transform.localPosition = Vector3.zero;
        handle.transform.localScale = Vector3.one;
        handle.Target = owner.transform;
        // Teal, not the character root's red: both can be on screen at once, and two identical markers
        // would leave the user guessing which one moves the prop. Scale matches the character root's.
        handle.Init(owner.gameObject).SetColor(new Color(0.2f, 0.75f, 0.85f)).SetScale(0.8f);
        return handle;
    }

    public override UIHandle Init(GameObject owner)
    {
        base.Init(owner);

        Popup.AddButton("Reset All",        TransformResetAll);
        Popup.AddButton("Reset Position",   TransformResetPosition);
        Popup.AddButton("Reset Rotation",   TransformResetRotation);
        Popup.AddButton("Reset Scale",      TransformResetScale);
        Popup.AddButton("Reset All Parts",  TransformResetAllChildren);

        return this;
    }

    /// <summary> Puts every bone back where the prop was loaded with, as one undo step. </summary>
    public void TransformResetAllChildren()
    {
        List<HandleManager.RuntimeGizmoUndoData> datas = new List<HandleManager.RuntimeGizmoUndoData>();

        for (int i = 0; i < ChildHandles.Count; i++)
        {
            var handle = ChildHandles[i];
            if (handle == null || handle.Target == null) continue;
            var bone = handle.Target;

            var undoData = new HandleManager.RuntimeGizmoUndoData();
            undoData.OldPosition = new SerializableTransform(bone, Space.World);
            handle.TransformReset();
            undoData.NewPosition = bone;

            datas.Add(undoData);
        }

        if (datas.Count > 0)
        {
            HandleManager.RegisterRuntimeGizmoUndoActions.Invoke(datas);
        }
    }
}
