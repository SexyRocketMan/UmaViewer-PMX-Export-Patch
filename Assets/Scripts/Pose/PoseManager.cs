using Newtonsoft.Json;
using RootMotion;
using RootMotion.Dynamics;
using RootMotion.FinalIK;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEngine;
using UnityEngine.UI;

public class PoseManager : MonoBehaviour
{
    public ScrollRect SavedPoseList;

    public UIPoseContainer Pfb_PoseContainer;

    public TMPro.TMP_Text[] TooltipLabels;

    [NonSerialized]
    public bool PoseModeOn = false;

    [SerializeField]
    [Header("Toggles")]
    private Toggle
        _loadRoot;

    [SerializeField]
    private Toggle
        _loadPosition,
        _loadRotation,
        _loadScale,
        _loadMorphs,
        _loadFaceBones,
        _loadPhysics;

    public List<UIPoseContainer> SavedPoses = new List<UIPoseContainer>();

    public GameObject HandleCanvas;
    public GameObject HelpPanel;

    public FullBodyBipedIK PoseIK;

    /// <summary>The model settings pose mode turned off, so it can put them back as it found them.</summary>
    private bool _eyeTrackingWasOn;
    private bool _dynamicBonesWereOn;

    private void Update()
    {
        // H belongs to pose mode: outside it there is no help panel to show, and the key would toggle a
        // panel nobody can see (and nothing else in the viewer answers to H, so it looked swallowed).
        if (!PoseModeOn || HelpPanel == null) return;

        if (Input.GetKeyDown(KeyCode.H))
        {
            HelpPanel.SetActive(!HelpPanel.activeSelf);
        }
    }

    /// <summary>
    /// Late, so the held pose is the last thing written to the bones before the frame is drawn. See
    /// <see cref="KeepPose"/>: an animator that has just been re-enabled, and an IK rig that has just been
    /// added, both write the rig's default pose a frame or two after `enabled = true`, so anything restored
    /// earlier in the frame loses to them.
    /// </summary>
    private void LateUpdate()
    {
        KeepPose();
    }

    public static PoseLoadOptions GetLoadOptions()
    {
        var pm = UmaViewerUI.Instance.PoseManager;
        return new PoseLoadOptions()
        {
            Root        = pm._loadRoot.isOn,
            Position    = pm._loadPosition.isOn,
            Rotation    = pm._loadRotation.isOn,
            Scale       = pm._loadScale.isOn,
            Morphs      = pm._loadMorphs.isOn,
            FaceBones   = pm._loadFaceBones.isOn,
            Physics     = pm._loadPhysics.isOn
        };
    }

    public void LoadLocalPoseFiles()
    {
        Directory.CreateDirectory(Application.dataPath + "/../Poses");
        foreach (var file in Directory.GetFiles($"{Application.dataPath}/../Poses/"))
        {
            Debug.Log(file);
            try
            {
                var data = JsonConvert.DeserializeObject<PoseData>(File.ReadAllText(file));
                if (data != null)
                {
                    UIPoseContainer.Create(data);
                }
            }
            catch(Exception e)
            {
                Debug.LogException(e);
                Debug.LogError(file + " is not a valid pose file.");
            }
        }
    }

    public static void SetPoseModeStatic(bool value)
    {
        UmaViewerUI.Instance.PoseManager.SetPoseMode(value);
    }

    /// <summary> Used on UI buttons </summary>
    public void SetPoseMode(bool value)
    {
        if (value == PoseModeOn) return;

        if (value)
        {
            EnablePoseMode();
        }
        else
        {
            DisablePoseMode();
        }
    }

    public static void SetTooltip(int panelId, string text)
    {
        UmaViewerUI.Instance.PoseManager.TooltipLabels[panelId].text = text;
    }

