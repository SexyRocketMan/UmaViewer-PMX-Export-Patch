using Gallop;
using RootMotion;
using RootMotion.Dynamics;
using RootMotion.FinalIK;
using System;
using System.Collections.Generic;
using System.Data;
using System.IO;
using System.Linq;
using UnityEngine;
using static SerializableBone;

public class UmaContainerCharacter : UmaContainer
{
    public CharaEntry CharaEntry;
    public DataRow CharaData;
    public GameObject Body;
    public GameObject Tail;
    public GameObject Head;
    public GameObject Hair;

    public TextureList TailTextures = new TextureList();

    [Header("Animator")]
    public Animator UmaAnimator;
    public AnimatorOverrideController OverrideController;
    public Animator UmaFaceAnimator;
    public AnimatorOverrideController FaceOverrideController;
    public bool isAnimatorControl;

    [Header("Body")]
    public GameObject UpBodyBone;
    public Vector3 UpBodyPosition;
    public Quaternion UpBodyRotation;
    public Dictionary<Transform, (Vector3 pos, Quaternion rot)> InitBoneTransform;
    /// <summary>The same rest pose as <see cref="InitBoneTransform"/>, in local space, for putting bones back. The
    /// world table cannot be written back: it is captured before <see cref="UmaViewerBuilder"/> scales the character
    /// to their height, so restoring it puts every bone at its unscaled position. A local transform is immune to that.</summary>
    public Dictionary<Transform, (Vector3 pos, Quaternion rot)> InitBoneLocal;

    [Header("Face")]
    public FaceDrivenKeyTarget FaceDrivenKeyTarget;
    public FaceEmotionKeyTarget FaceEmotionKeyTarget;
    public FaceOverrideData FaceOverrideData;
    public GameObject HeadBone;
    public Transform TrackTarget;
    public float EyeHeight;
    public bool EnableEyeTracking = false;
    public Material FaceMaterial;

    [Header("Cheek")]
    public Texture CheekTex_0;
    public Texture CheekTex_1;
    public Texture CheekTex_2;

    [Header("Manga")]
    public List<GameObject> LeftMangaObject = new List<GameObject>();
    public List<GameObject> RightMangaObject = new List<GameObject>();

    [Header("Tear")]
    public GameObject StaticTear_L;
    public GameObject StaticTear_R;
    public GameObject TearPrefab_0;
    public GameObject TearPrefab_1;
    public List<TearController> TearControllers = new List<TearController>();

    [Header("Generic")]
    public bool IsGeneric = false;
    public string VarCostumeIdShort, VarCostumeIdLong, VarSkin, VarHeight, VarSocks, VarBust;
    public TextureList GenericBodyTextures = new TextureList();

    [Header("Mini")]
    public bool IsMini = false;
    public TextureList MiniHeadTextures = new TextureList();

    [Header("Mob")]
    public bool IsMob = false;
    public DataRow MobDressColor;
    public DataRow MobHeadColor;
    public TextureList MobHeadTextures = new TextureList();

    [Header("Physics")]
    public bool EnablePhysics = true;
    public List<CySpringDataContainer> cySpringDataContainers;
    public GameObject PhysicsContainer;
    public float BodyScale = 1;

    private BipedIK IK;
    private List<Transform> _humanoidBones;
    private UIHandleCharacterRoot handleRoot;

    private List<UmaDatabaseEntry> LoadedAssets = new List<UmaDatabaseEntry>();

    public class TextureList
    {
        public class TextureSource
        {
            public Texture2D Texture;
            public UmaDatabaseEntry Entry;
            public bool Used = false;

            public TextureSource(Texture2D texture, UmaDatabaseEntry entry)
            {
                Texture = texture;
                Entry = entry;
            }
        }

        private List<TextureSource> _list = new List<TextureSource>();

        public Texture2D Load(Func<Texture2D, bool> predicate)
        {
            var entry = _list.FirstOrDefault(t => predicate(t.Texture));
            if (entry == null)
            {
                Debug.LogWarning("Texture not found");
                return null;
            }
            entry.Used = true;
            return entry.Texture;
        }

        public Texture2D LoadLast(Func<Texture2D, bool> predicate)
        {
            var entry = _list.LastOrDefault(t => predicate(t.Texture));
            entry.Used = true;
            return entry.Texture;
        }

        public Texture2D Load(int index)
        {
            var entry = _list[index];
            entry.Used = true;
            return entry.Texture;
        }

        public void Add(Texture2D texture, UmaDatabaseEntry entry)
        {
            _list.Add(new TextureSource(texture, entry));
        }

        public IEnumerable<UmaDatabaseEntry> GetLoadedAssets()
        {
            return _list.Select(t=>t.Entry).Distinct();
        }
    }

    public void Initialize(bool smile)
    {
        TrackTarget = new GameObject("TrackTarget").transform;
        TrackTarget.SetParent(transform);
        TrackTarget.position = HeadBone.transform.TransformPoint(0, 0, 10);

        UpBodyPosition = UpBodyBone.transform.localPosition;
        UpBodyRotation = UpBodyBone.transform.localRotation;

        //Models must be merged before handling extra morphs
        if (FaceDrivenKeyTarget && smile)
            FaceDrivenKeyTarget.ChangeMorphWeight(FaceDrivenKeyTarget.MouthMorphs[3], 1);

        CreateIK();
    }

    public void MergeModel()
    {
        if (!Body) return;
        var bodySkinnedMeshRenderer = Body.GetComponentInChildren<SkinnedMeshRenderer>();
        var bodyBones = bodySkinnedMeshRenderer.bones.ToDictionary(bone => bone.name, bone => bone.transform);
        List<Transform> emptyBones = new List<Transform>();
        emptyBones.Add(Body.transform.Find("Position/Hip/Tail_Ctrl"));
        while (Body.transform.childCount > 0)
        {
            Body.transform.GetChild(0).SetParent(transform);
        }
        Body.SetActive(false); //for debugging

        //MergeHead
        if (Head)
        {
            var headskins = Head.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            foreach (SkinnedMeshRenderer headskin in headskins)
            {
                MergeBone(headskin, bodyBones, ref emptyBones);
            }
            var eyes = new GameObject("Eyes");
            eyes.transform.SetParent(transform);
            while (Head.transform.childCount > 0)
            {
                var child = Head.transform.GetChild(0);
                child.SetParent(child.name.Contains("info") ? eyes.transform : transform);
            }
            Head.SetActive(false); //for debugging
        }

        //MergeHair
        if (IsMini && Hair)
        {
            var hairskin = Hair.GetComponentInChildren<SkinnedMeshRenderer>();
            MergeBone(hairskin, bodyBones, ref emptyBones);
            while (Hair.transform.childCount > 0)
            {
                var child = Hair.transform.GetChild(0);
                child.SetParent(transform);
            }
            Hair.SetActive(false); //for debugging
        }

        //MergeTail
        if (Tail)
        {
            var tailskin = Tail.GetComponentInChildren<SkinnedMeshRenderer>();
            MergeBone(tailskin, bodyBones, ref emptyBones);
            while (Tail.transform.childCount > 0)
            {
                var child = Tail.transform.GetChild(0);
                child.SetParent(transform);
            }
            Tail.SetActive(false); //for debugging
        }


        emptyBones.ForEach(a => { if (a) Destroy(a.gameObject); });

        //MergeAvatar
        UmaAnimator = gameObject.AddComponent<Animator>();
        UmaAnimator.avatar = AvatarBuilder.BuildGenericAvatar(gameObject, gameObject.name);
        OverrideController = Instantiate(UmaViewerBuilder.Instance.OverrideController);
        UmaAnimator.runtimeAnimatorController = OverrideController;

        //Materials
        Renderers = gameObject.GetComponentsInChildren<Renderer>().ToList();
        foreach (var rend in Renderers)
        {
            for (int i = 0; i < rend.sharedMaterials.Length; i++)
            {
                Material mat = rend.sharedMaterials[i];

                var matHlp = Materials.FirstOrDefault(m => m.Mat == mat);
                if (matHlp == null)
                {
                    matHlp = new MaterialHelper()
                    {
                        Mat = mat,
                        Renderers = new Dictionary<Renderer, List<int>>(),
                        Toggle = Instantiate(UI.UmaContainerTogglePrefab, UI.ModelSettings.MaterialsList.content)
                    };
                    matHlp.Toggle.Name = mat.name;
                    matHlp.Toggle.Toggle.onValueChanged.AddListener((value) => { Debug.Log("e"); matHlp.ToggleMaterials(value); });
                    Materials.Add(matHlp);
                }

                if (!matHlp.Renderers.ContainsKey(rend))
                {
                    matHlp.Renderers.Add(rend, new List<int> { i });
                }
                else
                {
                    matHlp.Renderers[rend].Add(i);
                }
            }
        }

        InitBoneTransform = new Dictionary<Transform, (Vector3 pos, Quaternion rot)>();
        // The same pose in *local* space, which is the form a restore has to use: this capture runs before SetHeight()
        // scales the "Position" node, and a world transform written back afterwards ignores that scale. See UpBodyReset().
        InitBoneLocal = new Dictionary<Transform, (Vector3 pos, Quaternion rot)>();
        foreach (var bone in bodySkinnedMeshRenderer.bones)
        {
            InitBoneTransform[bone] = (bone.position, bone.rotation);
            InitBoneLocal[bone] = (bone.localPosition, bone.localRotation);
        }

        // ... and the bones the rig puts *between* a skinned bone and the character root: the control bones
        // (UpBody_Ctrl, Waist, the IK targets), which are not skinned so nothing above captured them, and
        // ResetBodyPose() restores this table and nothing else. Measured on a dance clip: the hip's world yaw was
        // 0.0 degrees while the spine's was 93.9 - the turn sits on a control bone between them, so it went into
        // every recorded key as a constant yaw of the upper body.
        foreach (var bone in bodySkinnedMeshRenderer.bones)
        {
            for (var node = bone.parent; node != null && node != transform; node = node.parent)
            {
                if (InitBoneTransform.ContainsKey(node)) continue;
                InitBoneTransform[node] = (node.position, node.rotation);
                InitBoneLocal[node] = (node.localPosition, node.localRotation);
            }
        }
    }

    public void MergeHairModel()
    {
        if (!Head || !Hair) return;

        var bodyBones = Head.GetComponentInChildren<SkinnedMeshRenderer>().bones.ToDictionary(bone => bone.name, bone => bone.transform);
        List<Transform> emptyBones = new List<Transform>();

        var headHolder = Head.GetComponent<AssetHolder>();
        var hairHolder = Hair.GetComponent<AssetHolder>();

        headHolder._assetTable.list.AddRange(hairHolder._assetTable.list);
        headHolder._assetTableValue.list.AddRange(hairHolder._assetTableValue.list);

        //MergeHair
        var hairskins = Hair.GetComponentsInChildren<SkinnedMeshRenderer>();
        foreach (SkinnedMeshRenderer hairskin in hairskins)
        {
            hairskin.gameObject.transform.SetParent(Head.transform);
            MergeBone(hairskin, bodyBones, ref emptyBones);
        }
        Hair.gameObject.SetActive(false);

        emptyBones.ForEach(a => { if (a) Destroy(a.gameObject); });
    }

