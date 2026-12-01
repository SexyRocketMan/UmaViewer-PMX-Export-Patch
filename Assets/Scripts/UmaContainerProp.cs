using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using UnityEngine;
using static SerializableBone;

public class UmaContainerProp : UmaContainer
{
    /// <summary>
    /// Texture sets of this prop/scene, when any of its materials shipped without a texture
    /// (see <see cref="UmaEnvTextureSet"/>). Null when every material was already textured.
    /// </summary>
    public UmaEnvTextureSet TextureSet { get; private set; }

    public void LoadProp(UmaDatabaseEntry entry, Transform SetParent = null)
    {
        var go = entry.Get<GameObject>();
        var prop = Instantiate(go, SetParent ? SetParent : this.transform);

        // Environment materials often carry no texture at all - the game assigns one of several
        // texture sets at runtime. Without this they render flat white.
        TextureSet = UmaEnvTextureSet.Attach(prop, entry.Name);

        /*
        foreach (Renderer r in prop.GetComponentsInChildren<Renderer>())
        {
            foreach (Material m in r.sharedMaterials)
            {
                //Shaders can be differentiated by checking m.shader.name
                m.shader = Shader.Find("Unlit/Transparent Cutout");
            }
        }
        */
    }

    /// <summary> The handle that moves the prop as one object, once <see cref="SetupPropHandles"/> has run. </summary>
    public UIHandlePropRoot HandleRoot { get; private set; }

    /// <summary>
    /// Gives the loaded prop the handles pose mode needs: one for the object, one per bone of its own rig.
    ///
    /// A prop is not a character with a different mesh - it is a single skinned renderer on a little rig of
    /// its own, whose bones are named for what they move ("a book's `Cover_L`/`Cover_R`, the pages
    /// `Page0_0`/`page0_1`, a prop's `Frag1_C_00`..."). The skins are therefore the bone list: walking the
    /// transform tree instead would hand out handles for mesh nodes, locators and colliders, and would miss
    /// nothing the skins name. Measured over 45 props of the `prop` family, that is 1 bone for most of them
    /// (a single `Root`, which is the whole object) and 9 to 14 for the ones with parts.
    ///
    /// Only props get this. Scenes load through the same container, but selecting a scene would make the
    /// gizmo outline and walk every renderer in it, and a scene is not something a pose arranges.
    /// </summary>
    public void SetupPropHandles()
    {
        var root = UIHandlePropRoot.CreateAsChild(this);

        foreach (var bone in PropBones())
        {
            root.ChildHandles.Add(
                UIHandleBone.CreateAsChild(bone, new List<BoneTags>() { BoneTags.Prop })
                            .SetColor(new Color(0.95f, 0.55f, 0.15f))
                            // fingers are 0.25 and dynamic bones 0.15; a prop's parts are smaller than a
                            // body's joints, and there can be fourteen of them
                            .SetScale(0.3f)
                            .WithLineRenderer());
        }

        HandleRoot = root;
        Debug.Log($"[pose] prop '{name}': 1 handle + {root.ChildHandles.Count} bone handle(s)");
    }

    /// <summary>
    /// Every transform the prop's own skins name, once each, in the order the skins list them (parents first).
    /// A bone no skin names is not one a drag could visibly move, so it is left out.
    /// </summary>
    private List<Transform> PropBones()
    {
        var seen = new HashSet<Transform>();
        var bones = new List<Transform>();

        foreach (var skin in GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            if (!skin) continue;
            foreach (var bone in skin.bones)
            {
                if (!bone || !seen.Add(bone)) continue;
                bones.Add(bone);
            }
        }

        return bones;
    }
}