    public void EnablePoseMode()
    {
        if (PoseModeOn) return;

        var modelSettings = UmaViewerUI.Instance.ModelSettings;
        var builder = UmaViewerBuilder.Instance;
        PoseProbeStep("enable: start");
        // pose mode needs the look-at solve and the physics out of the way, but only borrows them: what the
        // user had is remembered here and handed back by DisablePoseMode. Forcing them back on - which is
        // what this used to do - left every character looking at the camera after a pose, on a viewer whose
        // default for that row is *off*.
        _eyeTrackingWasOn = modelSettings.EnableEyeTracking;
        _dynamicBonesWereOn = modelSettings.DynamicBoneEnable;
        modelSettings.EnableEyeTracking = false;
        PoseProbeStep("enable: eye tracking off");
        modelSettings.DynamicBoneEnable = false;
        PoseProbeStep("enable: dynamic bones off");
        HandleCanvas.SetActive(true);
        PoseProbeStep("enable: handle canvas on");

        if (builder.CurrentUMAContainer && builder.CurrentUMAContainer.UmaAnimator)
        {
            var character = builder.CurrentUMAContainer;
            // before the animator stops, remember what it was playing: leaving pose mode has to put the
            // character back on that clip, not on whatever a re-enabled Animator feels like showing
            CaptureAnimatorPose(character.UmaAnimator);
            // and hold the pose from before the IK rig exists, because adding it writes the arms a frame
            // later - a snapshot restored in this call would already be stale by then
            BeginPoseHold(character);
            PoseIK = character.CreatePoseIK();
            PoseProbeStep("enable: pose IK created");
            character.UmaAnimator.enabled = false;
            PoseProbeStep("enable: animator off");
        }

        PoseModeOn = true;
    }

    public void DisablePoseMode()
    {
        if (!PoseModeOn) return;

        PoseProbeStep("disable: start");
        UIPoseContainer.CreateBackupFromScene();
        PoseProbeStep("disable: backup pose taken");

        var modelSettings = UmaViewerUI.Instance.ModelSettings;
        var builder = UmaViewerBuilder.Instance;
        // handed back exactly as they were found - not switched on. See EnablePoseMode.
        modelSettings.EnableEyeTracking = _eyeTrackingWasOn;
        PoseProbeStep("disable: eye tracking put back");
        modelSettings.DynamicBoneEnable = _dynamicBonesWereOn;
        PoseProbeStep("disable: dynamic bones put back");
        HandleCanvas.SetActive(false);
        PoseProbeStep("disable: handle canvas off");

        if (builder.CurrentUMAContainer != null && builder.CurrentUMAContainer.UmaAnimator != null)
        {
            // the pose to hold is the one on screen *now*: re-enabling the animator writes the avatar's
            // default pose immediately, so anything captured after that is already the wrong pose
            BeginPoseHold(builder.CurrentUMAContainer);
            builder.CurrentUMAContainer.UmaAnimator.enabled = true;
            PoseProbeStep("disable: animator on");
            RestoreAnimatorPose(builder.CurrentUMAContainer);
            PoseProbeStep("disable: animator pose restored");
        }

        if (PoseIK)
        {
            Destroy(PoseIK);
        }
        PoseProbeStep("disable: pose IK destroyed");

        PoseModeOn = false;
    }

    /// <summary> One layer's worth of "what the animator was playing", for the round trip through pose mode. </summary>
    private struct AnimatorPose
    {
        public int Layer;
        public int State;
        public float Time;
    }

    private readonly List<AnimatorPose> _animatorPose = new List<AnimatorPose>();

    // ---- the pose hold ---------------------------------------------------------------------------------------
    //
    // Both halves of the switch write bones behind our back, a frame or two after we act: a re-enabled
    // `Animator` re-initialises and applies the avatar's bind pose, and a freshly added `FullBodyBipedIK`
    // writes the arms the same way. Restoring the pose in the same call loses that race - measured: the arms
    // are right at the step that enables the animator, right one frame later, and at the bind pose on the
    // frame after that. So the pose is *held* for a few frames instead, re-applied in `LateUpdate`, the last
    // write before the frame is drawn: the bind pose is never displayed, and whatever wrote it is undone
    // before anyone sees it.
    private Transform[] _holdBones;
    private Vector3[] _holdPositions;
    private Quaternion[] _holdRotations;
    private int _holdFramesLeft;

    /// <summary>How many frames the pose is held after the animator is started again, or the IK rig is built.
    /// Public so the pose probe can wait it out before asking whether the clip resumed.</summary>
    public const int RestorePoseFrames = 3;

    private static Transform PoseRoot(UmaContainerCharacter container)
    {
        return container.Position != null ? container.Position : container.transform;
    }

    /// <summary> Remembers the pose as it is now, and keeps it that way for <see cref="RestorePoseFrames"/> frames. </summary>
    private void BeginPoseHold(UmaContainerCharacter container)
    {
        // A hold that is still running already knows the pose that belongs on screen. Re-capturing here
        // would read the bones mid-flight - leaving and re-entering pose mode in the same frame does
        // exactly that, and the pose the animator happened to be showing between the two calls is not the
        // one the user was looking at. So the running hold wins; this only extends its window.
        if (_holdFramesLeft > 0 && _holdBones != null)
        {
            _holdFramesLeft = RestorePoseFrames;
            return;
        }

        var root = PoseRoot(container);
        if (root == null) return;

        _holdBones = root.GetComponentsInChildren<Transform>(true);
        _holdPositions = new Vector3[_holdBones.Length];
        _holdRotations = new Quaternion[_holdBones.Length];
        for (int i = 0; i < _holdBones.Length; i++)
        {
            _holdPositions[i] = _holdBones[i].localPosition;
            _holdRotations[i] = _holdBones[i].localRotation;
        }
        _holdFramesLeft = RestorePoseFrames;
    }