    public void SetHeight(int scale = 0)
    {
        if (scale == 0)
        {
            BodyScale = 1;
        }
        else if (scale == -1)
        {
            BodyScale = (Convert.ToInt32(CharaData[IsMob ? "chara_height" : "scale"]) / 160.7529f);
        }
        else
        {
            BodyScale = (scale / 160.7529f);
        }
        transform.Find("Position").localScale = new Vector3(BodyScale, BodyScale, BodyScale);
    }

    public void MergeBone(SkinnedMeshRenderer from, Dictionary<string, Transform> targetBones, ref List<Transform> emptyBones)
    {
        if(targetBones.TryGetValue(from.rootBone.name, out Transform rootbone))
        {
            from.rootBone = rootbone;
            Transform[] tmpBone = new Transform[from.bones.Length];
            for (int i = 0; i < tmpBone.Length; i++)
            {
                if (targetBones.TryGetValue(from.bones[i].name, out Transform targetbone))
                {
                    tmpBone[i] = targetbone;
                    from.bones[i].position = targetbone.position;
                    while (from.bones[i].transform.childCount > 0)
                    {
                        from.bones[i].transform.GetChild(0).SetParent(targetbone);
                    }
                    emptyBones.Add(from.bones[i]);
                }
                else
                {
                    tmpBone[i] = from.bones[i];
                }
            }
            from.bones = tmpBone;
        };
    }

    /// <summary>The attach prefabs this character is wearing, so they can be taken off again.</summary>
    private readonly List<GameObject> accessories = new List<GameObject>();

    public IReadOnlyList<GameObject> Accessories => accessories;

    /// <summary>
    /// Wears one of the game's `3d/chara/attach/...` prefabs: nail polish, bandages, that kind of thing. Its bone list is
    /// a **copy of the character rig** at that character's rest pose with the accessory geometry skinned to it, so the job
    /// is a retarget onto the character's own bones by name - what <see cref="MergeBone"/> does for hair - and the
    /// accessory then follows the animation. Bones the character does not have (the bust chains, the `Wrist_*_Pole` and
    /// `Wrist_*_Target` nodes) keep their own position.
    /// </summary>
    public GameObject AttachAccessory(GameObject accessory)
    {
        if (accessory == null) return null;

        var targetBones = new Dictionary<string, Transform>();
        foreach (var bone in GetComponentsInChildren<Transform>(true))
        {
            if (!targetBones.ContainsKey(bone.name)) targetBones.Add(bone.name, bone);
        }

        var emptyBones = new List<Transform>();
        var skins = accessory.GetComponentsInChildren<SkinnedMeshRenderer>(true);

        // Captured before the retarget, because afterwards there is no way to tell which nodes came from the prefab.
        // `keeps` is the closure of what has to survive whatever the bones do: renderer and collider nodes, and every
        // ancestor of one.
        var prefabNodes = new List<Transform>(accessory.GetComponentsInChildren<Transform>(true));
        var keeps = new HashSet<Transform>();
        MarkKeptNodes(accessory.transform, keeps);

        int merged = 0;
        // every name the skins deform with, before the retarget replaces them
        var skinBoneNames = new List<string>();
        // names the character has no bone for: those weights keep the prefab's own rest position, which is the one
        // way an attachment can look half attached
        var unmatched = new List<string>();
        foreach (var skin in skins)
        {
            foreach (var bone in skin.bones)
            {
                if (!bone) continue;
                if (!skinBoneNames.Contains(bone.name)) skinBoneNames.Add(bone.name);
                if (!targetBones.ContainsKey(bone.name) && !unmatched.Contains(bone.name))
                    unmatched.Add(bone.name);
            }
        }

        // Retarget by bone name, always. Deciding otherwise first means measuring the prefab's rig against this
        // character's, and every such measurement is pose-dependent: this character is animated, so its bones are
        // wherever the clip put them while the prefab's are at rest. A plain attach prefab then reads as "its own
        // space" as soon as the idle moves an arm. A prefab whose bones do not match matches nothing, and is reported.
        foreach (var skin in skins)
        {
            int matchedHere = RetargetBones(skin, targetBones, ref emptyBones);
            if (matchedHere > 0) merged++;
            else Debug.LogWarning($"[attach] '{accessory.name}' shares no bone name with this character "
                                  + $"(skin rooted at '{(skin.rootBone ? skin.rootBone.name : "")}'); it keeps its own rig");
        }

        // What the prefab carries but nothing points at once its skins follow this character: its copies of the bust
        // chains, the animator's IK pole/target nodes, the leftover chain roots. Left in, the exporter reports them as
        // extra bones - nine of them on attach 1048.
        var stillUsed = new HashSet<Transform>();
        foreach (var skin in skins)
        {
            if (skin.rootBone) stillUsed.Add(skin.rootBone);
            foreach (var bone in skin.bones) if (bone) stillUsed.Add(bone);
        }
        var dead = prefabNodes.Where(node => node && !keeps.Contains(node) && !stillUsed.Contains(node)).ToList();

        // Where it hangs. A retargeted attach follows the character from here; anything whose skins could not be
        // retargeted (a toonprop's rig is a *flattened* copy of the right arm rooted at its own `Root`, not a character
        // rig) is a held object and hangs off the joint the game names for exactly that - Hand_Attach_R/L.
        Transform anchor = null;
        if (merged == 0)
        {
            bool left = skinBoneNames.Any(n => n.EndsWith("_L", StringComparison.Ordinal));
            bool right = skinBoneNames.Any(n => n.EndsWith("_R", StringComparison.Ordinal));
            string side = left && !right ? "_L" : "_R";
            foreach (string candidate in new[] { "Hand_Attach" + side, "Wrist" + side,
                                                 "Hand_Attach_R", "Hand_Attach_L", "Wrist_R", "Wrist_L" })
            {
                if (targetBones.TryGetValue(candidate, out anchor) && anchor) break;
            }
        }

        // under the node the body hangs off, so the character's height scale reaches any unskinned part too
        Transform holder = transform.Find("Position") ?? transform;
        accessory.transform.SetParent(anchor != null ? anchor : holder, false);
        accessory.transform.localPosition = Vector3.zero;
        accessory.transform.localRotation = Quaternion.identity;

        // DestroyImmediate, not Destroy: the released bones have to be gone before anything measures this character,
        // and a deferred Destroy leaves them alive until the end of the frame. An attach exported 500 bones instead of
        // 425 - the prefab's whole rig came along as duplicate names.
        foreach (var bone in emptyBones) if (bone) DestroyImmediate(bone.gameObject);
        foreach (var node in dead)
        {
            if (!node) continue;
            // never take a node that still carries a bone some skin points at (a bone this character has no
            // counterpart for keeps its own rest position, and its parent may be prefab scaffolding)
            if (node.GetComponentsInChildren<Transform>(true).Any(t => stillUsed.Contains(t))) continue;
            DestroyImmediate(node.gameObject);
        }
        accessories.Add(accessory);
        // where it ended up, in the world units the export uses: a retarget can plausibly place the geometry in the
        // wrong spot without failing
        Bounds? placed = null;
        foreach (var renderer in accessory.GetComponentsInChildren<Renderer>(true))
        {
            if (!placed.HasValue) { placed = renderer.bounds; continue; }
            var union = placed.Value;
            union.Encapsulate(renderer.bounds);
            placed = union;
        }
        Debug.Log($"[attach] '{accessory.name}' on {name}: {skins.Length} skin(s), {merged} retargeted, "
                  + $"{emptyBones.Count} prefab bone(s) released, "
                  + $"{(accessory.GetComponentsInChildren<Renderer>(true).Length)} renderer(s)"
                  + (unmatched.Count > 0
                      ? $", {unmatched.Count} bone(s) with no counterpart here: "
                        + string.Join(", ", unmatched.Take(8)) + (unmatched.Count > 8 ? " ..." : "")
                      : ", every bone matched")
                  + (placed.HasValue
                      ? $", placed at ({placed.Value.center.x:F2},{placed.Value.center.y:F2},{placed.Value.center.z:F2}) "
                        + $"size ({placed.Value.size.x:F2},{placed.Value.size.y:F2},{placed.Value.size.z:F2})"
                      : ", nothing to place (no renderer)")
                  + (anchor != null
                      ? $", hanging off {anchor.name} at ({anchor.position.x:F2},{anchor.position.y:F2},{anchor.position.z:F2})"
                      : ", retargeted onto the character")
                  + (anchor != null && placed.HasValue
                      ? $", {Vector3.Distance(placed.Value.center, anchor.position):F2} from that joint"
                      : ""));
        return accessory;
    }

    /// <summary>Takes every attachment back off.</summary>
    public void ClearAccessories()
    {
        foreach (var accessory in accessories) if (accessory) Destroy(accessory);
        accessories.Clear();
    }

    /// <summary>Takes one attachment back off (the panel's toggle-off path).</summary>
    public bool DetachAccessory(GameObject accessory)
    {
        if (!accessory) return false;
        accessories.Remove(accessory);
        Destroy(accessory);
        return true;
    }

    /// <summary>The worn attachment with that prefab name, or null.</summary>
    public GameObject Accessory(string accessoryName)
    {
        return accessories.FirstOrDefault(a => a && a.name == accessoryName);
    }

    /// <summary>
    /// Retargets one skin's deform bones onto this character by name, and reports how many matched. <see cref="MergeBone"/>
    /// is the same operation but refuses when the skin's root bone is not one this character has - right for hair, wrong
    /// for a toon prop, whose own `Root` is just the prefab's container. Bones with no counterpart are left alone.
    /// </summary>
    private static int RetargetBones(SkinnedMeshRenderer skin, Dictionary<string, Transform> targetBones,
                                     ref List<Transform> emptyBones)
    {
        Transform[] bones = skin.bones;
        int matched = 0;
        for (int i = 0; i < bones.Length; i++)
        {
            Transform bone = bones[i];
            if (!bone) continue;
            if (!targetBones.TryGetValue(bone.name, out Transform target) || !target) continue;

            bones[i] = target;
            matched++;
            // keep whatever hung below the prefab's copy of this bone (the rest of its chain) under the character's
            while (bone.childCount > 0) bone.GetChild(0).SetParent(target);
            emptyBones.Add(bone);
        }
        skin.bones = bones;

        if (skin.rootBone && targetBones.TryGetValue(skin.rootBone.name, out Transform root) && root)
            skin.rootBone = root;
        else if (matched > 0 && skin.rootBone)
        {
            // the root it was bound to is not ours; the first matched bone is the closest honest root
            skin.rootBone = bones.Length > 0 && bones[0] ? bones[0] : skin.rootBone;
        }
        return matched;
    }

    /// <summary>The nodes of a prefab that must survive a retarget: those carrying a renderer or a collider, and every
    /// ancestor of one. The rest is rig, which the retarget takes over or leaves behind as dead weight in an export.</summary>
    private static bool MarkKeptNodes(Transform node, HashSet<Transform> keeps)
    {
        bool keepsSomething = node.GetComponent<Renderer>() != null || node.GetComponent<Collider>() != null;
        for (int i = 0; i < node.childCount; i++) keepsSomething |= MarkKeptNodes(node.GetChild(i), keeps);
        if (keepsSomething) keeps.Add(node);
        return keepsSomething;
    }

    public void LoadPhysics()
    {
        cySpringDataContainers = new List<CySpringDataContainer>(PhysicsContainer.GetComponentsInChildren<CySpringDataContainer>());
        var bones = new Dictionary<string, Transform>();
        foreach (var bone in GetComponentsInChildren<Transform>())
        {
            if (!bones.ContainsKey(bone.name))
                bones.Add(bone.name, bone);
        }

        var colliders = new Dictionary<string, Transform>();

        for (int i = 0; i < cySpringDataContainers.Count; i++)
        {
            colliders = UmaUtility.MergeDictionaries(colliders, cySpringDataContainers[i].InitiallizeCollider(bones));
        }

        for (int i = 0; i < cySpringDataContainers.Count; i++)
        {
            cySpringDataContainers[i].InitializePhysics(bones, colliders);
        }
    }

    public void SetDynamicBoneEnable(bool isOn)
    {
        if (IsMini) return;
        EnablePhysics = isOn;
        foreach (CySpringDataContainer cySpring in cySpringDataContainers)
        {
            cySpring.EnablePhysics(isOn);
        }
    }

    public void ResetDynamicBone()
    {
        if (IsMini) return;
        foreach (CySpringDataContainer cySpring in cySpringDataContainers)
        {
            cySpring.ResetPhysics();
        }
    }

    public void SetEyeTracking(bool isOn)
    {
        EnableEyeTracking = isOn;
    }

    /// <summary>
    /// The look-at solve, switched off for the duration of a caller's sampling and put back afterwards.
    /// <see cref="EnableEyeTracking"/> gates the solve but only takes effect on this component's next <c>FixedUpdate</c>,
    /// so a caller that samples the pose it is looking at *now* - the vmd recorder - would capture the solved pose on
    /// its first frame, and <c>CloseRecordedLoop</c> copies that frame onto the last one. ModelExporter switches the same
    /// flag off before it writes a model; this is the recorder's half of that rule.
    /// </summary>
    public IDisposable SuspendLookAt()
    {
        bool previous = EnableEyeTracking;
        EnableEyeTracking = false;
        if (IK != null) IK.enabled = false;
        return new LookAtScope(this, previous);
    }

    /// <summary>Puts the setting back when the caller's sampling is over; see <see cref="SuspendLookAt"/>.</summary>
    sealed class LookAtScope : IDisposable
    {
        readonly UmaContainerCharacter _container;
        readonly bool _eyeTracking;
        bool _disposed;

        public LookAtScope(UmaContainerCharacter container, bool eyeTracking)
        {
            _container = container;
            _eyeTracking = eyeTracking;
        }

        public void Dispose()
        {
            if (_disposed) return;
            _disposed = true;
            // the component's own FixedUpdate re-enables the solver once the flag is back, so restoring the flag is
            // the whole job - whether or not this container ever had an IK created
            if (_container != null) _container.EnableEyeTracking = _eyeTracking;
        }
    }

    public void SetFaceOverrideData(bool isOn)
    {
        FaceOverrideData?.SetEnable(isOn);
    }

    /// <summary>The game's wet maps are named after the dry map they replace ("..._diff_wet").</summary>
    private const string WetSuffix = "_wet";

    /// <summary>Every wet texture in the database, by asset name. Built once and shared by all characters.</summary>
    private static Dictionary<string, UmaDatabaseEntry> _wetTextures;

    /// <summary>The maps a wet swap replaced, so switching back puts the original objects back.</summary>
    private readonly List<(Material Material, string Property, Texture Dry)> _dryTextures =
        new List<(Material, string, Texture)>();

    /// <summary>Whether this character currently wears the rain texture set.</summary>
    public bool IsWetLook { get; private set; }

    /// <summary>
    /// The rain look: the game swaps a character's maps for a separately shipped wet set when a race is rained on. The
    /// wet textures are assets named after the dry map ("tex_bdy1001_00_diff" -> "tex_bdy1001_00_diff_wet") while the dry
    /// ones live inside the part prefabs, so every texture slot of every material is asked whether a wet twin exists.
    /// Minis and the few costumes without a wet set stay dry.
    ///
    /// <para><b>Once asked, this character owns private copies of its materials.</b> The swap walks <c>renderer.materials</c>,
    /// which instantiates copies on first touch, so the facial driven keys (bound to the <i>shared</i> material when the
    /// model loaded) and the material panels no longer see what renders: a morph that swaps a face texture does nothing
    /// visible until the rain look is switched off. The copies stay even when nothing was swapped, so "asked once" is the
    /// trigger, not "is wet"; editing the shared materials instead would repaint every character that shares them.</para>
    /// </summary>
    public bool SetWetLook(bool wet)
    {
        if (wet == IsWetLook) return IsWetLook;

        if (!wet)
        {
            foreach (var (material, property, dry) in _dryTextures)
            {
                if (material) material.SetTexture(property, dry);
            }

            int restored = _dryTextures.Count;
            _dryTextures.Clear();
            IsWetLook = false;
            Debug.Log($"[Wet] {restored} map(s) back to the dry set");
            return IsWetLook;
        }

        var wetTextures = WetTextureEntries();
        // Ask before touching a renderer: reading renderer.materials below instantiates private copies, and a mini or a
        // costume with no wet set would pay that for every material to learn it had no work to do.
        if (wetTextures.Count == 0)
        {
            Debug.Log("[Wet] the database carries no wet textures at all, staying dry");
            return IsWetLook;
        }

        int swapped = 0;

        foreach (var renderer in GetComponentsInChildren<Renderer>(true))
        {
            foreach (var material in renderer.materials)
            {
                if (!material) continue;

                foreach (var property in material.GetTexturePropertyNames())
                {
                    var dry = material.GetTexture(property);
                    if (!dry) continue;
                    if (!wetTextures.TryGetValue(dry.name + WetSuffix, out UmaDatabaseEntry entry)) continue;

                    var texture = entry.GetAll<Texture2D>().FirstOrDefault();
                    if (!texture) continue;

                    _dryTextures.Add((material, property, dry));
                    material.SetTexture(property, texture);
                    swapped++;
                }
            }
        }

        IsWetLook = swapped > 0;
        Debug.Log(swapped > 0
            ? $"[Wet] {swapped} map(s) swapped for the wet set"
            : "[Wet] this model ships no wet textures, staying dry");
        return IsWetLook;
    }

    private static Dictionary<string, UmaDatabaseEntry> WetTextureEntries()
    {
        if (_wetTextures != null) return _wetTextures;

        _wetTextures = new Dictionary<string, UmaDatabaseEntry>(StringComparer.Ordinal);
        var main = UmaViewerMain.Instance;
        if (main == null || main.AbChara == null) return _wetTextures;

        foreach (var entry in main.AbChara)
        {
            if (entry == null || !entry.Name.EndsWith(WetSuffix, StringComparison.Ordinal)) continue;
            if (!entry.Name.Contains("/textures/")) continue;
            _wetTextures[entry.Name.Substring(entry.Name.LastIndexOf('/') + 1)] = entry;
        }

        Debug.Log($"[Wet] {_wetTextures.Count} wet texture(s) available");
        return _wetTextures;
    }

    private void FixedUpdate()
    {
        if (IsMini) return;

        if (TrackTarget && EnableEyeTracking && !isAnimatorControl)
        {
            if (IK && !IK.enabled)
            {
                IK.enabled = true;
            }

            var finalRotation = FaceDrivenKeyTarget.GetEyeTrackRotation(TrackTarget.transform.position);
            FaceDrivenKeyTarget.SetEyeTrack(finalRotation);

            var cam = Camera.main;
            //LookAt Camera
            TrackTarget.position = Vector3.Lerp(TrackTarget.position, cam.transform.position, Time.fixedDeltaTime * 3);
        }
        else
        {
            if (IK && IK.enabled)
            {
                IK.enabled = false;
            }
        }

        if (isAnimatorControl)
        {
            FaceDrivenKeyTarget.ProcessLocator();
        }

        if (FaceMaterial)
        {
            if (isAnimatorControl)
            {
                FaceMaterial.SetVector("_FaceForward", Vector3.zero);
                FaceMaterial.SetVector("_FaceUp", Vector3.zero);
                FaceMaterial.SetVector("_FaceCenterPos", Vector3.zero);

            }
            else
            {
                //Used to calculate facial shadows
                FaceMaterial.SetVector("_FaceForward", HeadBone.transform.forward);
                FaceMaterial.SetVector("_FaceUp", HeadBone.transform.up);
                FaceMaterial.SetVector("_FaceCenterPos", HeadBone.transform.position);
            }
            FaceMaterial.SetMatrix("_faceShadowHeadMat", HeadBone.transform.worldToLocalMatrix);
        }

        TearControllers.ForEach(a => a.UpdateOffset());

        //Apply UV Animation

        if(HeadShaderEffectData != null)
        {
            HeadShaderEffectData.updateUV(Time.fixedDeltaTime);
        }

        if(BodyShaderEffectData != null)
        {
            BodyShaderEffectData.updateUV(Time.fixedDeltaTime);
        }
    }

    public void UpBodyReset()
    {
        if (!UpBodyBone) return;
        // Prefer the rest table, which now holds this bone: UpBodyPosition/UpBodyRotation are read in Initialize() and
        // so record whatever pose the rig was already in - the idle starts as soon as a character loads and the look-at
        // solve moves this very bone - which puts a session-dependent turn into anything that samples the rig.
        //
        // Applied as a *local* transform: in world space (SetPositionAndRotation) it snapped the bone back to its
        // unscaled position, since the table is captured before SetHeight() scales the rig - the upper body rose by
        // P0 * (1 - BodyScale).
        if (InitBoneLocal != null && InitBoneLocal.TryGetValue(UpBodyBone.transform, out var rest))
        {
            UpBodyBone.transform.localPosition = rest.pos;
            UpBodyBone.transform.localRotation = rest.rot;
            return;
        }
        UpBodyBone.transform.localPosition = UpBodyPosition;
        UpBodyBone.transform.localRotation = UpBodyRotation;
    }

    public void CreateIK()
    {
        if (IsMini) return;
        var container = this;
        var animator = UmaAnimator;
        BipedRagdollReferences r = BipedRagdollReferences.FromAvatar(animator);
        BipedRagdollCreator.Options options = BipedRagdollCreator.AutodetectOptions(r);
        options.spine = true;

        var ik = container.gameObject.AddComponent<BipedIK>();
        ik.references.root = container.transform;
        ik.references.pelvis = r.hips;
        ik.references.spine = new Transform[] { r.spine, r.chest };
        ik.references.leftThigh = r.leftUpperLeg;
        ik.references.leftCalf = r.leftLowerLeg;
        ik.references.leftFoot = r.leftFoot;
        ik.references.rightThigh = r.rightUpperLeg;
        ik.references.rightCalf = r.rightLowerLeg;
        ik.references.rightFoot = r.rightFoot;
        ik.references.leftUpperArm = r.leftUpperArm;
        ik.references.leftForearm = r.leftLowerArm;
        ik.references.leftHand = r.leftHand;
        ik.references.rightUpperArm = r.rightUpperArm;
        ik.references.rightForearm = r.rightLowerArm;
        ik.references.rightHand = r.rightHand;
        ik.references.head = r.head;

        new List<IKSolver>(ik.solvers.ikSolvers).ForEach(i => i.IKPositionWeight = 0);
        new List<IKSolverLimb>(ik.solvers.limbs).ForEach(i => i.IKRotationWeight = 0);
        ik.solvers.lookAt.IKPositionWeight = 1;
        ik.solvers.lookAt.headWeight = 0.8f;
        ik.solvers.lookAt.bodyWeight = 0.25f;
        ik.solvers.lookAt.clampWeightHead = 0.62f;
        ik.solvers.lookAt.target = TrackTarget.transform;
        ik.solvers.lookAt.spineWeightCurve = new AnimationCurve(new Keyframe[2] { new Keyframe(0f, 1f), new Keyframe(1f, 0.3f) });
        IK = ik;
    }