    /// <summary>`LateUpdate`: puts the held pose back, after everything else in the frame has had its say.</summary>
    private void KeepPose()
    {
        if (_holdFramesLeft <= 0 || _holdBones == null) return;

        for (int i = 0; i < _holdBones.Length; i++)
        {
            if (_holdBones[i] == null) continue;
            _holdBones[i].localPosition = _holdPositions[i];
            _holdBones[i].localRotation = _holdRotations[i];
        }

        if (--_holdFramesLeft > 0) return;

        _holdBones = null;
        // the rig has settled, so this is the state IK mode should return to when it is switched off again
        if (PoseIK != null && PoseIK.solver != null) PoseIK.solver.StoreDefaultLocalState();
    }

    /// <summary>
    /// Records which state each animator layer is in, and where in it, before pose mode stops the animator.
    ///
    /// The viewer runs three layers (base motion, tail, position), so one state is not enough - a captured
    /// base layer alone leaves the tail wherever the re-init happened to leave it.
    /// </summary>
    private void CaptureAnimatorPose(Animator animator)
    {
        _animatorPose.Clear();
        if (!animator || !animator.isActiveAndEnabled) return;

        for (int layer = 0; layer < animator.layerCount; layer++)
        {
            var state = animator.GetCurrentAnimatorStateInfo(layer);
            if (state.shortNameHash == 0) continue;
            _animatorPose.Add(new AnimatorPose
            {
                Layer = layer,
                State = state.shortNameHash,
                Time = state.normalizedTime
            });
        }
    }

    /// <summary>
    /// Puts the animator back on the clip and the frame it was on, and holds that pose while the animator
    /// settles.
    ///
    /// Re-enabling an `Animator` does not resume where it stopped: it re-initialises and applies the
    /// avatar's default pose - the rig's T-pose - and only reaches the state machine's motion afterwards.
    /// `Play` is what makes the pose a clip pose again rather than a hand-written one: the state and the
    /// frame inside it were captured when pose mode started, so the animation carries on from where it was
    /// left instead of from wherever a re-initialised graph would have put it. The hold is what stops the
    /// re-initialisation's own write from being the last one in the frame.
    /// </summary>
    private void RestoreAnimatorPose(UmaContainerCharacter container)
    {
        var animator = container != null ? container.UmaAnimator : null;
        if (!animator || _animatorPose.Count == 0) return;

        foreach (var pose in _animatorPose)
        {
            animator.Play(pose.State, pose.Layer, pose.Time);
        }
        animator.Update(0f);

        _animatorPose.Clear();
    }

    /// <summary>
    /// `UMA_POSE_PROBE=1`: one line per step of the pose-mode switch, carrying the arms' local rotation.
    ///
    /// "The character goes into a broken T-pose" does not say *which* of the things entering pose mode does
    /// it, and every one of them is a candidate: the eye tracking, the dynamic bones, the IK rig or the
    /// animator. The arm bones are what a bind pose is recognisable by - both sides land on the same
    /// mirrored angles - so a line after each step says exactly where the pose is lost.
    /// </summary>
    private static void PoseProbeStep(string what)
    {
        if (System.Environment.GetEnvironmentVariable("UMA_POSE_PROBE") != "1") return;

        var builder = UmaViewerBuilder.Instance;
        var container = builder != null ? builder.CurrentUMAContainer : null;
        if (container == null) return;

        var found = container.GetComponentsInChildren<Transform>(true);
        var left = found.FirstOrDefault(t => t.name == "Arm_L");
        var right = found.FirstOrDefault(t => t.name == "Arm_R");
        string Fmt(Transform t) => t == null
            ? "missing"
            : $"({t.localEulerAngles.x:F1},{t.localEulerAngles.y:F1},{t.localEulerAngles.z:F1})";

        Debug.Log($"[pose-step] {what}: Arm_L={Fmt(left)} Arm_R={Fmt(right)} animator="
                  + (container.UmaAnimator ? (container.UmaAnimator.enabled ? "on" : "off") : "none"));
    }
}