    public FullBodyBipedIK CreatePoseIK()
    {
        var container = this;
        BipedRagdollReferences r = BipedRagdollReferences.FromAvatar(UmaAnimator);
        BipedReferences pr = new BipedReferences();
        var ik = container.gameObject.AddComponent<FullBodyBipedIK>();

        pr.root = r.root;
        pr.pelvis = r.hips;
        pr.spine = new Transform[] { r.spine, r.chest };
        pr.leftThigh = r.leftUpperLeg;
        pr.leftCalf = r.leftLowerLeg;
        pr.leftFoot = r.leftFoot;
        pr.rightThigh = r.rightUpperLeg;
        pr.rightCalf = r.rightLowerLeg;
        pr.rightFoot = r.rightFoot;
        pr.leftUpperArm = r.leftUpperArm;
        pr.leftForearm = r.leftLowerArm;
        pr.leftHand = r.leftHand;
        pr.rightUpperArm = r.rightUpperArm;
        pr.rightForearm = r.rightLowerArm;
        pr.rightHand = r.rightHand;
        pr.head = r.head;
        ik.SetReferences(pr, r.hips);

        foreach (var effector in ik.solver.effectors)
        {
            var handle = handleRoot.ChildHandles.Find(h => h.Owner.transform.parent == effector.bone && (h as UIHandleBone).Tags.Contains(BoneTags.IK));
            if (handle)
            {
                effector.target = handle.Owner.transform;
                effector.positionWeight = 1;
                effector.rotationWeight = 1;
            }
        }

        ik.enabled = false;
        return ik;
    }

    public void LoadTextures(UmaDatabaseEntry entry)
    {
        foreach(Texture2D tex2D in entry.GetAll<Texture2D>())
        {
            if (entry.Name.Contains("/mini/head"))
            {
                MiniHeadTextures.Add(tex2D, entry);
            }
            else if (entry.Name.Contains("/tail/"))
            {
                TailTextures.Add(tex2D, entry);
            }
            else if (entry.Name.Contains("bdy0"))
            {
                GenericBodyTextures.Add(tex2D, entry);
            }
            else if (entry.Name.Contains("_face") || entry.Name.Contains("_hair"))
            {
                if (IsMob)
                    MobHeadTextures.Add(tex2D, entry);
            }
        }
    }

    public void LoadBody(UmaDatabaseEntry entry)
    {
        Body = InstantiateEntry(entry, transform);
        UmaAnimator = Body.GetComponent<Animator>();

        if (IsMini)
        {
            UpBodyBone = Body.transform.Find("Position/Hip").gameObject;
        }
        else
        {
            UpBodyBone = Body.GetComponent<AssetHolder>()._assetTable["upbody_ctrl"] as GameObject;
        }

        if (IsGeneric)
        {
            TextureList textures = GenericBodyTextures;
            string costumeIdShort = VarCostumeIdShort,
                   costumeIdLong = VarCostumeIdLong,
                   height = VarHeight,
                   skin = VarSkin,
                   socks = VarSocks,
                   bust = VarBust;

            foreach (Renderer r in Body.GetComponentsInChildren<Renderer>())
            {
                foreach (Material m in r.materials)
                {
                    m.name = m.name.Replace(" (Instance)", "");
                    string mainTex = "", toonMap = "", tripleMap = "", optionMap = "", zekkenNumberTex = "";

                    if (IsMini)
                    {
                        m.SetTexture("_MainTex", textures.Load(0));
                    }
                    else
                    {

                        if (m.shader.name.Contains("Noline") && m.shader.name.Contains("TSER"))
                        {
                            var s = Builder.ShaderList.Find(a => a.name == m.shader.name.Replace("Noline", "")); //Generic costume shader need to change manually.
                            if (s)
                            {
                                m.shader = s;
                            }
                        }

                        //BodyAlapha's shader need to change manually.


                        //修改(载入通用服装ColorSet相关)
                        if (m.name.Contains("bdy"))
                        {
                            if (m.name.Contains("Alpha"))
                            {
                                m.shader = UmaAssetManager.BodyAlphaShader;
                            }
                            else
                            {

                                var areaTexCandidates = UmaViewerMain.Instance.AbChara.Where(a => a.Name.StartsWith(UmaDatabaseController.BodyPath + $"bdy{costumeIdShort}/textures") && a.Name.EndsWith("area")).ToList();
                                if (areaTexCandidates.Count > 0)
                                {
                                    foreach (var areaEntry in areaTexCandidates)
                                    {
                                        LoadTextures(areaEntry);
                                    }
                                    var defaultAreaTex = GenericBodyTextures.Load(t => t.name.Contains(costumeIdShort) && t.name.EndsWith("0_area"));
                                    if (defaultAreaTex != null)
                                    {
                                        m.SetTexture("_MaskColorTex", defaultAreaTex);
                                    }
                                    if (IsMob)
                                    {
                                        SetMaskColor(m, MobDressColor, true);
                                    }
                                    else
                                    {
                                        ApplyDressColorAndArea(m);
                                    }
                                }
                            }
                        }



                        switch (costumeIdShort.Split('_')[0]) //costume ID
                        {
                            case "0001":
                                switch (r.sharedMaterials.ToList().IndexOf(m))
                                {
                                    case 0:
                                        mainTex = $"tex_bdy{costumeIdShort}_00_waku0_diff";
                                        toonMap = $"tex_bdy{costumeIdShort}_00_waku0_shad_c";
                                        tripleMap = $"tex_bdy{costumeIdShort}_00_waku0_base";
                                        optionMap = $"tex_bdy{costumeIdShort}_00_waku0_ctrl";
                                        break;
                                    case 1:
                                        mainTex = $"tex_bdy{costumeIdShort}_00_{skin}_{bust}_{socks.PadLeft(2, '0')}_diff";
                                        toonMap = $"tex_bdy{costumeIdShort}_00_{skin}_{bust}_{socks.PadLeft(2, '0')}_shad_c";
                                        tripleMap = $"tex_bdy{costumeIdShort}_00_0_{bust}_00_base";
                                        optionMap = $"tex_bdy{costumeIdShort}_00_0_{bust}_00_ctrl";
                                        break;
                                    case 2:
                                        int color = BibPick(Config.Instance != null ? Config.Instance.RaceBibColor : -1, 0, 4);
                                        mainTex = $"tex_bdy0001_00_zekken{color}_{bust}_diff";
                                        toonMap = $"tex_bdy0001_00_zekken{color}_{bust}_shad_c";
                                        tripleMap = $"tex_bdy0001_00_zekken0_{bust}_base";
                                        optionMap = $"tex_bdy0001_00_zekken0_{bust}_ctrl";
                                        break;
                                }

                                zekkenNumberTex = $"tex_bdy0001_00_num{BibPick(Config.Instance != null ? Config.Instance.RaceBibNumber : -1, 1, 18):d2}";
                                break;
                            case "0003":
                                mainTex = $"tex_bdy{costumeIdShort}_00_{skin}_{bust}_diff";
                                toonMap = $"tex_bdy{costumeIdShort}_00_{skin}_{bust}_shad_c";
                                tripleMap = $"tex_bdy{costumeIdShort}_00_0_{bust}_base";
                                optionMap = $"tex_bdy{costumeIdShort}_00_0_{bust}_ctrl";
                                break;
                            case "0006": case "0009": case "0015":
                                mainTex = $"tex_bdy{costumeIdLong}_{skin}_{bust}_{"00"}_diff";
                                toonMap = $"tex_bdy{costumeIdLong}_{skin}_{bust}_{"00"}_shad_c";
                                tripleMap = $"tex_bdy{costumeIdLong}_0_{bust}_00_base";
                                optionMap = $"tex_bdy{costumeIdLong}_0_{bust}_00_ctrl";
                                break;
                            default:
                                mainTex = $"tex_bdy{costumeIdLong}_{skin}_{bust}_diff";
                                toonMap = $"tex_bdy{costumeIdLong}_{skin}_{bust}_shad_c";
                                tripleMap = $"tex_bdy{costumeIdLong}_0_{bust}_base";
                                optionMap = $"tex_bdy{costumeIdLong}_0_{bust}_ctrl";
                                break;
                        }
                        Debug.Log("Looking for texture " + mainTex);
                        m.SetTexture("_MainTex", textures.Load(t => t.name == mainTex));
                        m.SetTexture("_ToonMap", textures.Load(t => t.name == toonMap));
                        m.SetTexture("_TripleMaskMap", textures.Load(t => t.name == tripleMap));
                        m.SetTexture("_OptionMaskMap", textures.Load(t => t.name == optionMap));

                        if (!string.IsNullOrEmpty(zekkenNumberTex))
                            m.SetTexture("_ZekkenNumberTex", textures.Load(t => t.name == zekkenNumberTex));
                    }
                }
            }
        }
        else
        {
            foreach (Renderer r in Body.GetComponentsInChildren<Renderer>())
            {
                foreach (Material m in r.sharedMaterials)
                {
                    //BodyAlapha's shader need to change manually.
                    if (m.name.Contains("bdy") && m.name.Contains("Alpha"))
                    {
                        m.shader = UmaAssetManager.BodyAlphaShader;
                    }
                }
            }
        }

        var assetholder = Body.GetComponent<AssetHolder>();
        if (assetholder)
        {
            BodyShaderEffectData = assetholder._assetTable["chara_shader_effect"] as CharaShaderEffectData;
            if (BodyShaderEffectData)
            {
                BodyShaderEffectData.Initialize();
            }
        }
    }

    public void LoadHead(UmaDatabaseEntry entry)
    {
        var textures = MobHeadTextures;
        GameObject head = InstantiateEntry(entry, transform);
        Head = head;

        AssetTable table = null;
        if (!IsMini)
        {
            table = Head.GetComponent<AssetHolder>()._assetTable;
        }

        //Some setting for Head
        EnableEyeTracking = UI.ModelSettings.EnableEyeTracking;
        // Said out loud, because this is the state a recording's reference pose is built in: with it on, a recorded
        // motion can carry the look-at solve (see docs/CLI.md). One line per model load, so the log states which
        // build and which setting a take was made under.
        Debug.Log($"[Uma] look-at at load: {(EnableEyeTracking ? "on" : "off")} "
                  + $"(setting {UI.ModelSettings.EnableEyeTracking}, IK {(IK != null ? "present" : "not built yet")})");

        foreach (Renderer r in head.GetComponentsInChildren<Renderer>())
        {
            foreach (Material m in r.materials)
            {
                m.name = m.name.Replace(" (Instance)", "");
                //only for mini umas
                if (head.name.Contains("mchr"))
                {
                    if (r.name.Contains("Hair"))
                    {
                        Hair = head;
                    }
                    if (r.name == "M_Face")
                    {
                        m.SetTexture("_MainTex", MiniHeadTextures.Load(t => t.name.Contains("face") && t.name.Contains("diff")));
                    }
                    if (r.name == "M_Cheek")
                    {
                        m.CopyPropertiesFromMaterial(Builder.TransMaterialCharas);
                        m.SetTexture("_MainTex", MiniHeadTextures.Load(t => t.name.Contains("cheek")));
                    }
                    if (r.name == "M_Mouth")
                    {
                        m.SetTexture("_MainTex", MiniHeadTextures.Load(t => t.name.Contains("mouth")));
                    }
                    if (r.name == "M_Eye")
                    {
                        m.SetTexture("_MainTex", MiniHeadTextures.Load(t => t.name.Contains("eye")));
                    }
                    if (r.name.StartsWith("M_Mayu_"))
                    {
                        m.SetTexture("_MainTex", MiniHeadTextures.Load(t => t.name.Contains("mayu")));
                    }
                }
                else
                {
                    if (IsMob)
                    {
                        if (m.name.EndsWith("eye"))
                        {
                            m.SetTexture("_MainTex", textures.LoadLast(t => t.name.Contains("_eye") && t.name.EndsWith("eye0")));
                            m.SetTexture("_High0Tex", textures.LoadLast(t => t.name.Contains("_eye") && t.name.EndsWith("hi00")));
                            m.SetTexture("_High1Tex", textures.LoadLast(t => t.name.Contains("_eye") && t.name.EndsWith("hi01")));
                            m.SetTexture("_High2Tex", textures.LoadLast(t => t.name.Contains("_eye") && t.name.EndsWith("hi02")));
                            m.SetTexture("_MaskColorTex", textures.LoadLast(t => t.name.Contains("_eye") && t.name.EndsWith("area")));
                            SetMaskColor(m, MobHeadColor, "eye", false);
                        }
                        if (m.name.EndsWith("face"))
                        {
                            m.SetTexture("_MainTex", textures.LoadLast(t => t.name.Contains("_face") && t.name.EndsWith("diff")));
                            m.SetTexture("_ToonMap", textures.LoadLast(t => t.name.Contains("_face") && t.name.EndsWith("shad_c")));
                            m.SetTexture("_TripleMaskMap", textures.LoadLast(t => t.name.Contains("_face") && t.name.EndsWith("base")));
                            m.SetTexture("_OptionMaskMap", textures.LoadLast(t => t.name.Contains("_face") && t.name.EndsWith("ctrl")));
                            m.SetTexture("_MaskColorTex", textures.LoadLast(t => t.name.Contains("_face") && t.name.EndsWith("area") && !t.name.Contains("_eye")));
                            SetMaskColor(m, MobHeadColor, "mayu", true);
                        }
                        if (m.name.EndsWith("mayu"))
                        {
                            m.SetTexture("_MainTex", textures.LoadLast(t => t.name.Contains("_face") && t.name.EndsWith("diff")));
                            m.SetTexture("_MaskColorTex", textures.LoadLast(t => t.name.Contains("_face") && t.name.EndsWith("area") && !t.name.Contains("_eye")));
                            SetMaskColor(m, MobHeadColor, "mayu", true);
                        }
                    }

                    //Glasses's shader need to change manually.
                    if (r.name.Contains("Hair") && r.name.Contains("Alpha"))
                    {
                        m.shader = UmaAssetManager.AlphaShader;
                    }

                    //Blush Setting
                    if(r.name.Contains("Cheek"))
                    {
                        r.gameObject.SetActive(false);
                        if (IsMob)
                        {
                            CheekTex_0 = MobHeadTextures.LoadLast(a => a.name.Contains("cheek0"));
                            CheekTex_1 = MobHeadTextures.LoadLast(a => a.name.Contains("cheek1"));
                        }
                        else
                        {
                            CheekTex_0 = table["cheek0"] as Texture;
                            CheekTex_1 = table["cheek1"] as Texture;
                        }
                    }

                    if(Main.AbList.TryGetValue("3d/chara/common/textures/tex_chr_tear00", out var tearEntry))
                    {
                        LoadedAssets.Add(tearEntry);
                        var ab =  UmaAssetManager.LoadAssetBundle(tearEntry, true, false);
                        var tex = ab.LoadAsset<Texture>("tex_chr_tear00");
                        StaticTear_L = table["tearmesh_l"] as GameObject;
                        StaticTear_R = table["tearmesh_r"] as GameObject;
                        if (StaticTear_L && StaticTear_R)
                        {
                            StaticTear_L.GetComponent<Renderer>().material.mainTexture = tex;
                            StaticTear_R.GetComponent<Renderer>().material.mainTexture = tex;
                        }
                    }

                    switch (m.shader.name)
                    {
                        case "Gallop/3D/Chara/MultiplyCheek":
                            m.shader = UmaAssetManager.CheekShader; ;
                            break;
                        case "Gallop/3D/Chara/ToonFace/TSER":
                            m.shader = UmaAssetManager.FaceShader;
                            // `_CylinderBlend` is deliberately *not* overridden here: the game sets the rim, toon and
                            // saturation values at runtime (Gallop/Live/Director.cs:215-258) and never this one, so the
                            // material asset's own value - 0 on the face - is what the game renders with, and what the
                            // exporter has to carry: it reads this live material, so an override would reach the exported
                            // material comment and the Blender port would shade with a value the game never uses.
                            m.SetColor("_RimColor", new Color(0, 0, 0, 0));
                            break;
                        case "Gallop/3D/Chara/ToonEye/T":
                            m.shader = UmaAssetManager.EyeShader;
                            break;
                        case "Gallop/3D/Chara/ToonHair/TSER":
                            m.shader = UmaAssetManager.HairShader;
                            break;
                        case "Gallop/3D/Chara/ToonMayu":
                            m.shader = UmaAssetManager.EyebrowShader;
                            m.renderQueue += 1; //fix eyebrows disappearing sometimes
                            break;
                        default:
                            Debug.Log(m.shader.name);
                            break;
                    }
                }

                m.SetFloat("_StencilMask", CharaEntry.Id);
            }
        }

        //shader effect
        var assetholder = head.GetComponent<AssetHolder>();
        if (assetholder)
        {
            HeadShaderEffectData = assetholder._assetTable["chara_shader_effect"] as CharaShaderEffectData;
            if (HeadShaderEffectData)
            {
                HeadShaderEffectData.Initialize();
            }
        }
    }

    public void LoadHair(UmaDatabaseEntry entry)
    {
        GameObject hair = InstantiateEntry(entry, transform);
        Hair = hair;
        var textures = MobHeadTextures;
        foreach (Renderer r in hair.GetComponentsInChildren<Renderer>())
        {
            foreach (Material m in r.materials)
            {
                m.name = m.name.Replace(" (Instance)", "");
                //Glasses's shader need to change manually.
                if (r.name.Contains("Hair") && r.name.Contains("Alpha"))
                {
                    m.shader = UmaAssetManager.AlphaShader;
                }

                if (m.name.EndsWith("_hair"))
                {
                    m.SetTexture("_MainTex", textures.Load(t => t.name.Contains("_hair") && t.name.EndsWith("diff")));
                    m.SetTexture("_ToonMap", textures.Load(t => t.name.Contains("_hair") && t.name.EndsWith("shad_c")));
                    m.SetTexture("_OptionMaskMap", textures.Load(t => t.name.Contains("_hair") && t.name.EndsWith("ctrl")));
                    m.SetTexture("_MaskColorTex", textures.Load(t => t.name.Contains("_hair") && t.name.EndsWith("area")));
                    SetMaskColor(m, MobHeadColor, "hair", true);
                    if (IsMob)
                    {
                        var cutoff = CharaData["hair_cutoff"].ToString(); 
                        m.SetFloat("_Cutoff", int.Parse(cutoff) / 10000f); //Not entirely correct, but effective
                        m.SetTexture("_TripleMaskMap", textures.Load(t => t.name.Contains("_hair") && t.name.EndsWith(CharaData["sex"].ToString() + "_base")));
                    }
                    else
                    {
                        m.SetTexture("_TripleMaskMap", textures.Load(t => t.name.Contains("_hair") && t.name.EndsWith("base")));
                    }
                }

                switch (m.shader.name)
                {
                    case "Gallop/3D/Chara/ToonHair/TSER":
                        m.shader = UmaAssetManager.HairShader;
                        // see the face case above: the game does not set `_CylinderBlend` at runtime, so the asset's
                        // value is the one the exporter has to carry
                        break;
                    default:
                        Debug.Log(m.shader.name);
                        break;
                }
            }
        }
    }



    //修改(载入专用尾巴相关)
    public void LoadExclusiveTail(UmaDatabaseEntry entry)
    {
        GameObject go = entry.Get<GameObject>();
        Tail = Instantiate(go, transform);
    }



    public void LoadTail(UmaDatabaseEntry entry)
    {
        Tail = InstantiateEntry(entry, transform);
        var textures = TailTextures;
        foreach (Renderer r in Tail.GetComponentsInChildren<Renderer>())
        {
            foreach (Material m in r.materials)
            {
                m.name = m.name.Replace(" (Instance)", "");
                m.SetTexture("_MainTex", textures.Load(t => t.name.EndsWith("diff")));
                m.SetTexture("_ToonMap", textures.Load(t => t.name.Contains("shad")));
                m.SetTexture("_TripleMaskMap", textures.Load(t => t.name.Contains("base")));
                m.SetTexture("_OptionMaskMap", textures.Load(t => t.name.Contains("ctrl")));
                if (IsMob)
                {
                    SetMaskColor(m, MobHeadColor, "tail", true);
                }
            }
        }
    }

    public void LoadTear(UmaDatabaseEntry entry)
    {
        GameObject go = entry.Get<GameObject>();
        if (go.name.EndsWith("000"))
        {
            TearPrefab_0 = go;
        }
        else if (go.name.EndsWith("001"))
        {
            TearPrefab_1 = go;
        }
    }



    //修改(载入通用服装ColorSet相关)
    public void RefreshDressColor()
    {
        foreach (var materialHelper in Materials)
        {
            var mat = materialHelper.Mat;
            if (mat == null) continue;
    
            if (mat.name.Contains("bdy") && !mat.name.Contains("Alpha"))
            {
                if (mat.HasProperty("_MaskColorTex"))
                {
                    if (IsMob)
                    {
                        SetMaskColor(mat, MobDressColor, true);
                    }
                    else
                    {
                        ApplyDressColorAndArea(mat);
                    }
                }
            }
        }
    }



    //修改(载入通用服装ColorSet相关)
    private void ApplyDressColorAndArea(Material mat)
    {
        var uma = Builder.CurrentUMAContainer;
        if (uma == null || string.IsNullOrEmpty(uma.VarCostumeIdShort)) return;

        string selectedId = UmaViewerUI.CurrentSelectedColorSetId;
        var parts = uma.VarCostumeIdShort.Split('_');
        if (parts.Length < 2) return;

        if (!int.TryParse(parts[0], out int bodyType)) return;
        if (!int.TryParse(parts[1], out int bodyTypeSub)) return;

        DataRow charaColor = null;
        var dressRow = UmaDatabaseController.Instance.DressData.FirstOrDefault(row =>
            int.Parse(row["body_type"].ToString()) == bodyType &&
            int.Parse(row["body_type_sub"].ToString()) == bodyTypeSub);

        if (dressRow != null && dressRow["body_setting"].ToString() == "4")
        {
            string dressId = dressRow["id"].ToString();
            var colorSetRows = UmaDatabaseController.Instance.CharaDressColor
                .Where(row => row["dress_id"].ToString() == dressId).ToList();

            charaColor = !string.IsNullOrEmpty(selectedId)
                ? colorSetRows.FirstOrDefault(row => row["id"].ToString() == selectedId)
                : null;
            if (charaColor == null && colorSetRows.Count > 0) charaColor = colorSetRows.First();
        }
        else
        {
            charaColor = !string.IsNullOrEmpty(selectedId)
                ? UmaDatabaseController.Instance.CharaDressColor.FirstOrDefault(row => row["id"].ToString() == selectedId)
                : null;
            if (charaColor == null) charaColor = UmaDatabaseController.Instance.CharaDressColor.FirstOrDefault();
        }

        if (charaColor == null) return;

        Texture2D areaTex = null;
        try
        {
            if (charaColor.Table.Columns.Contains("area_map_id"))
            {
                int areaMapId = Convert.ToInt32(charaColor["area_map_id"]);
                string suffix = areaMapId.ToString("D2") + "_area";
                areaTex = GenericBodyTextures.Load(t => t.name.EndsWith(suffix));
            }
        }
        catch { }

        if (areaTex != null) mat.SetTexture("_MaskColorTex", areaTex);
        SetMaskColor(mat, charaColor, false);
    }



    private void SetMaskColor(Material mat, DataRow colordata, bool IsMob)
    {
        mat.EnableKeyword("USE_MASK_COLOR");
        Color c1, c2, c3, c4, c5, c6, t1, t2, t3, t4, t5, t6;
        if (IsMob)
        {
            ColorUtility.TryParseHtmlString(colordata["color_r1"].ToString(), out c1);
            ColorUtility.TryParseHtmlString(colordata["color_r2"].ToString(), out c2);
            ColorUtility.TryParseHtmlString(colordata["color_g1"].ToString(), out c3);
            ColorUtility.TryParseHtmlString(colordata["color_g2"].ToString(), out c4);
            ColorUtility.TryParseHtmlString(colordata["color_b1"].ToString(), out c5);
            ColorUtility.TryParseHtmlString(colordata["color_b2"].ToString(), out c6);
            ColorUtility.TryParseHtmlString(colordata["toon_color_r1"].ToString(), out t1);
            ColorUtility.TryParseHtmlString(colordata["toon_color_r2"].ToString(), out t2);
            ColorUtility.TryParseHtmlString(colordata["toon_color_g1"].ToString(), out t3);
            ColorUtility.TryParseHtmlString(colordata["toon_color_g2"].ToString(), out t4);
            ColorUtility.TryParseHtmlString(colordata["toon_color_b1"].ToString(), out t5);
            ColorUtility.TryParseHtmlString(colordata["toon_color_b2"].ToString(), out t6);
        }
        else
        {


            //修改(载入通用服装ColorSet相关)
            ColorUtility.TryParseHtmlString(colordata["color_r1"].ToString(), out c1);
            ColorUtility.TryParseHtmlString(colordata["color_r2"].ToString(), out c2);
            ColorUtility.TryParseHtmlString(colordata["color_g1"].ToString(), out c3);
            ColorUtility.TryParseHtmlString(colordata["color_g2"].ToString(), out c4);
            ColorUtility.TryParseHtmlString(colordata["color_b1"].ToString(), out c5);
            ColorUtility.TryParseHtmlString(colordata["color_b2"].ToString(), out c6);
            ColorUtility.TryParseHtmlString(colordata["toon_color_r1"].ToString(), out t1);
            ColorUtility.TryParseHtmlString(colordata["toon_color_r2"].ToString(), out t2);
            ColorUtility.TryParseHtmlString(colordata["toon_color_g1"].ToString(), out t3);
            ColorUtility.TryParseHtmlString(colordata["toon_color_g2"].ToString(), out t4);
            ColorUtility.TryParseHtmlString(colordata["toon_color_b1"].ToString(), out t5);
            ColorUtility.TryParseHtmlString(colordata["toon_color_b2"].ToString(), out t6);


        }

        mat.SetColor("_MaskColorR1", c1);
        mat.SetColor("_MaskColorR2", c2);
        mat.SetColor("_MaskColorG1", c3);
        mat.SetColor("_MaskColorG2", c4);
        mat.SetColor("_MaskColorB1", c5);
        mat.SetColor("_MaskColorB2", c6);
        mat.SetColor("_MaskToonColorR1", t1);
        mat.SetColor("_MaskToonColorR2", t2);
        mat.SetColor("_MaskToonColorG1", t3);
        mat.SetColor("_MaskToonColorG2", t4);
        mat.SetColor("_MaskToonColorB1", t5);
        mat.SetColor("_MaskToonColorB2", t6);
    }

    private void SetMaskColor(Material mat, DataRow colordata, string prefix, bool hastoon)
    {
        mat.EnableKeyword("USE_MASK_COLOR");
        Color c1, c2, c3, c4, c5, c6, t1, t2, t3, t4, t5, t6;
        ColorUtility.TryParseHtmlString(colordata[$"{prefix}_color_r1"].ToString(), out c1);
        ColorUtility.TryParseHtmlString(colordata[$"{prefix}_color_r2"].ToString(), out c2);
        ColorUtility.TryParseHtmlString(colordata[$"{prefix}_color_g1"].ToString(), out c3);
        ColorUtility.TryParseHtmlString(colordata[$"{prefix}_color_g2"].ToString(), out c4);
        ColorUtility.TryParseHtmlString(colordata[$"{prefix}_color_b1"].ToString(), out c5);
        ColorUtility.TryParseHtmlString(colordata[$"{prefix}_color_b2"].ToString(), out c6);
        mat.SetColor("_MaskColorR1", c1);
        mat.SetColor("_MaskColorR2", c2);
        mat.SetColor("_MaskColorG1", c3);
        mat.SetColor("_MaskColorG2", c4);
        mat.SetColor("_MaskColorB1", c5);
        mat.SetColor("_MaskColorB2", c6);
        if (hastoon)
        {
            ColorUtility.TryParseHtmlString(colordata[$"{prefix}_toon_color_r1"].ToString(), out t1);
            ColorUtility.TryParseHtmlString(colordata[$"{prefix}_toon_color_r2"].ToString(), out t2);
            ColorUtility.TryParseHtmlString(colordata[$"{prefix}_toon_color_g1"].ToString(), out t3);
            ColorUtility.TryParseHtmlString(colordata[$"{prefix}_toon_color_g2"].ToString(), out t4);
            ColorUtility.TryParseHtmlString(colordata[$"{prefix}_toon_color_b1"].ToString(), out t5);
            ColorUtility.TryParseHtmlString(colordata[$"{prefix}_toon_color_b2"].ToString(), out t6);
            mat.SetColor("_MaskToonColorR1", t1);
            mat.SetColor("_MaskToonColorR2", t2);
            mat.SetColor("_MaskToonColorG1", t3);
            mat.SetColor("_MaskToonColorG2", t4);
            mat.SetColor("_MaskToonColorB1", t5);
            mat.SetColor("_MaskToonColorB2", t6);
        }
    }

    /// <summary>
    /// The race bib's colour variant and number.
    ///
    /// The game randomises both every time a shared race outfit is loaded - a different bib colour and number per
    /// race - and that is what a viewer showing a costume should do too. An *export* should not: two runs of the
    /// same command would write different files, and the bib colour would land on the whole outfit's material,
    /// so the difference is not cosmetic. `Config.RaceBibColor`/`RaceBibNumber` (or the CLI's
    /// `--bib-colour`/`--bib-number`) pin them; -1 keeps the random pick.
    /// </summary>
    private static int BibPick(int configured, int minInclusive, int maxExclusive)
    {
        return configured >= minInclusive && configured < maxExclusive
            ? configured
            : UnityEngine.Random.Range(minInclusive, maxExclusive);
    }

    public void LoadPhysics(UmaDatabaseEntry entry)
    {
        if (!PhysicsContainer)
        {
            PhysicsContainer = new GameObject("PhysicsController");
            PhysicsContainer.transform.SetParent(transform);
        }
        InstantiateEntry(entry, PhysicsContainer.transform);
    }

    public void LoadAnimation(UmaDatabaseEntry entry)
    {
        if (UI.LiveTime)
        {
            return;
        }

        var aClip = entry.Get<AnimationClip>();

        if (UmaAnimator)
        {
            aClip.name = entry.Name; // Need a complete path to find dependencies
            LoadAnimation(aClip);
            return;
        }

        if (aClip.name.Contains("tear"))
        {
            return;
        }
    }

    private void LoadAnimation(AnimationClip clip)
    {
        if (clip.name.EndsWith("_s"))
        {
            OverrideController["clip_s"] = clip;
        }
        else if (clip.name.EndsWith("_e"))
        {
            OverrideController["clip_e"] = clip;
        }
        else if (clip.name.Contains("tail"))
        {
            if (IsMini) return;
            UpBodyReset();
            OverrideController["clip_t"] = clip;
            UmaAnimator.Play("motion_t", 1, 0);
        }
        else if (clip.name.EndsWith("_face"))
        {
            if (IsMini) return;
            LoadFaceAnimation(clip);
        }
        else if (clip.name.Contains("_ear"))
        {
            if (IsMini) return;
            LoadEarAnimation(clip);
        }
        else if (clip.name.EndsWith("_pos"))
        {
            if (IsMini) return;
            OverrideController["clip_p"] = clip;
            UmaAnimator.Play("motion_p", 2, 0);
        }
        else if (clip.name.EndsWith("_cam"))
        {
            Builder.SetPreviewCamera(clip);
        }
        else if (clip.name.Contains("_loop"))
        {
            UpBodyReset();
            if (isAnimatorControl && FaceDrivenKeyTarget)
            {
                FaceDrivenKeyTarget.ResetLocator();
                isAnimatorControl = false;
            }

            if (Main.AbList.TryGetValue($"{clip.name.Replace("/body", "/facial")}_face", out UmaDatabaseEntry entry))
            {
                LoadAnimation(entry);
            }

            if (Main.AbList.TryGetValue($"{clip.name.Replace("/body", "/facial")}_ear", out entry))
            {
                LoadAnimation(entry);
            }

            UmaDatabaseEntry motion_e = null, motion_s = null;
            if (Main.AbList.TryGetValue(clip.name.Replace("_loop", "_s"), out motion_s))
            {
                LoadAnimation(motion_s);
            }

            if (OverrideController["clip_2"].name.Contains("_loop"))
            {
                if (!OverrideController["clip_2"].name.Contains("hom_"))//home end animation not for interpolation
                {
                    if (Main.AbList.TryGetValue(OverrideController["clip_2"].name.Replace("_loop", "_e"), out motion_e))
                    {
                        LoadAnimation(motion_e);
                    }
                }
            }

            Builder.SetPreviewCamera(null);
            OverrideController["clip_1"] = OverrideController["clip_2"];
            OverrideController["clip_2"] = clip;
            UmaAnimator.Play("motion_1", 0, 0);
            UmaAnimator.SetTrigger((motion_s != null && motion_e != null) ? "next_e" : ((motion_s != null) ? "next_s" : "next"));
        }
        else
        {
            if (FaceDrivenKeyTarget)
            {
                FaceDrivenKeyTarget.ResetLocator();
                isAnimatorControl = false;
            }
            UpBodyReset();
            var pos_weight = UmaAnimator.GetLayerWeight(2);
            UmaAnimator.Rebind();
            UmaAnimator.SetLayerWeight(2, pos_weight); //keep position layer weight
            OverrideController["clip_2"] = clip;
            // If Cut-in, play immediately without state interpolation

            if (Main.AbList.TryGetValue($"{clip.name.Replace("/body", "/facial")}_face", out UmaDatabaseEntry facialMotion))
            {
                LoadAnimation(facialMotion);
            }

            if (Main.AbList.TryGetValue($"{clip.name.Replace("/body", "/facial")}_ear", out UmaDatabaseEntry earMotion))
            {
                LoadAnimation(earMotion);
            }

            if (Main.AbList.TryGetValue($"{clip.name.Replace("/body", "/camera")}_cam", out UmaDatabaseEntry cameraMotion))
            {
                LoadAnimation(cameraMotion);
            }
            else
            {
                Builder.SetPreviewCamera(null);
            }

            if (Main.AbList.TryGetValue($"{clip.name.Replace("/body", "/position")}_pos", out UmaDatabaseEntry posMotion))
            {
                LoadAnimation(posMotion);
            }
            else
            {
                OverrideController["clip_p"] = null;
            }

            if (IsMini)
            {
                Builder.SetPreviewCamera(null);
            }

            if (clip.name.Contains("crd") || clip.name.Contains("res_chr"))
            {

                if (clip.name.Contains("_cti_crd"))
                {
                    ResetDynamicBone();
                    var dir = Path.GetDirectoryName(clip.name).Replace("\\", "/");
                    string[] param = Path.GetFileName(clip.name).Split('_');
                    if (param.Length > 4)
                    {
                        int index = int.Parse(param[4]);
                        if (index == 1)
                        {
                            var cur = index + 1;
                            while (true)
                            {
                                var nextSearch = $"{dir}/{param[0]}_{param[1]}_{param[2]}_{param[3]}_{cur.ToString().PadLeft(2, '0')}";
                                if (Main.AbList.TryGetValue(nextSearch, out UmaDatabaseEntry result))
                                {
                                    UmaAssetManager.LoadAssetBundle(result);
                                    cur++;
                                }
                                else break;
                            }
                        }

                        index++;
                        var next = $"{dir}/{param[0]}_{param[1]}_{param[2]}_{param[3]}_{index.ToString().PadLeft(2, '0')}";
                        if (Main.AbList.TryGetValue(next, out UmaDatabaseEntry nextMotion))
                        {
                            var aevent = new AnimationEvent
                            {
                                time = clip.length * 0.99f,
                                stringParameter = (nextMotion != null ? nextMotion.Name : null),
                                functionName = (nextMotion != null ? "SetNextAnimationCut" : "SetEndAnimationCut")
                            };
                            clip.AddEvent(aevent);
                        }
                    }
                }

            }

            UmaAnimator.Play("motion_2", 0, 0);
        }
    }

    private void LoadFaceAnimation(AnimationClip clip)
    {
        if (clip.name.Contains("_s_"))
        {
            FaceOverrideController["clip_s"] = clip;
        }
        else if (clip.name.Contains("_e_"))
        {
            FaceOverrideController["clip_e"] = clip;
        }
        else if (clip.name.Contains("_loop"))
        {
            isAnimatorControl = true;
            FaceDrivenKeyTarget.ResetLocator();
            UmaDatabaseEntry motion_e = null;
            UmaDatabaseEntry motion_s = null;
            if (Main.AbList.TryGetValue(clip.name.Replace("_loop", "_s"), out motion_s))
            {
                LoadAnimation(motion_s);
            }

            if (FaceOverrideController["clip_2"].name.Contains("_loop"))
            {
                if (!FaceOverrideController["clip_2"].name.Contains("hom_"))//home end animation not for interpolation
                {
                    if (Main.AbList.TryGetValue(FaceOverrideController["clip_2"].name.Replace("_loop", "_e"), out motion_e))
                    {
                        LoadAnimation(motion_e);
                    }
                }
            }

            FaceOverrideController["clip_1"] = FaceOverrideController["clip_2"];
            FaceOverrideController["clip_2"] = clip;
            UmaFaceAnimator.Play("motion_1", 0, 0);
            UmaFaceAnimator.SetTrigger((motion_s != null && motion_e != null) ? "next_e" : ((motion_s != null) ? "next_s" : "next"));
        }
        else
        {
            isAnimatorControl = true;
            FaceDrivenKeyTarget.ResetLocator();
            FaceOverrideController["clip_2"] = clip;
            UmaFaceAnimator.Play("motion_2", 0, 0);
        }
    }

    private void LoadEarAnimation(AnimationClip clip)
    {
        if (clip.name.Contains("_s_"))
        {
            FaceOverrideController["clip_s_ear"] = clip;
        }
        else if (clip.name.Contains("_e_"))
        {
            FaceOverrideController["clip_e_ear"] = clip;
        }
        else if (clip.name.Contains("_loop"))
        {
            UmaDatabaseEntry motion_e = null;
            UmaDatabaseEntry motion_s = null;
            if (Main.AbList.TryGetValue(clip.name.Replace("_loop", "_s"), out motion_s))
            {
                LoadAnimation(motion_s);
            }

            if (FaceOverrideController["clip_2_ear"].name.Contains("_loop"))
            {
                if (!FaceOverrideController["clip_2_ear"].name.Contains("hom_"))//home end animation not for interpolation
                {
                    if (Main.AbList.TryGetValue(FaceOverrideController["clip_2_ear"].name.Replace("_loop", "_e"), out motion_e))
                    {
                        LoadAnimation(motion_e);
                    }
                }
            }

            FaceOverrideController["clip_1_ear"] = FaceOverrideController["clip_2_ear"];
            FaceOverrideController["clip_2_ear"] = clip;
            UmaFaceAnimator.Play("motion_1", 1, 0);
            UmaFaceAnimator.SetTrigger((motion_s != null && motion_e != null) ? "next_e_ear" : ((motion_s != null) ? "next_s_ear" : "next_ear"));
        }
        else
        {
            if (FaceOverrideController["clip_2"].name == "clip_2")
            {
                isAnimatorControl = true;
                FaceDrivenKeyTarget.ResetLocator();
            }
            FaceOverrideController["clip_2_ear"] = clip;
            UmaFaceAnimator.Play("motion_2", 1, 0);
        }
    }

    public void SetNextAnimationCut(string cutName)
    {
        UmaViewerMain.Instance.AbList.TryGetValue(cutName, out UmaDatabaseEntry asset);
        LoadAnimation(asset);
    }

    public void SetEndAnimationCut()
    {
        UI.AnimationSettings.Pause();
    }

    public void LoadFaceMorph(int id, string costumeId)
    {
        if (!Head) return;
        var locatorEntry = Main.AbList["3d/animator/drivenkeylocator"];
        LoadedAssets.Add(locatorEntry);
        var bundle = UmaAssetManager.LoadAssetBundle(locatorEntry);
        var locator = Instantiate(bundle.LoadAsset("DrivenKeyLocator"), transform) as GameObject;
        locator.name = "DrivenKeyLocator";

        var headBone = (GameObject)Head.GetComponent<AssetHolder>()._assetTable["head"];
        var eyeLocator_L = headBone.transform.Find("Eye_target_locator_L");
        var eyeLocator_R = headBone.transform.Find("Eye_target_locator_R");

        var mangaEntry = new List<UmaDatabaseEntry>()
        {
            Main.AbList["3d/effect/charaemotion/pfb_eff_chr_emo_eye_000"],
            Main.AbList["3d/effect/charaemotion/pfb_eff_chr_emo_eye_001"],
            Main.AbList["3d/effect/charaemotion/pfb_eff_chr_emo_eye_002"],
            Main.AbList["3d/effect/charaemotion/pfb_eff_chr_emo_eye_003"],
        };
        var mangaObjects = new List<GameObject>();
        mangaEntry.ForEach(entry =>
        {
            LoadedAssets.Add(entry);
            AssetBundle ab = UmaAssetManager.LoadAssetBundle(entry);
            var obj = ab.LoadAsset(Path.GetFileNameWithoutExtension(entry.Name)) as GameObject;
            obj.SetActive(false);

            var leftObj = Instantiate(obj, eyeLocator_L.transform);
            new List<Renderer>(leftObj.GetComponentsInChildren<Renderer>(true)).ForEach(a => { 
                a.material.SetFloat("_StencilMask", id);
                a.material.SetFloat("_StencilComp", (float)UnityEngine.Rendering.CompareFunction.Equal);
                a.material.SetFloat("_StencilOp", (float)UnityEngine.Rendering.StencilOp.Keep);
                a.material.renderQueue = (int)UnityEngine.Rendering.RenderQueue.AlphaTest;
            });
            LeftMangaObject.Add(leftObj);

            var RightObj = Instantiate(obj, eyeLocator_R.transform);
            if (RightObj.TryGetComponent<AssetHolder>(out var holder))
            {
                if (holder._assetTableValue["invert"] > 0)
                    RightObj.transform.localScale = new Vector3(-1, 1, 1);
            }
            new List<Renderer>(RightObj.GetComponentsInChildren<Renderer>(true)).ForEach(a => { 
                a.material.SetFloat("_StencilMask", id);
                a.material.SetFloat("_StencilComp", (float)UnityEngine.Rendering.CompareFunction.Equal);
                a.material.SetFloat("_StencilOp", (float)UnityEngine.Rendering.StencilOp.Keep);
                a.material.renderQueue = (int)UnityEngine.Rendering.RenderQueue.AlphaTest;
            });
            RightMangaObject.Add(RightObj);
        });

        var tearEntry = new List<UmaDatabaseEntry>() {
            Main.AbList["3d/chara/common/tear/tear000/pfb_chr_tear000"],
            Main.AbList["3d/chara/common/tear/tear001/pfb_chr_tear001"],
        };

        if (tearEntry.Count > 0)
        {
            tearEntry.ForEach(a => LoadTear(a));
        }

        if (TearPrefab_0 && TearPrefab_1)
        {
            var p0 = TearPrefab_0;
            var p1 = TearPrefab_1;
            var t = headBone.transform;
            TearControllers.Add(new TearController(CharaEntry.Id, t, Instantiate(p0, t), Instantiate(p1, t), 0, 1));
            TearControllers.Add(new TearController(CharaEntry.Id, t, Instantiate(p0, t), Instantiate(p1, t), 1, 1));
            TearControllers.Add(new TearController(CharaEntry.Id, t, Instantiate(p0, t), Instantiate(p1, t), 0, 0));
            TearControllers.Add(new TearController(CharaEntry.Id, t, Instantiate(p0, t), Instantiate(p1, t), 1, 0));
        }

        var firsehead = Head;
        var faceDriven = Instantiate(firsehead.GetComponent<AssetHolder>()._assetTable["facial_target"]) as FaceDrivenKeyTarget;

        var earDriven = firsehead.GetComponent<AssetHolder>()._assetTable["ear_target"] as DrivenKeyTarget;
        var faceOverride = firsehead.GetComponent<AssetHolder>()._assetTable["face_override"] as FaceOverrideData;

        faceDriven._earTarget = earDriven._targetFaces;
        FaceDrivenKeyTarget = faceDriven;
        FaceDrivenKeyTarget.Container = this;
        FaceOverrideData = faceOverride;
        faceOverride?.SetEnable(UI.ModelSettings.EnableFaceOverride);
        faceDriven.DrivenKeyLocator = locator.transform;
        faceDriven.Initialize(UmaUtility.ConvertArrayToDictionary(firsehead.GetComponentsInChildren<Transform>()));

        var emotionDriven = ScriptableObject.CreateInstance<FaceEmotionKeyTarget>();
        emotionDriven.name = $"char{id}_{costumeId}_emotion_target";
        FaceEmotionKeyTarget = emotionDriven;
        emotionDriven.FaceDrivenKeyTarget = faceDriven;
        emotionDriven.FaceEmotionKey = UmaDatabaseController.Instance.FaceTypeData;
        emotionDriven.Initialize();
    }

    public void SetupBoneHandles()
    {
        if (IsLive) return;
        UIHandleCharacterRoot rootHandle = UIHandleCharacterRoot.CreateAsChild(this);

        var humanBones = GetHumanBones();
        var ikNames = new[] { "Hip", "Wrist_L", "Wrist_R", "Ankle_L", "Ankle_R" };
        foreach (var bone in humanBones)
        {
            List<BoneTags> tags = new List<BoneTags>() { BoneTags.Humanoid };
            if (bone.name.EndsWith("_L")) tags.Add(BoneTags.Left);
            if (bone.name.EndsWith("_R")) tags.Add(BoneTags.Right);

            if (ikNames.Any(x => x == bone.name))
            {
                var go = new GameObject(bone.name + "_IK_Handle");
                go.transform.parent = bone.transform;
                go.transform.localPosition = Vector3.zero;
                go.transform.rotation = bone.transform.rotation;
                go.transform.localScale = Vector3.one;
                var handle = UIHandleBone.CreateAsChild(go, new List<BoneTags>() { BoneTags.IK });
                rootHandle.ChildHandles.Add(handle);
            }

            if (bone.name != "Hip")
            {
                var handle = UIHandleBone.CreateAsChild(bone, tags).WithLineRenderer();
                rootHandle.ChildHandles.Add(handle);
            }
            else
            {
                var handle = UIHandleBone.CreateAsChild(bone, tags);
                rootHandle.ChildHandles.Add(handle);
            }
        }

        var wrist_L = humanBones.Find(b => b.name == "Wrist_L");
        foreach(var fingerBone in wrist_L.transform.GetComponentsInChildren<Transform>())
        {
            if(fingerBone.name.StartsWith("Index") || fingerBone.name.StartsWith("Middle") || fingerBone.name.StartsWith("Ring") || fingerBone.name.StartsWith("Pinky") || fingerBone.name.StartsWith("Thumb"))
            {
                List<BoneTags> tags = new List<BoneTags>() { BoneTags.Left, BoneTags.Finger };

                var handle = UIHandleBone.CreateAsChild(fingerBone, tags).SetScale(0.25f).WithLineRenderer();
                rootHandle.ChildHandles.Add(handle);
            }
        }

        var wrist_R = humanBones.Find(b => b.name == "Wrist_R");
        foreach (var fingerBone in wrist_R.transform.GetComponentsInChildren<Transform>())
        {
            if (fingerBone.name.StartsWith("Index") || fingerBone.name.StartsWith("Middle") || fingerBone.name.StartsWith("Ring") || fingerBone.name.StartsWith("Pinky") || fingerBone.name.StartsWith("Thumb"))
            {
                List<BoneTags> tags = new List<BoneTags>() { BoneTags.Right, BoneTags.Finger };

                var handle = UIHandleBone.CreateAsChild(fingerBone, tags).SetScale(0.25f).WithLineRenderer();
                rootHandle.ChildHandles.Add(handle);
            }
        }

        var allBones = SaveBones();
        foreach(var bone in allBones.Where(b => b.Tags.Contains(BoneTags.Dynamic)))
        {
            var handle = UIHandleBone.CreateAsChild(bone.Bone, bone.Tags).SetColor(Color.gray).SetScale(0.15f).WithLineRenderer();
            rootHandle.ChildHandles.Add(handle);
        }

        handleRoot = rootHandle;
    }

    public List<SerializableBone> SaveBones()
    {
        var boneList = new List<SerializableBone>();

        GatherSerializableBonesRecursive(Position, boneList, 0);

        return boneList;
    }

    private void GatherSerializableBonesRecursive(Transform current, List<SerializableBone> bones, int depth)
    {
        for(int i = 0; i < current.childCount; i++)
        {
            GatherSerializableBonesRecursive(current.GetChild(i), bones, depth + 1);
        }

        var bone = new SerializableBone(current, true);
        
        if(depth == 0)
        {
            //make it independent from character name
            bone.ParentName = "root";
        }

        bones.Add(bone);
    }

    public bool LoadBones(PoseData data, PoseLoadOptions options)
    {
        var currentBones = SaveBones();

        foreach (var bone in currentBones)
        {
            if (!options.Root && bone.ParentName == "root") continue;
            if (!options.Physics && bone.Tags.Contains(BoneTags.Dynamic)) continue;

            if (bone.Bone == null)
            {
                Debug.LogError($"Target bone {bone.Name} does not reference a bone in the scene.");
                continue;
            }

            var savedBone = data.Bones.FirstOrDefault(b => b.Name == bone.Name && b.ParentName == bone.ParentName);
            if (savedBone == null) continue;

            savedBone.Transform.ApplyTo(bone.Bone, options);
        }

        return true;
    }

    public List<Transform> GetHumanBones()
    {
        if(_humanoidBones == null)
        {
            var animator = UmaAnimator;

            List<Transform> list = new List<Transform>(animator.gameObject.GetComponentsInChildren<Transform>());

            _humanoidBones = new List<Transform>()
            {
                list.Find(t => t.name.Equals("Hip")),
                list.Find(t => t.name.Equals("Waist")),
                list.Find(t => t.name.Equals("Spine")),
                list.Find(t => t.name.Equals("Chest")),
                list.Find(t => t.name.Equals("Neck")),
                list.Find(t => t.name.Equals("Head")),

                list.Find(t => t.name.Equals("Shoulder_L")),
                list.Find(t => t.name.Equals("Arm_L")),
                list.Find(t => t.name.Equals("Elbow_L")),
                list.Find(t => t.name.Equals("Wrist_L")),

                list.Find(t => t.name.Equals("Shoulder_R")),
                list.Find(t => t.name.Equals("Arm_R")),
                list.Find(t => t.name.Equals("Elbow_R")),
                list.Find(t => t.name.Equals("Wrist_R")),

                list.Find(t => t.name.Equals("Thigh_L")),
                list.Find(t => t.name.Equals("Knee_L")),
                list.Find(t => t.name.Equals("Ankle_L")),
                list.Find(t => t.name.Equals("Toe_L")),

                list.Find(t => t.name.Equals("Thigh_R")),
                list.Find(t => t.name.Equals("Knee_R")),
                list.Find(t => t.name.Equals("Ankle_R")),
                list.Find(t => t.name.Equals("Toe_R"))
            };
        }

        return _humanoidBones.Where(b => b != null).ToList();
    }

    public List<SerializableMorph> SaveMorphs(bool changedOnly)
    {
        if (FaceDrivenKeyTarget == null)
        {
            return new List<SerializableMorph>();
        }

        if (changedOnly)
        {
            return FaceDrivenKeyTarget.AllMorphs.Where(morph => morph.weight != 0).Select(morph => new SerializableMorph(morph)).ToList();
        }
        else
        {
            return FaceDrivenKeyTarget.AllMorphs.Select(morph => new SerializableMorph(morph)).ToList();
        }
    }

    public bool LoadMorphs(PoseData data)
    {
        var currentMorphs = SaveMorphs(false);

        foreach (var morph in currentMorphs)
        {
            var savedMorph = data.Morphs.FirstOrDefault(b => b.Name == morph.Name);
            if (savedMorph == null)
            {
                morph.Morph.weight = 0;
            }
            else
            {
                savedMorph.ApplyTo(this, morph.Morph, false);
            }
        }

        this.FaceDrivenKeyTarget.ChangeMorph();

        return true;
    }

    public void ResetBodyPose()
    {
        if(InitBoneTransform == null)
        {
            return;
        }
        // Restored as *local* transforms, parents-first. Local, because the table is captured before SetHeight() applies
        // the character's height scale, and a world restore would undo that scale for every bone in it (the upper body
        // rose and the model came out stretched). Parents-first is explicit and cannot hurt: a local value does not
        // depend on whether its parent has been written yet.
        var table = InitBoneLocal ?? InitBoneTransform;
        foreach (var pair in table
                     .OrderBy(pair => DepthOf(pair.Key))
                     .ToList())
        {
            pair.Key.localPosition = pair.Value.pos;
            pair.Key.localRotation = pair.Value.rot;
        }
    }

    /// <summary>How many transforms sit between <paramref name="node"/> and this container.</summary>
    int DepthOf(Transform node)
    {
        int depth = 0;
        for (var walk = node; walk != null && walk != transform; walk = walk.parent)
        {
            depth++;
        }
        return depth;
    }

    public List<UmaDatabaseEntry> GetAssetsList()
    {
        return LoadedAssets
            .Concat(TailTextures.GetLoadedAssets())
            .Concat(GenericBodyTextures.GetLoadedAssets())
            .Concat(MiniHeadTextures.GetLoadedAssets())
            .Concat(MobHeadTextures.GetLoadedAssets())
            .Distinct().ToList();
    }

    private GameObject InstantiateEntry(UmaDatabaseEntry entry, Transform parent)
    {
        if (!LoadedAssets.Contains(entry))
        {
            foreach (var asset in UmaAssetManager.SearchAB(UmaViewerMain.Instance, entry))
            {
                if (!LoadedAssets.Contains(asset))
                {
                    LoadedAssets.Add(asset);
                }
            }
        }
        return Instantiate(entry.Get<GameObject>(), parent.transform);
    }
}
